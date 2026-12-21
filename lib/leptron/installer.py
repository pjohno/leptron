# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Leptron's installer: install, upgrade, roll back, uninstall and purge.

This file runs on its own: scripts/build-dist.py embeds it in
leptron-VERSION.install.sh with the version and the archive's sha256, and an
installed version keeps a copy as versions/VERSION/install.sh. The builder
embeds the shared trust verifier so recovery needs no working installed CLI.

Layout (XDG_DATA_HOME, default ~/.local/share):
  leptron/versions/VERSION/   one read-only program folder per version
  leptron/current             -> versions/VERSION, swapped atomically
  leptron/previous            -> the version before, for --rollback
  leptron/command.json        what --take-over-command replaced, for uninstall
  ~/.local/bin/leptron        -> ../share/leptron/current/bin/leptron
  shell completion            bash-completion/completions/leptron and
                              zsh/site-functions/_leptron (XDG_DATA_HOME),
                              fish/completions/leptron.fish (XDG_CONFIG_HOME)

Rules:
- Nothing outside these paths is written. Shell startup files are never
  changed. A completion file is written only when absent or marked
  LEPTRON_COMPLETION=1 (Leptron's, or the Lepton Runtime's older leptron's,
  which works the same way); a link or anyone else's file is left alone. Lepton Runtimes, Android Libraries,
  profiles and Steam are never touched.
- An existing command is never replaced silently: ~/.local/bin/leptron is
  created when absent, or replaced when it is already Leptron's. A Lepton
  Runtime's link or a broken link is replaced only with --take-over-command, and
  restored on uninstall. Another program's file or link is never replaced.
- An installed version is never replaced silently: a different build with
  the same version needs --reinstall.
- --purge removes Leptron's own folders after a typed confirmation, and
  refuses (removing nothing) if any of them holds an Android Library, a
  Lepton Runtime or a profile, crosses into another filesystem, or is a link.
"""
import contextlib
import ctypes
import datetime
import io
from pathlib import Path
import subprocess
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tarfile
import tempfile

# Embedded by the distribution builder, including in the retained recovery script.
# BEGIN embedded dependencies
from leptron.release_version import Version
from leptron.self_trust import (ReleaseError, encode, _finish_trust, _load, _locked, _read, _write, verify,
                               RELEASE_NAMESPACE, SIGNATURE_LIMIT)
# END embedded dependencies

BOOTSTRAP_KEYS = []
VERSION = "__LEPTRON_VERSION__"
ARCHIVE_SHA256 = "__LEPTRON_ARCHIVE_SHA256__"

EXIT_OK, EXIT_ERROR, EXIT_USAGE, EXIT_REFUSED, EXIT_BUSY = 0, 1, 2, 3, 4
MANIFEST_LIMIT = 4096
VERSION_PATTERN = re.compile(r"^\d+\.\d+\.\d+(-[0-9A-Za-z.]+)?$")
MANIFEST = "MANIFEST.sha256"
RECORD = "INSTALL-RECORD.json"
# Signs that a folder holds something purge must never delete.
PROTECTED_FILES = {".lepton-library.json": "an Android Library", "lepton-runtime": "a Lepton Runtime",
                   "toolmanifest.vdf": "a Lepton Runtime or a Steam compatibility tool", "compatibilitytool.vdf": "a Steam compatibility tool",
                   "lepton-x86_64-entry": "a Lepton Runtime"}
PROTECTED_DIRS = {"compatdata": "Android profiles", "baked": "an Android profile",
                  "compatibilitytools.d": "Steam or Lepton Runtimes"}


class Refused(Exception):
    """Nothing was changed; the message says why."""


class Busy(Exception):
    pass


# Paths: the same rules as leptron.paths (a test keeps them in step).

def home():
    value = os.path.expanduser("~")
    if not value or value == "~" or not os.path.isabs(value):
        raise Refused("HOME is not set to an absolute folder.")
    return value


def xdg(variable, default):
    value = os.environ.get(variable, "")
    return value if value and os.path.isabs(value) else os.path.join(home(), default)


def data_dir():
    return os.path.join(xdg("XDG_DATA_HOME", ".local/share"), "leptron")


def own_folders():
    found = [("config", os.path.join(xdg("XDG_CONFIG_HOME", ".config"), "leptron")),
             ("data", data_dir()),
             ("state", os.path.join(xdg("XDG_STATE_HOME", ".local/state"), "leptron")),
             ("cache", os.path.join(xdg("XDG_CACHE_HOME", ".cache"), "leptron"))]
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if runtime and os.path.isabs(runtime):
        found.append(("runtime", os.path.join(runtime, "leptron")))
    return found


def command_path():
    return os.path.join(home(), ".local", "bin", "leptron")


class Layout:
    def __init__(self):
        self.result = {}
        self.root = data_dir()
        self.versions = os.path.join(self.root, "versions")
        self.state = os.path.join(xdg("XDG_STATE_HOME", ".local/state"), "leptron")
        self.journal = Path(self.root) / "install-transaction.json"
        self.enrolled = Path(self.root) / "trust-required"
        self.current = os.path.join(self.root, "current")
        self.previous = os.path.join(self.root, "previous")
        self.command_record = os.path.join(self.root, "command.json")
        self.lock = os.path.join(self.root, ".install.lock")
        self.command = command_path()

    def version_dir(self, version):
        return os.path.join(self.versions, version)

    def link_version(self, link):
        """The version a current/previous link names, or None."""
        if not os.path.islink(link):
            return None
        target = os.readlink(link)
        parts = target.split("/")
        if len(parts) == 2 and parts[0] == "versions" and VERSION_PATTERN.match(parts[1]):
            return parts[1]
        return None


def say(message=""):
    sys.stdout.write(message + "\n")
    sys.stdout.flush()


def checkpoint(name):
    """Tests stop the installer here, as a kill would."""
    if os.environ.get("LEPTRON_TEST_FAIL_AT") == name:
        sys.stdout.flush()
        os._exit(70)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def replace_link(path, target):
    """Point PATH at TARGET atomically (a new link renamed over the old)."""
    folder = os.path.dirname(path)
    temporary = os.path.join(folder, ".{}.new-{}".format(os.path.basename(path), os.getpid()))
    if os.path.lexists(temporary):
        os.unlink(temporary)
    os.symlink(target, temporary)
    os.replace(temporary, path)
    sync_folder(folder)


def make_tree_writable(path):
    """Give the owner write access again inside a read-only installed version,
    without following links, so that it can be removed."""
    if os.path.islink(path) or not os.path.isdir(path):
        return
    os.chmod(path, stat.S_IMODE(os.lstat(path).st_mode) | stat.S_IRWXU)
    for parent, dirs, files in os.walk(path):
        for name in dirs:
            child = os.path.join(parent, name)
            if not os.path.islink(child):
                os.chmod(child, stat.S_IMODE(os.lstat(child).st_mode) | stat.S_IRWXU)


def remove_tree(path):
    make_tree_writable(path)
    shutil.rmtree(path)


def make_read_only(path, top=True):
    """Files 0444 or 0555, folders 0555. TOP=False leaves PATH itself
    writable: moving a folder to another parent needs write access to it."""
    for parent, dirs, files in os.walk(path, topdown=False):
        for name in files:
            child = os.path.join(parent, name)
            mode = stat.S_IMODE(os.lstat(child).st_mode)
            os.chmod(child, 0o555 if mode & stat.S_IXUSR else 0o444)
        if top or parent != path:
            os.chmod(parent, 0o555)


def sync_folder(path):
    fd = os.open(path, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextlib.contextmanager
def installation_lock(layout):
    # Policy writers also lock the program directory before the trust directory.
    os.makedirs(layout.root, exist_ok=True)
    root = os.open(layout.root, os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(root, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with open(layout.lock, "a") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                if os.path.islink(layout.versions):
                    raise Refused("The versions directory must not be a link.")
                try:
                    yield
                finally:
                    # Record the terminal link state before another writer can enter.
                    layout.result.update(active_version=layout.link_version(layout.current),
                                         previous_version=layout.link_version(layout.previous),
                                         recovery_required=recovery_required(layout))
        except BlockingIOError as error:
            raise Busy("Another Leptron installation or removal is running.") from error
    finally:
        os.close(root)


# Archive handling

def safe_members(archive, top):
    """The archive's members, refusing anything that could escape or is not
    a plain folder or file."""
    members = []
    for member in archive.getmembers():
        name = member.name
        parts = name.split("/")
        if name.startswith("/") or "." in parts or ".." in parts or parts[0] != top or "" in parts[1:]:
            raise Refused("The archive holds an unsafe path: {}".format(name))
        if not (member.isdir() or member.isreg()):
            raise Refused("The archive holds something that is not a folder or a file: {}".format(name))
        members.append(member)
    return members


def extract(archive_path, destination, version):
    top = "leptron-" + version
    with tarfile.open(archive_path, "r:gz") as archive:
        for member in safe_members(archive, top):
            target = os.path.join(destination, *member.name.split("/"))
            if member.isdir():
                os.makedirs(target, mode=0o700, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
            source = archive.extractfile(member)
            with open(target, "xb") as handle:
                shutil.copyfileobj(source, handle)
            os.chmod(target, 0o700 if member.mode & 0o100 else 0o600)
    return os.path.join(destination, top)


def verify_manifest(folder, installed=False):
    """Every file listed with its sha256, and nothing else present."""
    manifest = os.path.join(folder, MANIFEST)
    if os.path.islink(manifest) or not os.path.isfile(manifest):
        raise Refused("The archive has no {}.".format(MANIFEST))
    expected = {}
    with open(manifest, encoding="utf-8") as handle:
        for line in handle:
            digest, _, name = line.rstrip("\n").partition("  ")
            if not re.match(r"^[0-9a-f]{64}$", digest) or not name or name in expected or name in (RECORD, "install.sh"):
                raise Refused("{} is damaged.".format(MANIFEST))
            expected[name] = digest
    found = set()
    for parent, dirs, files in os.walk(folder):
        if any(os.path.islink(os.path.join(parent, name)) for name in dirs + files):
            raise Refused("Unexpected link inside a program version.")
        for name in files:
            relative = os.path.relpath(os.path.join(parent, name), folder)
            if installed and relative in (RECORD, "install.sh"):
                continue
            if relative != MANIFEST:
                found.add(relative)
    if found != set(expected):
        raise Refused("The archive's files do not match its manifest.")
    for name, digest in expected.items():
        if sha256_file(os.path.join(folder, name)) != digest:
            raise Refused("The archive's file {} does not match its manifest.".format(name))
    return sha256_file(manifest)


# The command link

def command_state(layout):
    """absent | leptron | lepton-runtime | dangling | other-link | other-file."""
    path = layout.command
    if not os.path.lexists(path):
        return "absent", None
    if not os.path.islink(path):
        return "other-file", None
    target = os.readlink(path)
    absolute = target if os.path.isabs(target) else os.path.join(os.path.dirname(path), target)
    resolved = os.path.realpath(absolute)
    if os.path.normpath(absolute) == os.path.normpath(os.path.join(layout.current, "bin", "leptron")):
        return ("leptron" if os.path.exists(absolute) else "dangling"), target
    if not os.path.exists(absolute):
        return "dangling", target
    folder = os.path.dirname(resolved)
    while folder and folder != os.path.dirname(folder):
        if os.path.isfile(os.path.join(folder, "lepton-runtime")) or \
                os.path.isfile(os.path.join(folder, "toolmanifest.vdf")):
            return "lepton-runtime", target
        folder = os.path.dirname(folder)
    return "other-link", target


COMPLETION_MARK = b"LEPTRON_COMPLETION=1"
COMPLETION_FILES = (("leptron.bash", "XDG_DATA_HOME", ".local/share", "bash-completion/completions/leptron"),
                    ("_leptron", "XDG_DATA_HOME", ".local/share", "zsh/site-functions/_leptron"),
                    ("leptron.fish", "XDG_CONFIG_HOME", ".config", "fish/completions/leptron.fish"))


def completion_targets():
    return [(name, os.path.join(xdg(variable, default), relative))
            for name, variable, default, relative in COMPLETION_FILES]


def completion_owned(path):
    """True for a regular file that carries Leptron's completion mark."""
    if os.path.islink(path) or not os.path.isfile(path):
        return False
    try:
        with open(path, "rb") as handle:
            return COMPLETION_MARK in handle.read(1 << 16)
    except OSError:
        return False


def completion_record(layout):
    return os.path.join(layout.root, "completion.json")


def make_folders(folder, created):
    """os.makedirs, noting in CREATED each folder made, outermost first."""
    missing = []
    while folder and not os.path.lexists(folder):
        missing.append(folder)
        folder = os.path.dirname(folder)
    for path in reversed(missing):
        os.mkdir(path)
        created.append(path)


def install_completions(layout):
    """Write the shell completion files; never fails the installation.
    Returns the paths left alone because they are someone else's."""
    source = os.path.join(layout.current, "lib", "leptron", "completions")
    skipped = []
    created = []
    try:
        with open(completion_record(layout), encoding="utf-8") as handle:
            created = [path for path in json.load(handle).get("created_folders", []) if isinstance(path, str)]
    except (OSError, ValueError, AttributeError):
        pass
    for name, target in completion_targets():
        path = os.path.join(source, name)
        try:
            with open(path, "rb") as handle:
                data = handle.read()
            if COMPLETION_MARK not in data:
                continue
            if os.path.lexists(target) and not completion_owned(target):
                skipped.append(target)
                continue
            make_folders(os.path.dirname(target), created)
            temporary = target + ".new-{}".format(os.getpid())
            with open(temporary, "wb") as handle:
                handle.write(data)
            os.chmod(temporary, 0o644)
            os.replace(temporary, target)
        except OSError as error:
            say("Shell completion was not installed in {}: {}".format(target, error.strerror or error))
    try:
        write_json(completion_record(layout), {"created_folders": created})
    except OSError:
        pass
    return skipped


def remove_completions(layout):
    """Remove Leptron's completion files, and the folders the installer made
    for them when they are empty."""
    for _, target in completion_targets():
        if completion_owned(target):
            try:
                os.unlink(target)
            except OSError:
                pass
    record = completion_record(layout)
    try:
        with open(record, encoding="utf-8") as handle:
            created = json.load(handle).get("created_folders", [])
    except (OSError, ValueError, AttributeError):
        created = []
    for folder in reversed(created):
        if isinstance(folder, str) and os.path.isdir(folder) and not os.path.islink(folder):
            try:
                os.rmdir(folder)
            except OSError:
                pass
    if os.path.isfile(record):
        os.unlink(record)


def command_target(layout):
    return os.path.relpath(os.path.join(layout.current, "bin", "leptron"), os.path.dirname(layout.command))


def plan_command(layout, take_over):
    """('link'|'keep', state, old target). Refuses a take-over of another
    program's command before anything changes."""
    state, target = command_state(layout)
    folder = os.path.dirname(layout.command)
    if state in ("absent", "leptron") and os.path.isdir(folder) and not os.access(folder, os.W_OK):
        return "keep", "unwritable", target
    if state in ("absent", "leptron"):
        return "link", state, target
    if state in ("lepton-runtime", "dangling"):
        return ("link" if take_over else "keep"), state, target
    if take_over:
        raise Refused("{} belongs to another program ({}); Leptron never replaces it. Move it away "
                      "first if you want Leptron's command there.".format(layout.command, state))
    return "keep", state, target


def link_command(layout, state, old_target):
    os.makedirs(os.path.dirname(layout.command), exist_ok=True)
    if state in ("lepton-runtime", "dangling") and not os.path.exists(layout.command_record):
        record = {"path": layout.command, "replaced_target": old_target, "replaced_state": state,
                  "replaced_at": now()}
        write_json(layout.command_record, record)
    if state == "absent":
        os.symlink(command_target(layout), layout.command)
        sync_folder(os.path.dirname(layout.command))
    elif old_target != command_target(layout):
        if command_state(layout) != (state, old_target):
            raise Refused("The command owner changed during installation.")
        replace_link(layout.command, command_target(layout))


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def write_json(path, data):
    _write(Path(path), json.dumps(data, indent=2, sort_keys=True).encode() + b"\n")


KEEP_TEXT = {
    "unwritable": "its folder is not writable",
    "lepton-runtime": "it is a Lepton Runtime's own leptron command",
    "dangling": "it is a broken link",
    "other-link": "it belongs to another program",
    "other-file": "it belongs to another program",
}


# Operations

def recovery_required(layout):
    return (os.path.lexists(layout.journal)
            or os.path.lexists(Path(layout.root) / "release-trust/pending.json"))


def require_idle(layout):
    if os.path.lexists(layout.journal):
        raise Refused("An interrupted transaction needs --recover first.")


def checked_link(layout, path):
    version = layout.link_version(path)
    if version is None and os.path.lexists(path):
        raise Refused("Unexpected installation link: " + path)
    return version


def links(layout):
    return checked_link(layout, layout.current), checked_link(layout, layout.previous)


def set_link(path, version):
    if version is None:
        if os.path.islink(path):
            os.unlink(path)
            sync_folder(os.path.dirname(path))
    else:
        replace_link(path, "versions/" + version)


def exchange(left, right):
    """Linux atomic directory exchange keeps current usable during --reinstall."""
    libc = ctypes.CDLL(None, use_errno=True)
    if not hasattr(libc, "renameat2"):
        raise Refused("Replacing the same version requires renameat2.")
    try:
        left.chmod(0o700)
        right.chmod(0o700)
        if libc.renameat2(-100, os.fsencode(left), -100, os.fsencode(right), 2):
            raise OSError(ctypes.get_errno(), "Cannot atomically exchange installed versions")
    finally:
        left.chmod(0o555)
        right.chmod(0o555)


def policy(layout, recover=False):
    present = [os.path.lexists(Path(folder) / "release-trust") for folder in (layout.root, layout.state)]
    if not os.path.lexists(layout.enrolled):
        # A missing marker is never permission to downgrade a trusted installation.
        for version in links(layout):
            if version:
                record = Path(layout.version_dir(version)) / RECORD
                if record.is_file():
                    info = json.loads(record.read_text())
                    if not isinstance(info, dict) or info.get("trust_format") is not None:
                        raise Refused("Missing trust marker or invalid installation record.")
        if any(present):
            raise Refused("Trust records without an installation marker. Refusing to initialise trust.")
        return None
    if _read(layout.enrolled) != b"1\n":
        raise Refused("Invalid or unsupported installation trust marker.")
    with _locked(layout.root, layout.state) as records:
        if recover:
            return _finish_trust(*records, checkpoint=checkpoint)
        return _load(*records)[1]


def signed_checksums(version, archive_hash, script_hash, launcher_hash=None, sources_hash=None):
    """The exact signed checksum file: archive, installer, then Leptron Launcher and the source archive.
    A published release lists all four; internal development builds may stop after the installer or
    after the Launcher. The sources are never listed without the Launcher."""
    if sources_hash is not None and launcher_hash is None:
        raise Refused("A source archive is listed without Leptron Launcher.")
    text = (f"{archive_hash}  leptron-{version}.tar.gz\n"
            f"{script_hash}  leptron-{version}.install.sh\n")
    if launcher_hash is not None:
        text += f"{launcher_hash}  Leptron-Launcher-{version}-x86_64.AppImage\n"
    if sources_hash is not None:
        text += f"{sources_hash}  leptron-{version}-sources.tar.xz\n"
    return text.encode("ascii")


def read_signed_checksums(sidecar, archive_hash, script_hash):
    """(bytes, Launcher sha256 or None, sources sha256 or None). Only the Launcher's checksum, and then
    the source archive's, may follow the CLI's two lines."""
    with open(sidecar, "rb") as handle:
        data = handle.read(MANIFEST_LIMIT + 1)
    base = signed_checksums(VERSION, archive_hash, script_hash)
    version = re.escape(VERSION.encode("ascii"))
    extra = re.fullmatch(rb"(?:([0-9a-f]{64})  Leptron-Launcher-" + version + rb"-x86_64\.AppImage\n"
                         rb"(?:([0-9a-f]{64})  leptron-" + version + rb"-sources\.tar\.xz\n)?)?",
                         data[len(base):]) if data.startswith(base) else None
    if not extra:
        raise Refused("The signed release manifest does not match the installer and archive.")
    launcher, sources = (h.decode("ascii") if h else None for h in extra.groups())
    return data, launcher, sources


def verify_version(folder, version, keys):
    """Check a retained version without starting it or importing its modules."""
    folder = Path(folder)
    if folder.is_symlink() or not folder.is_dir():
        raise Refused("Missing or unsafe version folder: " + str(folder))
    manifest = verify_manifest(folder, installed=True)
    record = json.loads((folder / RECORD).read_text())
    if (not isinstance(record, dict) or record.get("version") != version
            or (folder / "VERSION").read_text().strip() != version
            or record.get("manifest_sha256") != manifest
            or not os.access(folder / "bin/leptron", os.X_OK)
            or record.get("installer_sha256") != sha256_file(folder / "install.sh")):
        raise Refused("The installed version does not match its installation record.")
    if keys:
        if record.get("trust_format") != 1 or not isinstance(record.get("signature"), str):
            raise Refused("This version cannot enforce the established trust policy.")
        data = signed_checksums(version, record["archive_sha256"], record["installer_sha256"],
                                record.get("launcher_sha256"), record.get("sources_sha256"))
        verify(data, record["signature"].encode("ascii"), keys, RELEASE_NAMESPACE)
    return manifest


def probe(layout, version):
    """Probe only the newly active CLI, never rely on the previous CLI for recovery."""
    program = os.path.join(layout.current, "bin", "leptron")
    try:
        result = subprocess.run([program, "version", "--json"], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        response = json.loads(result.stdout)
        if (not result.returncode and isinstance(response, dict) and response.get("status") == "ok"
                and response.get("product") == "leptron" and response.get("version") == version):
            return
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    raise Refused("The new active CLI failed its version check. Activation cancelled.")


def save_transaction(layout, txn, phase):
    txn["phase"] = phase
    write_json(layout.journal, txn)


def placement(layout, txn):
    stage = Path(layout.versions) / txn["stage"]
    return stage / ("leptron-" + txn["target"]), Path(layout.version_dir(txn["target"]))


def check_transaction(layout, txn):
    if (not isinstance(txn, dict) or txn.get("format") != 1
            or txn.get("phase") not in ("prepared", "committed")
            or txn.get("operation") not in ("install", "rollback")
            or txn.get("state_dir") != layout.state
            or txn.get("command_path") != layout.command
            or not isinstance(txn.get("command"), list) or len(txn["command"]) != 3
            or txn["command"][0] not in ("link", "keep")
            or not all(v is None or isinstance(v, str) for v in txn["command"])
            or any(i is not None and type(i) is not int for i in (txn["inode"], txn["replace"]))
            or "initial" not in txn
            or not re.fullmatch(r"\.staging-[a-z0-9_]{8}", txn.get("stage", ""))
            or not VERSION_PATTERN.fullmatch(txn.get("target", ""))
            or any(v is not None and not VERSION_PATTERN.fullmatch(v) for v in (txn["old"], txn["previous"]))):
        raise Refused("Invalid installation transaction.")
    staged, target = placement(layout, txn)
    if (not staged.parent.is_dir() or staged.parent.is_symlink() or staged.is_symlink()
            or target.is_symlink() or staged.parent.stat().st_ino != txn["stage_inode"]):
        raise Refused("Unsafe installation transaction paths.")
    ids = (target.stat().st_ino if target.exists() else None, staged.stat().st_ino if staged.exists() else None)
    before = txn["replace"], txn["inode"]
    if ids != before and not (txn["inode"] and ids == before[::-1]):
        raise Refused("Version placement changed outside the transaction.")
    current, previous = links(layout)
    if current not in (txn["old"], txn["target"]) or previous not in (txn["previous"], txn["old"]):
        raise Refused("Installation links changed outside the transaction.")


def retire(layout, txn):
    layout.journal.unlink()
    sync_folder(layout.root)
    stage = placement(layout, txn)[0].parent
    if stage.exists():
        remove_tree(stage)


def undo(layout, txn):
    """Before commit neither trust nor command ownership has changed."""
    check_transaction(layout, txn)
    staged, target = placement(layout, txn)
    if txn["old"] != txn["target"]:
        set_link(layout.current, txn["old"])
    set_link(layout.previous, txn["previous"])
    if txn["inode"] is not None and target.exists() and target.stat().st_ino == txn["inode"]:
        if txn["replace"]:
            if not staged.is_dir() or staged.stat().st_ino != txn["replace"]:
                raise Refused("Cannot locate the preserved build for recovery.")
            exchange(staged, target)
        else:
            target.chmod(0o700)
            os.rename(target, staged)
        sync_folder(layout.versions)
    if txn["replace"] and txn["inode"]:
        target.chmod(0o555)
    retire(layout, txn)


def finish(layout, txn):
    """Idempotent completion after the durable decision to keep the new version."""
    check_transaction(layout, txn)
    version = txn["target"]
    if links(layout) != (version, txn["old"] if txn["old"] != version else txn["previous"]):
        raise Refused("Committed installation links no longer match the transaction.")
    if txn["initial"]:
        if not os.path.lexists(layout.enrolled):
            _write(layout.enrolled, b"1\n")
        if _read(layout.enrolled) != b"1\n":
            raise Refused("Conflicting trust marker.")
        checkpoint("after-trust-marker")
        with _locked(layout.root, layout.state, create=True) as records:
            _finish_trust(*records, initial=txn["initial"], checkpoint=checkpoint)
    action, state, old_target = txn["command"]
    if action == "link":
        actual = command_state(layout)
        if actual == (state, old_target):
            link_command(layout, state, old_target)
        elif actual != ("leptron", command_target(layout)):
            layout.result.update(command_changed=True)
            say("Command changed during recovery. The new owner was left untouched.")
    checkpoint("after-link")
    skipped = install_completions(layout)
    checkpoint("after-completions")
    retire(layout, txn)
    return skipped


def recover(layout):
    outcome = "idle"
    if os.path.lexists(layout.journal):
        txn = json.loads(_read(layout.journal))
        check_transaction(layout, txn)
        layout.result.update(recovered_operation=txn["operation"], transaction=txn["stage"][9:])
        if txn["phase"] == "committed":
            trusted = None if txn["initial"] else policy(layout)
            keys = txn["initial"] or (trusted["keys"] if trusted else None)
            verify_version(layout.version_dir(txn["target"]), txn["target"], keys)
            finish(layout, txn)
            outcome = "completed"
        else:
            undo(layout, txn)
            outcome = "restored"
    pending = Path(layout.root) / "release-trust/pending.json"
    if os.path.lexists(pending):
        outcome = "trust-completed"
    policy(layout, recover=True)
    if os.path.isdir(layout.versions):
        for name in os.listdir(layout.versions):
            path = Path(layout.versions) / name
            if re.fullmatch(r"\.staging-[a-z0-9_]{8}", name) and path.is_dir() and not path.is_symlink():
                remove_tree(path)
    return outcome


def activate(layout, version, stage, command, keys, initial=None, rollback=False):
    current, previous = links(layout)
    target = Path(layout.version_dir(version))
    staged = stage / ("leptron-" + version)
    txn = {"format": 1, "operation": "rollback" if rollback else "install", "target": version,
           "old": current, "previous": previous, "stage": stage.name, "command": command,
           "stage_inode": stage.stat().st_ino, "state_dir": layout.state, "command_path": layout.command,
           "initial": initial, "inode": staged.stat().st_ino if staged.exists() else None,
           "replace": target.stat().st_ino if target.exists() else None}
    layout.result.update(transaction=stage.name[9:], target_version=version)
    save_transaction(layout, txn, "prepared")
    checkpoint("after-prepare")
    try:
        if staged.exists():
            if target.exists():
                exchange(staged, target)
            else:
                os.rename(staged, target)
                target.chmod(0o555)
            sync_folder(stage)
            sync_folder(layout.versions)
        checkpoint("after-move")
        verify_version(target, version, keys)
        if links(layout) != (current, previous):
            raise Refused("The selected installation changed.")
        if current != version:
            set_link(layout.previous, current)
        checkpoint("after-previous")
        set_link(layout.current, version)
        checkpoint("after-swap")
        probe(layout, version)
        checkpoint("after-validation")
        if links(layout) != (version, current if current != version else previous):
            raise Refused("Activation links changed during validation.")
        if command[0] == "link" and command_state(layout) != tuple(command[1:]):
            raise Refused("The command owner changed during installation.")
        save_transaction(layout, txn, "committed")
    except BaseException:
        # A journal rename may have succeeded even if its following fsync failed.
        if json.loads(_read(layout.journal))["phase"] == "prepared":
            undo(layout, txn)
            layout.result.update(recovery="restored", state="cancelled")
        raise
    checkpoint("after-commit")
    return finish(layout, txn)


def confirmation_digest(plan):
    return hashlib.sha256(encode(plan)).hexdigest()


def file_identity(path):
    info = os.lstat(path)
    return [info.st_dev, info.st_ino, info.st_ctime_ns]


def installation_state(layout, operation):
    """Read-only preflight shared by the running CLI and the locked installer."""
    if recovery_required(layout):
        raise ReleaseError("recovery-required", "Run the local installer with --recover before reviewing another plan.")
    current, previous = links(layout)
    if not current or os.path.islink(layout.versions):
        raise ReleaseError("unmanaged-installation", "No active managed Leptron installation.")
    if command_state(layout) != ("leptron", command_target(layout)):
        raise ReleaseError("command-owner", "The user command no longer points to the managed active installation.")
    trusted = policy(layout)
    if operation == "update" and not trusted:
        raise ReleaseError("trust-required", "Self-update requires a trusted installation. "
                           "Use an independently verified installer for initial enrolment.")
    keys = trusted["keys"] if trusted else None
    folder = Path(layout.version_dir(current))
    verify_version(folder, current, keys)
    record = json.loads((folder / RECORD).read_text())
    state = {"root": os.path.realpath(layout.root), "root_id": os.stat(layout.root).st_ino,
             "state_dir": os.path.realpath(layout.state), "config_dir": os.path.realpath(xdg("XDG_CONFIG_HOME", ".config")),
             "command": layout.command, "command_id": file_identity(layout.command),
             "current": current, "current_id": file_identity(layout.current), "program_id": file_identity(folder),
             "receipt_sha256": sha256_file(folder / RECORD), "installer_sha256": record["installer_sha256"],
             "previous": previous, "previous_id": file_identity(layout.previous) if previous else None,
             "policy_sha256": confirmation_digest(trusted) if trusted else None,
             "trust_generation": trusted["generation"] if trusted else None}
    return state, keys


def review(layout, operation, target, selection, archive_hash=None, script_hash=None, launcher_hash=None,
           sources_hash=None):
    """Reconstruct local and artifact facts independently of the supplied confirmation."""
    state, keys = installation_state(layout, operation)
    if operation == "rollback":
        if selection is not None:
            raise ReleaseError("plan-changed", "Unexpected release selection for rollback.")
        target = state["previous"]
        if not target or target == state["current"]:
            raise ReleaseError("no-rollback", "There is no distinct previous installation.")
    else:
        if not isinstance(selection, dict) or selection.get("tag") != "v" + target:
            raise ReleaseError("plan-changed", "The release does not match the installer.")
        version = Version("v" + target)
        if version <= Version("v" + state["current"]):
            raise ReleaseError("not-newer", "Self-update requires a newer version.")
        if version.is_prerelease and selection.get("prereleases") is not True:
            raise ReleaseError("prerelease", "Select prereleases explicitly with --prereleases.")
    destination = Path(layout.version_dir(target))
    plan = {"format": 1, "operation": operation, "installation": state, "target": target,
            "destination": str(destination), "selection": selection, "existing": None}
    if operation == "rollback" or os.path.lexists(destination):
        verify_version(destination, target, keys)
        receipt = json.loads((destination / RECORD).read_text())
        plan["existing"] = {"identity": file_identity(destination), "receipt_sha256": sha256_file(destination / RECORD)}
        if operation == "rollback":
            archive_hash = receipt["archive_sha256"]
            script_hash = receipt["installer_sha256"]
            launcher_hash = receipt.get("launcher_sha256")
            sources_hash = receipt.get("sources_sha256")
        elif (receipt["archive_sha256"], receipt["installer_sha256"]) != (archive_hash, script_hash):
            raise ReleaseError("different-build", "The target version already contains a different build.")
    plan.update(archive_sha256=archive_hash, installer_sha256=script_hash,
                authentication="verified" if keys else "local-development",
                manifest_sha256=hashlib.sha256(
                    signed_checksums(target, archive_hash, script_hash, launcher_hash, sources_hash)).hexdigest())
    return plan


def check_handoff(layout, checked, operation, script, archive_hash=None, launcher_hash=None, sources_hash=None):
    """Called only under the installer lock, before any recovery or mutation."""
    script_hash = sha256_file(script)
    plan = review(layout, operation, VERSION, checked["selection"], archive_hash, script_hash, launcher_hash,
                  sources_hash)
    if (confirmation_digest(plan) != checked["digest"]
            or (operation == "rollback" and script_hash != plan["installation"]["installer_sha256"])):
        raise ReleaseError("plan-changed", "The reviewed installation or release changed. Review a new plan.")
    layout.result["digest"] = checked["digest"]
    return script_hash


def install(layout, archive, take_over, reinstall, script, bootstrap=False, checked=None):
    if not VERSION_PATTERN.fullmatch(VERSION):
        raise Refused("This installer has no version; build it with scripts/build-dist.sh.")
    if not os.path.isfile(archive):
        raise Refused("Archive not found: {}".format(archive))
    digest = sha256_file(archive)
    if digest != ARCHIVE_SHA256:
        raise Refused("This is not the archive this installer was built for (sha256 {}).".format(digest))
    sidecar = archive + ".sha256"
    if os.path.isfile(sidecar):
        with open(sidecar, encoding="utf-8") as handle:
            listed = handle.read(4096).split()
        if not listed or listed[0] != digest:
            raise Refused("{} does not match the archive.".format(sidecar))
    # Early refusal leaves a foreign command and an empty home untouched.
    plan_command(layout, take_over)
    with installation_lock(layout):
        launcher_hash = sources_hash = None
        if checked is not None:
            if not os.path.isfile(sidecar):
                raise Refused("A trusted installation requires a signed checksum manifest.")
            _, launcher_hash, sources_hash = read_signed_checksums(sidecar, digest, sha256_file(script))
            expected_script = check_handoff(layout, checked, "update", script, digest, launcher_hash, sources_hash)
            recovery = "idle"
        else:
            recovery = recover(layout)
        trusted = policy(layout)
        if bootstrap and (trusted or not BOOTSTRAP_KEYS):
            raise Refused("Bootstrap requires an uninitialised installation and a trusted signing key.")
        initial = BOOTSTRAP_KEYS if bootstrap else None
        keys = trusted["keys"] if trusted else initial
        action, state, old_target = plan_command(layout, take_over)
        previous_version, _ = links(layout)
        os.makedirs(layout.versions, exist_ok=True)
        target = Path(layout.version_dir(VERSION))
        stage = Path(tempfile.mkdtemp(prefix=".staging-", dir=layout.versions))
        try:
            # Verify and extract the same private snapshot, independent of the source path.
            snapshot = stage / "archive"
            shutil.copyfile(archive, snapshot)
            if sha256_file(snapshot) != digest:
                raise Refused("The archive changed during installation.")
            script_digest = sha256_file(script)
            if checked is not None and script_digest != expected_script:
                raise ReleaseError("plan-changed", "Installer changed after confirmation.")
            signature = None
            if keys:
                if not os.path.isfile(sidecar) or not os.path.isfile(sidecar + ".sig"):
                    raise Refused("A trusted installation requires a signed checksum manifest.")
                manifest, listed, listed_sources = read_signed_checksums(sidecar, digest, script_digest)
                if checked is not None and (listed, listed_sources) != (launcher_hash, sources_hash):
                    raise ReleaseError("plan-changed", "The signed release manifest changed after confirmation.")
                launcher_hash, sources_hash = listed, listed_sources
                with open(sidecar + ".sig", "rb") as handle:
                    signature = handle.read(SIGNATURE_LIMIT + 1)
                verify(manifest, signature, keys, RELEASE_NAMESPACE)
            top = Path(extract(snapshot, stage, VERSION))
            if (top / "VERSION").read_text().strip() != VERSION:
                raise Refused("The archive's VERSION is not {}.".format(VERSION))
            manifest_digest = verify_manifest(top)
            checkpoint("after-extract")
            same = False
            if os.path.lexists(target):
                if target.is_symlink() or not (target / RECORD).is_file():
                    raise Refused("Refusing to replace an unmanaged version folder.")
                existing = json.loads((target / RECORD).read_text())
                if not isinstance(existing, dict) or existing.get("version") != VERSION:
                    raise Refused("Invalid existing installation record.")
                same = (existing.get("manifest_sha256") == manifest_digest
                        and existing.get("installer_sha256") == script_digest
                        and existing.get("trust_format") == (1 if keys else None))
                if same and not reinstall:
                    verify_version(target, VERSION, keys)
                    say("Leptron {} is already installed; checking its links.".format(VERSION))
                    remove_tree(top)
                elif reinstall:
                    same = False
                else:
                    raise Refused("A different build of Leptron {} is already installed in {}. "
                                  "Use --reinstall to replace it.".format(VERSION, target))
            if not same:
                shutil.copyfile(script, top / "install.sh")
                if sha256_file(top / "install.sh") != script_digest:
                    raise Refused("The installer changed during installation.")
                (top / "install.sh").chmod(0o700)
                write_json(top / RECORD, {
                    "version": VERSION, "archive_sha256": digest, "manifest_sha256": manifest_digest,
                    "installer_sha256": script_digest, "trust_format": 1 if keys else None,
                    "signature": signature.decode("ascii") if signature else None,
                    "launcher_sha256": launcher_hash if keys else None,
                    "sources_sha256": sources_hash if keys else None,
                    "installed_at": now(), "installer": "install.sh {}".format(VERSION)})
                make_read_only(str(top), top=False)
            skipped = activate(layout, VERSION, stage, [action, state, old_target], keys, initial)
        finally:
            if not os.path.lexists(layout.journal) and stage.exists():
                remove_tree(stage)
        layout.result.update(state="installed", recovery=recovery, command=action, skipped=skipped,
                             trust="established" if keys else "development")
    say("Leptron {} is installed in {}.".format(VERSION, target))
    if previous_version and previous_version != VERSION:
        say("The previous version, {}, is kept: 'install.sh --rollback' returns to it.".format(previous_version))
    if action == "link":
        say("Command: {}".format(layout.command))
        if state in ("lepton-runtime", "dangling"):
            say("  It replaced {} ({}); uninstalling Leptron restores it.".format(old_target, state))
        if os.path.dirname(layout.command) not in os.environ.get("PATH", "").split(os.pathsep):
            say("  {} is not on your PATH yet; log in again, or run the command by its full path.".format(layout.command))
    else:
        say("{} was left as it is: {}.".format(layout.command, KEEP_TEXT[state]))
        if state in ("lepton-runtime", "dangling"):
            say("Run the installer again with --take-over-command.")
    for path in skipped:
        say("Shell completion in {} was left as it is: it is not Leptron's.".format(path))
    return EXIT_OK


def rollback(layout, checked=None, script=None):
    with installation_lock(layout):
        if checked is not None:
            check_handoff(layout, checked, "rollback", script)
        require_idle(layout)
        trusted = policy(layout)
        current, previous = links(layout)
        if not previous or not current or current == previous:
            raise Refused("There is no previous version to return to.")
        keys = trusted["keys"] if trusted else None
        verify_version(layout.version_dir(previous), previous, keys)
        stage = Path(tempfile.mkdtemp(prefix=".staging-", dir=layout.versions))
        activate(layout, previous, stage, ["keep", None, None], keys, rollback=True)
        layout.result.update(state="rolled-back")
    say("Leptron {} is the current version again. {} is kept as the previous one.".format(previous, current))
    return EXIT_OK


def prune(layout):
    with installation_lock(layout):
        require_idle(layout)
        keep = {layout.link_version(layout.current), layout.link_version(layout.previous)}
        removed = []
        if os.path.isdir(layout.versions):
            for name in sorted(os.listdir(layout.versions)):
                path = os.path.join(layout.versions, name)
                if name in keep or os.path.islink(path) or not os.path.isdir(path):
                    continue
                if VERSION_PATTERN.match(name) or name.startswith(".staging-"):
                    remove_tree(path)
                    removed.append(name)
    say("Removed: {}".format(", ".join(removed)) if removed else "Nothing to remove.")
    return EXIT_OK


def lepton_data_dir():
    """Lepton's own data folder (its standalone Runtimes): never purged."""
    return os.path.join(xdg("XDG_DATA_HOME", ".local/share"), "lepton")


def overlaps(path, other):
    path, other = os.path.realpath(path), os.path.realpath(other)
    return path == other or path.startswith(other + os.sep) or other.startswith(path + os.sep)


def purge_problems(folder, skip=()):
    """Why FOLDER must not be removed, or None. SKIP: subfolders already
    known to be Leptron's own (the installed versions)."""
    if os.path.islink(folder):
        return "it is a link to {}".format(os.readlink(folder))
    if not os.path.isdir(folder):
        return "it is not a folder"
    if overlaps(folder, lepton_data_dir()):
        return "it overlaps Lepton's own folder {}".format(lepton_data_dir())
    device = os.lstat(folder).st_dev
    for parent, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if os.path.join(parent, d) not in skip]
        for name in dirs + files:
            path = os.path.join(parent, name)
            info = os.lstat(path)
            if info.st_dev != device:
                return "{} is on another filesystem".format(path)
            what = PROTECTED_FILES.get(name) if name in files else PROTECTED_DIRS.get(name)
            if what:
                return "it holds {} ({})".format(what, path)
    return None


def confirm(prompt, word, assume_yes):
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        raise Refused("Purging needs a typed confirmation; run it in a terminal, or add --yes.")
    sys.stdout.write("{} Type '{}' to continue: ".format(prompt, word))
    sys.stdout.flush()
    return sys.stdin.readline().strip() == word


def uninstall(layout, purge, assume_yes):
    folders = []
    if purge:
        # Every check, and the confirmation, before anything is removed.
        for role, folder in own_folders():
            if not os.path.lexists(folder):
                continue
            problem = purge_problems(folder, skip={layout.versions} if role == "data" else ())
            if problem:
                raise Refused("Not purging: {} {}. Nothing was removed.".format(folder, problem))
            folders.append(folder)
        if folders and not confirm("This uninstalls Leptron and removes its settings, data, logs and cache:\n  "
                                   + "\n  ".join(folders) + "\n", "purge", assume_yes):
            say("Nothing was removed.")
            return EXIT_REFUSED
    with installation_lock(layout):
        require_idle(layout)
        state, target = command_state(layout)
        restored = None
        if target and os.path.normpath(os.path.join(os.path.dirname(layout.command), target)) == os.path.normpath(
                os.path.join(layout.current, "bin", "leptron")):
            os.unlink(layout.command)
            record = None
            if os.path.isfile(layout.command_record):
                with open(layout.command_record, encoding="utf-8") as handle:
                    record = json.load(handle)
            if record and record.get("replaced_target"):
                os.symlink(record["replaced_target"], layout.command)
                restored = record["replaced_target"]
        for link in (layout.current, layout.previous):
            if os.path.islink(link):
                os.unlink(link)
        if os.path.isdir(layout.versions) and not os.path.islink(layout.versions):
            remove_tree(layout.versions)
        if os.path.isfile(layout.command_record):
            os.unlink(layout.command_record)
        if not restored:
            # A restored Lepton Runtime leptron command uses the same completion files.
            remove_completions(layout)
        elif os.path.isfile(completion_record(layout)):
            os.unlink(completion_record(layout))
    if os.path.isfile(layout.lock):
        os.unlink(layout.lock)
    if purge:
        for folder in folders:
            if os.path.lexists(folder):
                shutil.rmtree(folder)
        if folders:
            say("Removed: " + ", ".join(folders))
    else:
        try:
            os.rmdir(layout.root)
        except OSError:
            pass
    say("Leptron is uninstalled.")
    if restored:
        say("{} points to {} again.".format(layout.command, restored))
    elif os.path.lexists(layout.command) and not restored and state not in ("leptron",):
        say("{} was left as it is: {}.".format(layout.command, KEEP_TEXT.get(state, state)))
    return EXIT_OK


USAGE = """\
usage: {script} [--take-over-command] [--reinstall] [ARCHIVE]
       {script} --recover | --rollback | --prune | --uninstall [--purge [--yes]] | --version

Installs Leptron {version} for this user: ~/.local/share/leptron/ and the
command ~/.local/bin/leptron. ARCHIVE defaults to leptron-{version}.tar.gz
beside this script.

  --take-over-command  replace a Lepton Runtime's leptron command, or a broken
                       link, with Leptron's (uninstalling restores it)
  --reinstall          replace a different build of the same version
  --json               emit a structured result
  --recover            repair an interrupted transaction without the active CLI
  --bootstrap-trust    enrol the independently trusted initial signed distribution
  --rollback           return to the previous installed version
  --prune              remove versions other than the current and previous
  --uninstall          remove Leptron's program and command; keep settings
  --purge              with --uninstall: also remove Leptron's settings,
                       data, logs and cache, after a typed confirmation
  --yes                confirm --purge without asking
"""


def run(argv, result):
    script = argv[0] if argv else "install.sh"
    args = argv[1:]
    flags = {a for a in args if a.startswith("--")}
    positional = [a for a in args if not a.startswith("--")]
    known = {"--take-over-command", "--reinstall", "--rollback", "--prune", "--uninstall", "--purge", "--yes",
             "--version", "--help", "--recover", "--bootstrap-trust", "--checked"}
    usage = USAGE.format(script=os.path.basename(script), version=VERSION)
    if flags - known or len(positional) > 1:
        sys.stderr.write(usage)
        return EXIT_USAGE
    if "--help" in flags:
        sys.stdout.write(usage)
        return EXIT_OK
    if "--version" in flags:
        say(VERSION)
        return EXIT_OK
    modes = flags & {"--recover", "--rollback", "--prune", "--uninstall"}
    install_only = flags & {"--bootstrap-trust", "--take-over-command", "--reinstall"}
    if len(modes) > 1 or (modes and (install_only or positional)) or \
            (flags & {"--purge", "--yes"} and "--uninstall" not in flags) or ("--yes" in flags and "--purge" not in flags):
        sys.stderr.write(usage)
        return EXIT_USAGE
    try:
        if os.geteuid() == 0:
            raise Refused("Leptron is installed for one user; do not run this as root.")
        checked = None
        if "--checked" in flags:
            if flags not in ({"--checked"}, {"--checked", "--rollback"}):
                raise Refused("Checked operations do not allow installation overrides.")
            checked = json.loads(sys.stdin.buffer.read(16385))
            if (not isinstance(checked, dict) or set(checked) != {"digest", "selection"}
                    or not re.fullmatch("[0-9a-f]{64}", checked["digest"])):
                raise Refused("Invalid installer confirmation.")
        layout = Layout()
        layout.result = result
        result["operation"] = next(iter(modes), "install").lstrip("-")
        if "--recover" in flags:
            with installation_lock(layout):
                outcome = recover(layout)
                result.update(state=outcome, recovery=outcome)
                say("Installer recovery: " + outcome)
            return EXIT_OK
        if "--rollback" in flags:
            return rollback(layout, checked, script)
        if "--prune" in flags:
            return prune(layout)
        if "--uninstall" in flags:
            return uninstall(layout, "--purge" in flags, "--yes" in flags)
        archive = positional[0] if positional else os.path.join(
            os.path.dirname(os.path.abspath(script)), "leptron-{}.tar.gz".format(VERSION))
        return install(layout, os.path.abspath(archive), "--take-over-command" in flags, "--reinstall" in flags,
                       script, "--bootstrap-trust" in flags, checked)
    except (Refused, ReleaseError) as refusal:
        result["reason"] = getattr(refusal, "reason", "refused")
        sys.stderr.write("leptron installer: {}\n".format(refusal))
        return EXIT_REFUSED
    except Busy as busy:
        sys.stderr.write("leptron installer: {}\n".format(busy))
        return EXIT_BUSY
    except (OSError, ValueError, KeyError, TypeError, RecursionError, tarfile.TarError) as error:
        sys.stderr.write("leptron installer: {}\n".format(error))
        return EXIT_ERROR


def main(argv):
    result = {"product": "leptron"}
    if "--json" not in argv[1:]:
        return run(argv, result)
    if "--purge" in argv and "--yes" not in argv:
        print(json.dumps({"status": "refused", "reason": "confirmation-required",
                          "message": "Use an interactive terminal without --json to confirm the purge."}))
        return EXIT_REFUSED
    output = io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        code = run([arg for arg in argv if arg != "--json"], result)
    status = {EXIT_OK: "ok", EXIT_REFUSED: "refused", EXIT_BUSY: "busy", EXIT_USAGE: "usage"}.get(code, "error")
    result.update(status=status, message=output.getvalue().strip())
    if code:
        result.setdefault("reason", status)
    print(json.dumps(result, sort_keys=True))
    return code


if __name__ == "__main__":
    # From install.sh (python3 -c PROGRAM SCRIPT ARGS...) argv[0] is "-c" and
    # the script's own path follows it.
    sys.exit(main(sys.argv[1:] if sys.argv[0] == "-c" else sys.argv))
