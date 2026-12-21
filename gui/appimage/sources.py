# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Corresponding sources and notices for Leptron Launcher's AppImage (maintainer tool).

  sources.py fetch --cache DIR [--offline]        download and verify every pinned source
  sources.py notices --cache DIR [--check]        regenerate notices/ from those sources
  sources.py bundle --cache DIR --version V --out FILE [--revision REV]
  sources.py ci-log --log FILE                    compare type2-runtime's CI log with sources.json

sources.json pins every archive by SHA-256. notices/ holds the licence texts and
notices shipped in the image's licenses/ folder; each is generated from a pinned
source (or, for the libfuse change notice, from the facts recorded in
sources.json), so --check proves the committed copies match.
The bundle, leptron-VERSION-sources.tar.xz, is one deterministic tar (xz, preset 6)
with the exact sources, build materials, notices and the Leptron source at REV.
It is published in the same release as the Launcher (see SOURCES.md);
scripts/build-dist.py --sources builds it as part of release preparation.
"""
import argparse
import hashlib
import io
import json
import lzma
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import textwrap
import urllib.request

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NOTICES = HERE / "notices"
QT_VERSION = "6.11.3"

# Copied unchanged: notice file name, source archive, member inside it (None: the file itself).
COPIES = (
    ("LGPL-3.0-only.txt", "qtbase-everywhere-src-6.11.3.tar.xz", "qtbase-everywhere-src-6.11.3/LICENSES/LGPL-3.0-only.txt"),
    ("GPL-3.0-only.txt", "qtbase-everywhere-src-6.11.3.tar.xz", "qtbase-everywhere-src-6.11.3/LICENSES/GPL-3.0-only.txt"),
    ("pyside6-shiboken6-PSF-3.7.0.txt", "pyside-setup-everywhere-src-6.11.3.tar.xz",
     "pyside-setup-everywhere-src-6.11.3/sources/shiboken6/shibokenmodule/files.dir/shibokensupport/signature/PSF-3.7.0.txt"),
    ("apache-tika-NOTICE.txt", "apache-tika-NOTICE.txt", None),
    ("icu-73.2-LICENSE.txt", "icu4c-73_2-src.tgz", "icu/LICENSE"),
    ("openssl-3.5.10-LICENSE.txt", "openssl-3.5.10.tar.gz", "openssl-3.5.10/LICENSE.txt"),
    ("bzip2-1.0.8-LICENSE.txt", "bzip2-1.0.8.tar.gz", "bzip2-1.0.8/LICENSE"),
    ("xz-5.8.5-liblzma-COPYING.0BSD.txt", "xz-5.8.5.tar.gz", "xz-5.8.5/COPYING.0BSD"),
    ("zlib-1.4-LICENSE.txt", "zlib-1.4.tar.gz", "zlib-1.4/LICENSE"),
    ("type2-runtime-LICENSE.txt", "type2-runtime-fedfad51acc2860b2916a1eef32ba4a500ff31ef.tar.gz",
     "type2-runtime-fedfad51acc2860b2916a1eef32ba4a500ff31ef/LICENSE"),
    ("type2-runtime-libfuse-mount.c.diff", "type2-runtime-fedfad51acc2860b2916a1eef32ba4a500ff31ef.tar.gz",
     "type2-runtime-fedfad51acc2860b2916a1eef32ba4a500ff31ef/patches/libfuse/mount.c.diff"),
    ("libfuse-3.15.0-LICENSE.txt", "fuse-3.15.0.tar.xz", "fuse-3.15.0/LICENSE"),
    ("libfuse-3.15.0-LGPL2.txt", "fuse-3.15.0.tar.xz", "fuse-3.15.0/LGPL2.txt"),
    ("libfuse-3.15.0-AUTHORS.txt", "fuse-3.15.0.tar.xz", "fuse-3.15.0/AUTHORS"),
    ("squashfuse-0.5.2-LICENSE.txt", "squashfuse-0.5.2.tar.gz", "squashfuse-0.5.2/LICENSE"),
    ("zstd-1.5.6-LICENSE.txt", "zstd-1.5.6.tar.gz", "zstd-1.5.6/LICENSE"),
    ("zlib-1.3.2-LICENSE.txt", "zlib-1.3.2.tar.gz", "zlib-1.3.2/LICENSE"),
    ("musl-1.2.5-COPYRIGHT.txt", "musl-1.2.5.tar.gz", "musl-1.2.5/COPYRIGHT"),
    ("mimalloc-2.1.7-LICENSE.txt", "mimalloc-2.1.7.tar.gz", "mimalloc-2.1.7/LICENSE"),
)

# Third-party code in the shipped Qt targets, as listed by the official Qt 6.11.3
# SBOMs (qtbase, qtsvg and qtwayland binary packages) for Core, Gui, Widgets, DBus,
# XcbQpa, WaylandClient, Svg and the shipped plugins. Some are build inputs only;
# all are kept so that nothing is missed.
QT_ATTRIBUTIONS = {
    "qtbase": """pcre2 pcre2-sljit harfbuzz-ng libpng blake2 doubleconversion easing forkfd md4 md5
        rfc6234 sha1 sha3_endian sha3_keccak siphash tika-mimetypes tinycbor tlexpected
        unicode-character-database unicode-cldr libdbus-1-headers aglfn emoji-segmenter grayraster
        icc-srgb-color-profile md4c opengl-es2-headers opengl-headers pixman rhi-miniengine-d3d12-mipmap
        smooth-scaling-algorithm vulkan-xml-spec vulkanmemoryallocator webgradients xserverhelper
        extra-cmake-modules kwin xcb-xinput wayland-protocol wayland-xdg-shell-protocol
        wayland-xdg-activation wayland-xdg-decoration-protocol xdg-dialog-v1 xdg-foreign-unstable-v2
        fractional-scale-v1 wayland-pointer-gestures-protocol wayland-primary-selection-protocol
        wayland-session-management-protocol wayland-tablet-protocol wayland-text-input-unstable-v1
        wayland-text-input-unstable-v2 wayland-text-input-unstable-v3 wayland-viewporter-protocol
        wayland-xdg-output-protocol wlr-data-control-unstable-v1-protocol""".split(),
    "qtsvg": ["xsvg"],
    "qtwayland": [],
}

RULE = "-" * 78 + "\n"


def manifest():
    return json.loads((HERE / "sources.json").read_text())


def download(url, path, digest, offline):
    if not path.exists():
        if offline:
            raise SystemExit(f"Missing source (offline): {path.name}")
        print("Fetching", path.name, flush=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=120) as stream, tempfile.NamedTemporaryFile(dir=path.parent) as tmp:
            shutil.copyfileobj(stream, tmp)
            tmp.flush()
            tmp.seek(0)
            if hashlib.file_digest(tmp, "sha256").hexdigest() != digest:
                raise SystemExit(f"Changed upstream source: {url}")
            shutil.copyfile(tmp.name, path)
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise SystemExit(f"Missing or incorrect source: {path}")


def fetch(cache, offline=False):
    """Download (unless present) and verify every pinned file; return the archive list."""
    data = manifest()
    for entry in data["archives"]:
        path = cache / entry["file"]
        download(entry["url"], path, entry["sha256"], offline)
        if "commit" in entry:
            # GitHub commit archives name their commit in the pax header.
            with tarfile.open(path) as archive:
                if archive.pax_headers.get("comment") != entry["commit"]:
                    raise SystemExit(f"{path.name} is not commit {entry['commit']}")
    for entry in data["alpine_aports"]:
        download(entry["url"], cache / "alpine-aports" / entry["commit"] / entry["path"], entry["sha256"], offline)
    return data


class Archive:
    """Read members of one pinned source archive."""

    def __init__(self, path):
        self.path = path
        self.tar = tarfile.open(path)
        self.names = {member.name: member for member in self.tar.getmembers()}

    def read(self, name):
        member = self.names.get(name)
        while member is not None and member.issym():
            member = self.names.get(os.path.normpath(os.path.join(os.path.dirname(name), member.linkname)))
        if member is None or not member.isfile():
            raise SystemExit(f"{name} is not in {self.path.name}")
        return self.tar.extractfile(member).read()


def text_list(value):
    if value is None:
        return []
    return [value] if isinstance(value, str) else list(value)


def qt_third_party(cache):
    """One notice for the third-party code in the shipped Qt libraries and plugins."""
    out = [
        f"Third-party code in the Qt {QT_VERSION} libraries and plugins in this image\n",
        "\n",
        "Generated from the qt_attribution.json files of qtbase, qtsvg and qtwayland\n",
        f"{QT_VERSION}, selected with the official Qt {QT_VERSION} SBOMs for the shipped\n",
        "targets. Where a component offers a choice of licences, the first is used.\n",
        "Licence texts without a component file follow at the end.\n",
        "\n",
    ]
    shared = set()
    for module, wanted in QT_ATTRIBUTIONS.items():
        if not wanted:
            continue
        prefix = f"{module}-everywhere-src-{QT_VERSION}/"
        archive = Archive(cache / f"{module}-everywhere-src-{QT_VERSION}.tar.xz")
        entries = {}
        for name in sorted(archive.names):
            if name.endswith("/qt_attribution.json") and "/tests/" not in name and "/examples/" not in name:
                data = json.loads(archive.read(name).decode("utf-8"), strict=False)
                for item in data if isinstance(data, list) else [data]:
                    entries.setdefault(item["Id"], (name, item))
        for ident in wanted:
            if ident not in entries:
                raise SystemExit(f"Qt attribution {ident} not found in {module}")
            path, item = entries[ident]
            out += [RULE, f"{item.get('Name', ident)} {item.get('Version', '')}".rstrip() + "\n",
                    f"Qt module: {module} · attribution {ident} · {os.path.dirname(path[len(prefix):])}\n"]
            for label, key in (("Used in Qt", "QtUsage"), ("Homepage", "Homepage"), ("Licence", "License"),
                               ("SPDX", "LicenseId")):
                if item.get(key):
                    out.append(f"{label}: {' '.join(str(item[key]).split())}\n")
            copyright = text_list(item.get("Copyright"))
            if copyright:
                out += ["Copyright:\n", *("  " + line.rstrip() + "\n" for text in copyright for line in text.splitlines())]
            files = text_list(item.get("LicenseFile") or item.get("LicenseFiles"))
            for relative in files:
                member = os.path.normpath(os.path.join(os.path.dirname(path), relative))
                out += ["\n", archive.read(member).decode("utf-8").rstrip() + "\n"]
            if not files:
                expression = item.get("LicenseId", "")
                ids = [token for token in expression.replace("(", " ").replace(")", " ").split()
                       if token not in ("AND", "OR", "WITH")]
                # A choice uses its first licence; a conjunction needs every text.
                shared.update((module, token) for token in (ids[:1] if " OR " in expression else ids))
                out.append("Licence text: see the end of this file.\n")
            out.append("\n")
    for module, ident in sorted(shared):
        archive = Archive(cache / f"{module}-everywhere-src-{QT_VERSION}.tar.xz")
        out += [RULE, f"Licence text: {ident}\n", "\n",
                archive.read(f"{module}-everywhere-src-{QT_VERSION}/LICENSES/{ident}.txt").decode("utf-8").rstrip() + "\n",
                "\n"]
    return "".join(out).encode()


def cpython_incorporated(cache):
    text = Archive(cache / "Python-3.13.18.tar.xz").read("Python-3.13.18/Doc/license.rst").decode("utf-8")
    start = text.index("Licenses and Acknowledgements for Incorporated Software")
    header = ("CPython 3.13.18: licenses and acknowledgements for incorporated software\n"
              "(Doc/license.rst of the CPython 3.13.18 source, from this heading to the end).\n"
              "The interpreter's own licence is python/lib/python3.13/LICENSE.txt.\n\n")
    return (header + text[start:]).encode()


def change_notices(data):
    """Prominent notices of upstream modifications to LGPL code, from the facts in sources.json."""
    result = {}
    for entry in data.get("modifications", []):
        component = entry["component"]
        lines = [f"{component}: notice of modification", "",
                 f"The file {entry['file']} of {component} in this software was modified by",
                 f"{entry['by']}.", "It is not modified by Leptron (Leptron's own changes: "
                 f"{entry['leptron_changes']}).", "",
                 "What changed:", *textwrap.wrap(entry["description"], 76, initial_indent="  ",
                                                 subsequent_indent="  "), "",
                 f"The change is the patch {entry['patch']} of that project",
                 f"(SHA-256 {entry['patch_sha256']}),",
                 "shipped unchanged beside this notice and in the corresponding source.", "",
                 "Dates of the change, as recorded in the project's git history:"]
        for item in entry["history"]:
            lines.append(f"  {item['author_date'][:10]}  {item['change']}: commit {item['commit'][:12]}")
            lines.append(f"              by {item['author']}, \"{item['summary']}\"")
        lines += ["", "Source of these facts:", *textwrap.wrap(entry["history_source"] + ".", 76, break_on_hyphens=False,
                                                             initial_indent="  ", subsequent_indent="  ")]
        name = component.replace(" ", "-") + "-CHANGES.txt"
        result[name] = ("\n".join(lines) + "\n").encode()
    return result


def notices(cache):
    """The exact notice files, keyed by name, generated from the pinned sources."""
    archives = {}
    result = {}
    for name, source, member in COPIES:
        if member is None:
            result[name] = (cache / source).read_bytes()
            continue
        if source not in archives:
            archives[source] = Archive(cache / source)
        result[name] = archives[source].read(member)
    result[f"qt-{QT_VERSION}-third-party.txt"] = qt_third_party(cache)
    result["cpython-3.13.18-incorporated-software.txt"] = cpython_incorporated(cache)
    data = manifest()
    for entry in data.get("modifications", []):
        patch = result.get("type2-runtime-libfuse-mount.c.diff", b"")
        if hashlib.sha256(patch).hexdigest() != entry["patch_sha256"]:
            raise SystemExit(f"sources.json: the recorded patch of {entry['component']} differs from the pinned one")
    result.update(change_notices(data))
    return result


def check_notices(cache):
    expected = notices(cache)
    present = {path.name: path.read_bytes() for path in NOTICES.iterdir()} if NOTICES.is_dir() else {}
    problems = sorted(set(expected) ^ set(present)) + sorted(
        name for name in expected if name in present and expected[name] != present[name])
    return problems


def tar_add(tar, name, data=None, path=None, mode=0o644):
    info = tarfile.TarInfo(name)
    info.mode, info.mtime, info.uid, info.gid, info.uname, info.gname = mode, 0, 0, 0, "", ""
    if path is not None:
        info.size = path.stat().st_size
        with path.open("rb") as stream:
            tar.addfile(info, stream)
    else:
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))


def bundle_name(version):
    return f"leptron-{version}-sources.tar.xz"


def bundle(cache, version, out, revision="HEAD"):
    """Write leptron-VERSION-sources.tar.xz deterministically; return its sha256.
    The tar is byte-for-byte reproducible; the xz layer also depends on the liblzma version."""
    data = fetch(cache, offline=True)
    problems = check_notices(cache)
    if problems:
        raise SystemExit("notices/ differs from the pinned sources: " + ", ".join(problems))
    top = f"leptron-{version}-sources/"
    source = subprocess.run(["git", "-C", str(ROOT), "-c", "tar.umask=0022", "archive", "--format=tar",
                             f"--prefix=leptron-{version}/", revision], check=True, capture_output=True).stdout
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", revision + "^{commit}"], check=True,
                            capture_output=True, text=True).stdout.strip()
    files = [("README.md", (HERE / "SOURCES.md").read_bytes(), None, 0o644),
             ("sources.json", (HERE / "sources.json").read_bytes(), None, 0o644),
             ("leptron-source.txt", f"Leptron {version} source: commit {commit}\n".encode(), None, 0o644),
             (f"leptron-{version}-source.tar", source, None, 0o644)]
    for path in sorted((HERE / "relink").iterdir()):
        files.append(("relink/" + path.name, path.read_bytes(), None, 0o755 if path.suffix == ".sh" else 0o644))
    for name, content in sorted(notices(cache).items()):
        files.append(("notices/" + name, content, None, 0o644))
    for entry in data["archives"]:
        files.append(("upstream/" + entry["file"], None, cache / entry["file"], 0o644))
    for entry in data["alpine_aports"]:
        files.append((f"upstream/alpine-aports/{entry['commit']}/{entry['path']}", None,
                      cache / "alpine-aports" / entry["commit"] / entry["path"], 0o644))
    files.sort(key=lambda item: item[0])
    sums = []
    for name, content, path, _ in files:
        digest = hashlib.sha256(content if path is None else path.read_bytes()).hexdigest()
        sums.append(f"{digest}  {name}\n")
    files.append(("SHA256SUMS", "".join(sums).encode(), None, 0o644))
    with out.open("xb") as stream, \
            lzma.LZMAFile(stream, "wb", format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC64, preset=6) as packed, \
            tarfile.open(fileobj=packed, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, content, path, mode in files:
            tar_add(tar, top + name, content, path, mode)
    digest = hashlib.sha256()
    with out.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def check_ci_log(log):
    """Compare the Alpine packages installed in type2-runtime's CI job with sources.json.
    Returns (sha256 of the log, list of problems). The log stays evidence: keep it and its sha256."""
    data = log.read_bytes()
    expected = manifest()["runtime_build"]["packages"]
    installed = {}
    for name, version in re.findall(r"Installing (\S+) \(([^)\s]+)\)", data.decode("utf-8", "replace")):
        installed.setdefault(name, set()).add(version)
    problems = []
    for name, version in expected.items():
        found = installed.get(name, set())
        if not found:
            problems.append(f"{name}: not installed in this log")
        elif not all(v == version or v.startswith(version + "-") for v in found):
            problems.append(f"{name}: log has {', '.join(sorted(found))}, sources.json has {version}")
    return hashlib.sha256(data).hexdigest(), problems


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("fetch", "notices", "bundle", "ci-log"))
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--log", type=Path, help="with ci-log: the downloaded type2-runtime CI job log")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--check", action="store_true", help="with notices: compare, change nothing")
    parser.add_argument("--version")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--revision", default="HEAD")
    args = parser.parse_args()
    if args.command == "ci-log":
        if not args.log:
            parser.error("ci-log needs --log FILE")
        digest, problems = check_ci_log(args.log)
        print(f"{digest}  {args.log.name}")
        for problem in problems:
            print("MISMATCH", problem)
        if problems:
            sys.exit(1)
        print("The log confirms every runtime package version in sources.json.")
        return
    if not args.cache:
        parser.error(args.command + " needs --cache DIR")
    if args.command == "fetch":
        fetch(args.cache, args.offline)
        print("All pinned sources present and verified.")
    elif args.command == "notices":
        fetch(args.cache, offline=True)
        if args.check:
            problems = check_notices(args.cache)
            if problems:
                sys.exit("notices/ differs from the pinned sources: " + ", ".join(problems))
            print("notices/ matches the pinned sources.")
        else:
            if NOTICES.exists():
                shutil.rmtree(NOTICES)
            NOTICES.mkdir()
            for name, content in notices(args.cache).items():
                (NOTICES / name).write_bytes(content)
            print("Wrote", len(list(NOTICES.iterdir())), "notices.")
    else:
        if not (args.version and args.out):
            parser.error("bundle needs --version and --out")
        print(bundle(args.cache, args.version, args.out, args.revision), args.out)


if __name__ == "__main__":
    main()
