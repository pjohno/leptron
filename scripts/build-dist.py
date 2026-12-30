#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Build Leptron's distribution: leptron-VERSION.tar.gz, its .sha256 and
leptron-VERSION.install.sh and optionally a detached OpenSSH .sha256.sig.

With --launcher it also builds Leptron-Launcher-VERSION-x86_64.AppImage. The
image carries the exact archive and installer built here, with their own
two-line checksum file and signature, so its first-run installation is
verified like a manual one.

With --sources (release preparation, needs --launcher and a clean git
checkout) it also writes leptron-VERSION-sources.tar.xz, the corresponding
source of the image's components and of Leptron at HEAD. The release's
checksum file lists the payloads in order (archive, installer, Launcher,
sources) and is signed last. Every published release, including alpha,
beta and release-candidate builds, needs all four; builds without --sources
are for internal testing only.

The archive holds leptron-VERSION/ with the program (bin/, lib/) including a static native APK reader, its
documents and MANIFEST.sha256. It is reproducible: entries are sorted,
owned by 0:0 and dated SOURCE_DATE_EPOCH (default 2026-01-01).
"""
import argparse
import gzip
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
from leptron import release_signature, release_version, releases, self_auth, self_releases, self_trust

SHIPPED_DIRS = ("bin", "lib", "docs", "keys", "LICENSES")
SHIPPED_FILES = ("VERSION", "LICENSE", "PROVENANCE.md", "README.md", "INSTALL.md", "CHANGELOG.md")
DEFAULT_EPOCH = 1767225600  # 2026-01-01T00:00:00Z


TARGET = "x86_64-unknown-linux-musl"


def licence_files(folder):
    for path in sorted(folder.rglob("*")):
        if path.is_file() and path.name.upper().startswith(("LICENCE", "LICENSE", "COPYING", "COPYRIGHT", "NOTICE", "UNLICENSE")):
            yield path


def extractor_files():
    """Build the pinned helper and include the licences of its linked dependencies."""
    manifest = ROOT / "vendor/apk-info-extractor/Cargo.toml"
    target_dir = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "dist/native")).resolve()
    env = dict(os.environ, CARGO_TARGET_DIR=str(target_dir))
    env.setdefault("CC_x86_64_unknown_linux_musl", "musl-gcc")
    env.setdefault("CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER", "cc")
    args = ["--locked", "--manifest-path", str(manifest)]
    try:
        subprocess.run(["cargo", "build", *args, "--release", "--target", TARGET], env=env, check=True)
        meta = json.loads(subprocess.check_output(
            ["cargo", "metadata", *args, "--format-version", "1", "--filter-platform", TARGET], env=env))
        sysroot = Path(subprocess.check_output(["rustc", "--print", "sysroot"], env=env, text=True).strip())
        rust_version = subprocess.check_output(["rustc", "--version"], env=env, text=True).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"build-dist: APK extractor build failed. See INSTALL.md for the build requirements ({exc}).")
    binary = (target_dir / TARGET / "release/apk-info-extractor").read_bytes()
    if binary[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", binary, 18)[0] != 62:
        raise SystemExit("build-dist: expected a Linux x86_64 ELF APK extractor")
    table = struct.unpack_from("<Q", binary, 32)[0]
    size, count = struct.unpack_from("<HH", binary, 54)
    if any(struct.unpack_from("<I", binary, table + index * size)[0] == 3 for index in range(count)):
        raise SystemExit("build-dist: expected a static APK extractor with no ELF interpreter")
    files = [("lib/leptron/apk-info-extractor", binary, True)]
    prefix = "LICENSES/apk-extractor"
    linked = {node["id"] for node in meta["resolve"]["nodes"]}
    packages = [package for package in meta["packages"] if package["id"] in linked and package["source"]]
    notes = [f"APK extractor target: {TARGET}", rust_version, "Locked Cargo dependencies:"]
    for package in packages:
        name, version = package["name"], package["version"]
        folder = Path(package["manifest_path"]).parent
        notices = list(licence_files(folder))
        # This derive crate from the deku workspace ships without its licence
        # files. Include the matching workspace crate's notices.
        if not notices and name == "deku_derive":
            folder = folder.with_name(f"deku-{version}")
            notices = list(licence_files(folder))
        if not notices and name in {"asc-arsc", "asc-axml"} and package["license"] == "Apache-2.0":
            notes.append(f"{name} {version}: Apache-2.0 (see LICENSES/asc-rs-Apache-2.0.txt)")
            continue
        if not notices:
            raise SystemExit(f"build-dist: review missing licence notices for {name} {version}")
        notes.append(f"{name} {version}: {package['license']}")
        for path in notices:
            files.append((f"{prefix}/{name}-{version}/{path.relative_to(folder).as_posix()}", path.read_bytes(), False))
    rust_docs = sysroot / "share/doc/rust"
    for path in [rust_docs / "COPYRIGHT-library.html", *sorted((rust_docs / "licenses").glob("*.txt"))]:
        if not path.is_file():
            raise SystemExit("build-dist: the Rust toolchain must include standard-library copyright notices")
        files.append((f"{prefix}/rust/{path.relative_to(rust_docs).as_posix()}", path.read_bytes(), False))
    files.append((f"{prefix}/BUILD.txt", ("\n".join(notes) + "\n").encode(), False))
    return files


def shipped(version):
    """(path in the archive, bytes, executable) for every shipped file."""
    found = []
    for name in SHIPPED_FILES:
        path = ROOT / name
        if path.is_file():
            data = version.encode() + b"\n" if name == "VERSION" else path.read_bytes()
            found.append((name, data, False))
    for folder in SHIPPED_DIRS:
        base = ROOT / folder
        if not base.is_dir():
            continue
        for parent, dirs, files in os.walk(str(base)):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            for name in sorted(files):
                if name.endswith(".pyc"):
                    continue
                path = Path(parent) / name
                if path.is_symlink():
                    raise SystemExit("build-dist: links are not shipped: {}".format(path))
                found.append((path.relative_to(ROOT).as_posix(), path.read_bytes(), os.access(str(path), os.X_OK)))
    return sorted(found)


def tar_bytes(version, files, epoch):
    top = "leptron-" + version
    manifest = "".join("{}  {}\n".format(hashlib.sha256(data).hexdigest(), name) for name, data, _ in files)
    entries = files + [("MANIFEST.sha256", manifest.encode(), False)]
    folders = sorted({"/".join(name.split("/")[:i]) for name, _, _ in entries for i in range(1, name.count("/") + 1)})
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as archive:
        def add(name, data=None, mode=0o755):
            info = tarfile.TarInfo(top + ("/" + name if name else ""))
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mtime = epoch
            if data is None:
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                archive.addfile(info)
            else:
                info.size = len(data)
                info.mode = mode
                archive.addfile(info, io.BytesIO(data))
        add("")
        for folder in folders:
            add(folder)
        for name, data, executable in sorted(entries):
            add(name, data, 0o755 if executable else 0o644)
    compressed = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=compressed, mtime=0, compresslevel=9) as stream:
        stream.write(raw.getvalue())
    return compressed.getvalue()


def installer(version, digest):
    preamble = (ROOT / "scripts/install-preamble.sh").read_text(encoding="utf-8")
    program = (ROOT / "lib/leptron/installer.py").read_text(encoding="utf-8")
    # Keep recovery independent of the active CLI. Embed the same trust code
    # used by the client, never import installed or staged code for verification.
    core = Path(self_trust.__file__).read_text(encoding="utf-8")
    core = core.split("# BEGIN standalone trust core")[1].split("# END standalone trust core")[0]
    embedded = Path(release_signature.__file__).read_text(encoding="utf-8") + core
    embedded += "\n" + Path(release_version.__file__).read_text(encoding="utf-8")
    before, rest = program.split("# BEGIN embedded dependencies")
    _, after = rest.split("# END embedded dependencies")
    program = before + embedded + after
    keyfile = ROOT / self_trust.KEY_FILE
    keys = []
    if keyfile.exists() and any(line.strip() and not line.lstrip().startswith("#")
                                for line in keyfile.read_text().splitlines()):
        keys = self_trust.bundled_keys(ROOT)
    program = program.replace("BOOTSTRAP_KEYS = []", "BOOTSTRAP_KEYS = " + repr(keys))
    for placeholder in ('VERSION = "__LEPTRON_VERSION__"', 'ARCHIVE_SHA256 = "__LEPTRON_ARCHIVE_SHA256__"'):
        if program.count(placeholder) != 1:
            raise SystemExit("build-dist: installer.py lacks " + placeholder)
    program = program.replace('VERSION = "__LEPTRON_VERSION__"', 'VERSION = "{}"'.format(version))
    program = program.replace('ARCHIVE_SHA256 = "__LEPTRON_ARCHIVE_SHA256__"', 'ARCHIVE_SHA256 = "{}"'.format(digest))
    return preamble.replace("__LEPTRON_VERSION__", version) + program


def progress(message):
    """Say what a slow or waiting step is doing; stdout stays the list of results."""
    print("build-dist: " + message, file=sys.stderr, flush=True)


def sign(data, key):
    """Sign only with an explicitly selected release key, then verify against the trusted source."""
    keys = self_trust.bundled_keys(ROOT)
    progress(f"signing with {key}; type its passphrase if asked")
    signature = subprocess.check_output(
        ["ssh-keygen", "-Y", "sign", "-q", "-f", str(key.resolve()), "-n", self_trust.RELEASE_NAMESPACE],
        input=data)
    self_trust.verify(data, signature, keys, self_trust.RELEASE_NAMESPACE)
    return signature


def launcher_image(path, args, version, embedded):
    """Build the AppImage beside the other outputs and return its sha256."""
    spec = importlib.util.spec_from_file_location("leptron_appimage", ROOT / "gui/appimage/build.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    try:
        return builder.build(path, args.appimage_cache, args.offline, version, embedded)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def source_archive(path, cache, version):
    """Write the corresponding-source archive of a release build and return its sha256."""
    dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=all"],
                           check=True, capture_output=True, text=True).stdout
    if dirty:
        raise SystemExit("build-dist: --sources needs a clean git checkout, so that the published "
                         "source is exactly what was built:\n" + dirty)
    spec = importlib.util.spec_from_file_location("leptron_sources", ROOT / "gui/appimage/sources.py")
    sources = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sources)
    if sources.bundle_name(version) != path.name:
        raise SystemExit("build-dist: source archive names disagree")
    progress("checking and packing the sources; this takes a few minutes")
    try:
        return sources.bundle(cache, version, path, "HEAD")
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default=str(ROOT / "dist"), help="output folder (default: dist/)")
    parser.add_argument("--version", help="build as this version instead of VERSION's (for tests)")
    parser.add_argument("--signing-key", type=Path, help="sign the release with an external OpenSSH key")
    parser.add_argument("--launcher", action="store_true", help="also build Leptron Launcher's AppImage")
    parser.add_argument("--appimage-cache", type=Path, help="hash-checked AppImage inputs (with --launcher)")
    parser.add_argument("--offline", action="store_true", help="use only the AppImage input cache")
    parser.add_argument("--sources", type=Path, metavar="CACHE",
                        help="release preparation: also write the corresponding-source archive from the "
                             "hash-checked source cache of gui/appimage/sources.py (needs --launcher)")
    args = parser.parse_args()
    if args.launcher != bool(args.appimage_cache):
        parser.error("--launcher needs --appimage-cache DIR, and the cache is used only with --launcher")
    if args.sources and not args.launcher:
        parser.error("--sources needs --launcher: the source archive belongs to the Launcher's release")
    version = args.version or (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    names = self_releases.asset_names(version)
    if args.signing_key and args.signing_key.resolve().is_relative_to(ROOT):
        parser.error("keep signing keys outside the source tree")
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH", DEFAULT_EPOCH))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    data = tar_bytes(version, sorted(shipped(version) + extractor_files()), epoch)
    digest = hashlib.sha256(data).hexdigest()
    archive, script = out / names["archive"], out / names["installer"]
    manifest, signature = out / names["manifest"], out / names["signature"]
    script_data = installer(version, digest).encode("utf-8")
    sums = {archive.name: digest, script.name: hashlib.sha256(script_data).hexdigest()}
    checksums = self_auth.manifest_bytes(names, sums)
    launcher, source = out / names["launcher"], out / names["sources"]
    # A rebuild must never leave an older signature, Launcher or source archive beside new bytes.
    for path in (signature, launcher, source):
        if path.is_symlink():
            parser.error(f"refusing to write through a link: {path}")
        path.unlink(missing_ok=True)
    if args.launcher:
        inner = sign(checksums, args.signing_key) if args.signing_key else None
        embedded = [(archive.name, data), (script.name, script_data), (manifest.name, checksums)]
        if inner:
            embedded.append((signature.name, inner))
        sums[launcher.name] = launcher_image(launcher, args, version, embedded)
        if args.sources:
            sums[source.name] = source_archive(source, args.sources, version)
        checksums = self_auth.manifest_bytes(names, sums)
    signed = sign(checksums, args.signing_key) if args.signing_key else None
    for path, content in ((archive, data), (script, script_data), (manifest, checksums)):
        if path.is_symlink():
            parser.error(f"refusing to write through a link: {path}")
        path.write_bytes(content)
    script.chmod(0o755)
    print("{}\n{}\n{}".format(archive, manifest, script))
    if args.launcher:
        print(launcher)
    if args.sources:
        print(source)
    elif args.signing_key:
        print("note: no source archive (--sources); this signed build is for internal testing only",
              file=sys.stderr)
    if signed:
        signature.write_bytes(signed)
        print(signature)
    print("sha256 {}".format(digest))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (releases.ReleaseError, subprocess.CalledProcessError, OSError) as exc:
        sys.exit(f"build-dist: {exc}")
