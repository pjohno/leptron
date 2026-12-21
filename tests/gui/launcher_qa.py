# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Qualify Leptron Launcher's first run on a real desktop session, using disposable homes.

    python3 -I tests/gui/launcher_qa.py [--work DIR] [--cache DIR] [--sources-cache DIR]
    python3 -I tests/gui/launcher_qa.py --prepare DIR      # build host only
    python3 -I tests/gui/launcher_qa.py --prebuilt DIR     # any desktop

Builds two complete signed releases (0.1.0-qa.1 and 0.1.0-qa.2, each with its
corresponding-source archive) from a private, committed copy of this checkout with a
temporary key, checks their checksums, signatures, source archives and reproducibility,
then runs the real AppImage directly (renamed and moved) and through its extracted
AppRun, driving it with Linux accessibility. Each scenario uses a new home with no XDG
overrides. Nothing outside the work folder is read or written apart from the session.
Needs a Wayland or X11 session with AT-SPI, Python GI, OpenSSH, mksquashfs, the Rust/musl
build environment, the hash-checked AppImage input cache and the hash-checked source
cache of gui/appimage/sources.py.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from appimage import Atspi, Driver, tree, wait  # noqa: E402

A, B = "0.1.0-qa.1", "0.1.0-qa.2"


def published(version):
    return sorted([f"leptron-{version}.tar.gz", f"leptron-{version}.install.sh",
                   f"leptron-{version}.tar.gz.sha256", f"leptron-{version}.tar.gz.sha256.sig",
                   f"Leptron-Launcher-{version}-x86_64.AppImage", f"leptron-{version}-sources.tar.xz"])


def check_sources(path, version, commit):
    """The source archive verifies against its own SHA256SUMS and holds the built commit."""
    top = f"leptron-{version}-sources/"
    sums, seen = None, {}
    with tarfile.open(path, "r:xz") as archive:
        for member in archive:
            assert member.isfile() and member.name.startswith(top), member.name
            data = archive.extractfile(member).read()
            name = member.name[len(top):]
            if name == "SHA256SUMS":
                sums = data.decode()
            else:
                seen[name] = hashlib.sha256(data).hexdigest()
            if name == "leptron-source.txt":
                assert data.decode() == f"Leptron {version} source: commit {commit}\n", data
    listed = dict(reversed(line.split("  ", 1)) for line in sums.splitlines())
    assert listed == seen, set(listed) ^ set(seen)
    for required in ("README.md", "sources.json", f"leptron-{version}-source.tar", "relink/rebuild-runtime.sh",
                     "relink/replace-runtime.sh", "notices/libfuse-3.15.0-CHANGES.txt",
                     "upstream/fuse-3.15.0.tar.xz", "upstream/qtbase-everywhere-src-6.11.3.tar.xz",
                     "upstream/pyside-setup-everywhere-src-6.11.3.tar.xz"):
        assert required in seen, required


def build(work, cache, sources):
    """Two complete signed releases, A built twice to check reproducibility."""
    source = work / "source"
    files = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                                    cwd=ROOT).split(b"\0")
    for name in filter(None, files):
        path = ROOT / os.fsdecode(name)
        if path.is_file() and not path.is_symlink():
            (source / os.fsdecode(name)).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, source / os.fsdecode(name))
    key = work / "release-key"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    public = key.with_suffix(".pub").read_text().split()[1]
    (source / "keys/leptron_allowed_signers").write_text(f"leptron-release ssh-ed25519 {public}\n")
    # Release preparation needs a clean commit: the source archive holds exactly what was built.
    git = ["git", "-C", str(source), "-c", "user.name=Launcher QA", "-c", "user.email=qa@invalid",
           "-c", "commit.gpgsign=false"]
    date = {"GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
    subprocess.run(git + ["init", "-q"], check=True)
    subprocess.run(git + ["add", "-A"], check=True)
    subprocess.run(git + ["commit", "-q", "-m", "Launcher QA"], check=True, env=dict(os.environ, **date))
    commit = subprocess.run(git + ["rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    out = {}
    for version, folder in ((A, "a"), (A, "a-again"), (B, "b")):
        out[folder] = work / folder
        subprocess.run([sys.executable, "-I", "-B", str(source / "scripts/build-dist.py"), "--version", version,
                        "--out", str(out[folder]), "--signing-key", str(key), "--launcher",
                        "--appimage-cache", str(cache), "--offline", "--sources", str(sources)],
                       check=True, stdout=subprocess.DEVNULL)
    signers = work / "allowed_signers"
    signers.write_text(f"leptron-release ssh-ed25519 {public}\n")
    for folder, version in ((out["a"], A), (out["b"], B)):
        names = sorted(p.name for p in folder.iterdir())
        assert names == published(version), names
        manifest = folder / f"leptron-{version}.tar.gz.sha256"
        assert [line.split()[1] for line in manifest.read_text().splitlines()] == [
            f"leptron-{version}.tar.gz", f"leptron-{version}.install.sh",
            f"Leptron-Launcher-{version}-x86_64.AppImage", f"leptron-{version}-sources.tar.xz"]
        check_sources(folder / f"leptron-{version}-sources.tar.xz", version, commit)
        subprocess.run(["sha256sum", "--quiet", "-c", manifest.name], cwd=folder, check=True)
        with manifest.open("rb") as data:
            subprocess.run(["ssh-keygen", "-Y", "verify", "-f", str(signers), "-I", "leptron-release",
                            "-n", "leptron-release", "-s", str(manifest) + ".sig"], stdin=data, check=True,
                           stdout=subprocess.DEVNULL)
    for path in out["a"].iterdir():
        assert path.read_bytes() == (out["a-again"] / path.name).read_bytes(), path.name
    print("build: two complete signed releases verified (four payloads, source archives checked), "
          "A reproducible including its source archive", flush=True)
    return out, signers


def fresh_home(work, name):
    home = work / name
    home.mkdir()
    return home


def session_env(home):
    env = {k: v for k, v in os.environ.items() if k in (
        "DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "QT_QPA_PLATFORM", "LANG",
        "DBUS_SESSION_BUS_ADDRESS", "XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP", "PATH")}
    env.update(HOME=str(home), QT_LINUX_ACCESSIBILITY_ALWAYS_ON="1")
    return env


def cli(home, *args):
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}
    return subprocess.run([str(home / ".local/share/leptron/current/bin/leptron"), *args],
                          env=env, stdout=subprocess.PIPE, text=True, check=True).stdout


class Launcher:
    def __init__(self, command, home):
        self.home = home
        self.env = session_env(home)
        self.process = subprocess.Popen(command, env=self.env, cwd=str(home))
        self.gui = Driver(self.process.pid, self.env)
        wait(self.gui.root, "accessibility registration", 30)

    def click(self, name, timeout=30):
        """Click only an enabled, showing control: hidden stack pages are in the tree too."""
        def ready():
            for node in tree(self.gui.root()):
                states = node.get_state_set()
                if (node.get_name() == name and node.get_n_actions() > 0
                        and node.get_role() not in (Atspi.Role.LABEL, Atspi.Role.STATIC)
                        and states.contains(Atspi.StateType.ENABLED) and states.contains(Atspi.StateType.SHOWING)):
                    return node
        try:
            node = wait(ready, "enabled " + name, timeout)
        except AssertionError:
            for node in tree(self.gui.root()):
                if node.get_name() == name or node.get_name().startswith(("Refresh", "Leptron Launcher 0", "CLI ")):
                    states = [s.value_nick for s in node.get_state_set().get_states()]
                    print("state:", node.get_name(), node.get_role_name(), states, file=sys.stderr, flush=True)
            raise
        assert node.do_action(0), name

    def navigate(self, name):
        """Select a navigation entry as a screen reader would, then wait until its page shows."""
        item = wait(lambda: next((n for n in tree(self.gui.root()) if n.get_name() == name
                                  and n.get_role() in (Atspi.Role.LIST_ITEM, Atspi.Role.TABLE_CELL)), None), name)
        assert Atspi.Selection.select_child(item.get_parent(), item.get_index_in_parent()), name

    def text(self, start, timeout=30):
        try:
            return wait(lambda: self.gui.find(start), repr(start), timeout)
        except AssertionError:
            root = self.gui.root()
            names = [n.get_name() for n in tree(root)] if root else []
            print("visible:", [n for n in names if n], file=sys.stderr, flush=True)
            raise

    def toggle(self, start):
        item = wait(lambda: next((n for n in tree(self.gui.root()) if n.get_name().startswith(start)
                                  and n.get_role() == Atspi.Role.CHECK_BOX), None), start)
        assert item.do_action(0)

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=10)


def no_launcher_paths(home, image):
    """Nothing Leptron installed refers to the AppImage, its mount or extracted tree."""
    for folder in (home / ".local/share/leptron", home / ".local/bin", home / ".local/share/applications"):
        for path in folder.rglob("*") if folder.exists() else ():
            target = os.readlink(path) if path.is_symlink() else ""
            data = path.read_bytes() if path.is_file() and not path.is_symlink() else b""
            for marker in (os.fsencode(image), b"/.mount_", b"squashfs-root"):
                assert marker not in data and marker not in os.fsencode(target), (path, marker)


def first_run(work, release, signers, take_over=None, extracted=False):
    name = "first-run" + ("-take-over" if take_over else "-decline" if take_over is False else "") + \
           ("-extracted" if extracted else "")
    home = fresh_home(work, name)
    if take_over is not None:
        runtime = home / ".local/share/lepton/compatibilitytools.d/lepton_x86_64_qa"
        (runtime / "compat_tool/tools").mkdir(parents=True)
        (runtime / "lepton-runtime").write_text("#!/bin/sh\n")
        (runtime / "compat_tool/tools/leptron").write_text("#!/bin/sh\nexit 2\n")
        (runtime / "compat_tool/tools/leptron").chmod(0o755)
        (home / ".local/bin").mkdir(parents=True)
        (home / ".local/bin/leptron").symlink_to(runtime / "compat_tool/tools/leptron")
    # Renamed and moved: the Launcher must not depend on its file name or folder.
    image = home / "Downloads/any-name.AppImage"
    image.parent.mkdir(parents=True)
    shutil.copy2(release / f"Leptron-Launcher-{A}-x86_64.AppImage", image)
    command = [str(image)]
    if extracted:
        subprocess.run([str(image), "--appimage-extract"], cwd=str(image.parent), check=True,
                       stdout=subprocess.DEVNULL)
        command = [str(image.parent / "squashfs-root/AppRun")]
    app = Launcher(command, home)
    try:
        app.text("Install Leptron")
        app.text("This Launcher is signed")
        if take_over is not None:
            app.text("~/.local/bin/leptron is currently a Lepton Runtime")
            if take_over:
                app.toggle("Replace the Lepton Runtime")
        app.click("Install Leptron")
        app.text(f"Install Leptron {A} for your user account?")
        app.click("Install")
        # The Launcher restarts itself (exec, same process) with the installed CLI.
        app.text("Android Library", 60)
        app.navigate("Leptron")
        app.text(f"CLI {A} · Managed installation")
        app.text(f"Leptron Launcher {A} · AppImage")
        status = json.loads(cli(home, "self", "status", "--json"))
        assert status["managed"] and status["active_version"] == A, status
        assert (home / ".local/share/leptron/release-trust/anchor.json").is_file(), "trust not enrolled"
        link = home / ".local/bin/leptron"
        managed = os.path.realpath(home / ".local/share/leptron/current/bin/leptron")
        if take_over is False:
            assert "lepton_x86_64_qa" in os.readlink(link)
        else:
            assert os.path.realpath(link) == managed
        if take_over:
            record = json.loads((home / ".local/share/leptron/command.json").read_text())
            assert "lepton_x86_64_qa" in record["replaced_target"]
        no_launcher_paths(home, image)
    finally:
        app.close()
    # Removing the AppImage (and any extracted tree) leaves the installed CLI working.
    shutil.rmtree(image.parent)
    assert json.loads(cli(home, "version", "--json"))["version"] == A
    print(f"{name}: passed", flush=True)


def mismatch(work, releases):
    home = fresh_home(work, "mismatch")
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}
    subprocess.run(["sh", str(releases["b"] / f"leptron-{B}.install.sh"), "--bootstrap-trust", "--json"],
                   env=env, check=True, stdout=subprocess.DEVNULL, cwd="/")
    image = home / "Leptron-Launcher.AppImage"
    shutil.copy2(releases["a"] / f"Leptron-Launcher-{A}-x86_64.AppImage", image)
    app = Launcher([str(image)], home)
    try:
        app.navigate("Leptron")
        app.text(f"This Launcher carries Leptron {A}; the installed CLI is {B}")
        app.click(f"Install CLI {A}")
        app.text(f"Install Leptron {A} from this Launcher?")
        app.click("Install")
        app.text("Restart Leptron Launcher to use the matching CLI", 60)
        app.click("Restart Leptron Launcher")
        app.text(f"CLI {A} · Managed installation", 60)
        assert not app.gui.find(f"Install CLI {A}", True)
        status = json.loads(cli(home, "self", "status", "--json"))
        assert status["active_version"] == A and status["previous_version"] == B, status
    finally:
        app.close()
    print("mismatch: passed", flush=True)


def cli_checks(work, releases, signers):
    """Everything except the desktop: verification, the carried installer, the release installer, rollback."""
    for folder, version in ((releases["a"], A), (releases["b"], B)):
        manifest = folder / f"leptron-{version}.tar.gz.sha256"
        subprocess.run(["sha256sum", "--quiet", "-c", manifest.name], cwd=folder, check=True)
        with manifest.open("rb") as data:
            subprocess.run(["ssh-keygen", "-Y", "verify", "-f", str(signers), "-I", "leptron-release",
                            "-n", "leptron-release", "-s", str(manifest) + ".sig"], stdin=data, check=True,
                           stdout=subprocess.DEVNULL)
    home = fresh_home(work, "cli-only")
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}
    image = releases["a"] / f"Leptron-Launcher-{A}-x86_64.AppImage"
    subprocess.run([str(image), "--appimage-extract"], cwd=str(home), check=True, stdout=subprocess.DEVNULL)
    carried = home / "squashfs-root/cli"
    # Exactly what the Launcher runs on first run in a new home with a signed image.
    reply = json.loads(subprocess.run(
        ["/bin/sh", str(carried / f"leptron-{A}.install.sh"), "--json", "--bootstrap-trust",
         str(carried / f"leptron-{A}.tar.gz")], env=env, cwd="/", stdout=subprocess.PIPE, check=True).stdout)
    assert reply["state"] == "installed" and reply["trust"] == "established", reply
    shutil.rmtree(home / "squashfs-root")
    subprocess.run(["sh", str(releases["b"] / f"leptron-{B}.install.sh"), "--json"], env=env, cwd="/",
                   check=True, stdout=subprocess.DEVNULL)
    record = json.loads((home / f".local/share/leptron/versions/{B}/INSTALL-RECORD.json").read_text())
    launcher = releases["b"] / f"Leptron-Launcher-{B}-x86_64.AppImage"
    assert record["launcher_sha256"] == hashlib.sha256(launcher.read_bytes()).hexdigest()
    sources = releases["b"] / f"leptron-{B}-sources.tar.xz"
    assert record["sources_sha256"] == hashlib.sha256(sources.read_bytes()).hexdigest()
    for expected in (A, B):
        script = home / ".local/share/leptron/current/install.sh"
        subprocess.run(["sh", str(script), "--rollback", "--json"], env=env, cwd="/", check=True,
                       stdout=subprocess.DEVNULL)
        assert json.loads(cli(home, "self", "status", "--json"))["active_version"] == expected
    print("cli-only: signatures, carried installer with trust, release install and rollback passed", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--cache", type=Path, default=ROOT / "dist/appimage-inputs")
    parser.add_argument("--sources-cache", type=Path, default=Path.home() / "leptron-launcher-sources",
                        help="hash-checked source cache (gui/appimage/sources.py fetch)")
    parser.add_argument("--prepare", type=Path, help="only build and verify the releases into this new folder")
    parser.add_argument("--prebuilt", type=Path, help="use releases from --prepare (for hosts without Rust)")
    parser.add_argument("--cli-only", action="store_true", help="skip the desktop scenarios")
    args = parser.parse_args()
    if args.prepare:
        args.prepare.mkdir()
        releases, signers = build(args.prepare, args.cache.resolve(), args.sources_cache.resolve())
        shutil.rmtree(args.prepare / "source")
        shutil.rmtree(args.prepare / "a-again")
        for key in args.prepare.glob("release-key*"):
            key.unlink()  # The temporary private key never leaves the build host.
        print("prepared", args.prepare, flush=True)
        return
    if not args.cli_only:
        Atspi.init()
    with tempfile.TemporaryDirectory(prefix="leptron-launcher-qa-", dir=args.work) as tmp:
        work = Path(tmp)
        start = time.monotonic()
        if args.prebuilt:
            releases = {name: args.prebuilt.resolve() / name for name in ("a", "b")}
            signers = args.prebuilt.resolve() / "allowed_signers"
        else:
            releases, signers = build(work, args.cache.resolve(), args.sources_cache.resolve())
        image = releases["a"] / f"Leptron-Launcher-{A}-x86_64.AppImage"
        print("image", image.stat().st_size, hashlib.sha256(image.read_bytes()).hexdigest(), flush=True)
        cli_checks(work, releases, signers)
        if args.cli_only:
            print(f"all passed in {time.monotonic() - start:.1f} s", flush=True)
            return
        if not os.environ.get("QA_ONLY_MISMATCH"):
            first_run(work, releases["a"], signers)
            first_run(work, releases["a"], signers, take_over=True)
            first_run(work, releases["a"], signers, take_over=False)
            first_run(work, releases["a"], signers, extracted=True)
        mismatch(work, releases)
        print(f"all passed in {time.monotonic() - start:.1f} s", flush=True)


if __name__ == "__main__":
    main()
