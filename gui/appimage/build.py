# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Build Leptron Launcher, a Type 2 AppImage using hash-locked binary inputs.

scripts/build-dist.py --launcher calls build() with the exact CLI distribution it
has just built, which the image carries in cli/ for its first-run installation.
Run directly, it builds a development image without an embedded CLI.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PY = "python/lib/python3.13"
QT = "PySide6/Qt"
PLUGINS = (
    "platforms/libqwayland", "platforms/libqxcb",
    "platformthemes/libqxdgdesktopportal",
    "wayland-decoration-client/libadwaita", "wayland-decoration-client/libbradient",
    "wayland-shell-integration/libxdg-shell", "wayland-graphics-integration-client/libqt-plugin-wayland-egl",
    "iconengines/libqsvgicon", "imageformats/libqsvg",
)
LIBS = ("Core", "Gui", "Widgets", "DBus", "Svg", "XcbQpa", "WaylandClient")
# Where each published version's corresponding sources live (never the
# pjohno/leptron releases, whose assets self-update checks strictly).
# The corresponding source is published in the same release as the image (self_releases.sources_name).
SOURCES_URL = "https://github.com/pjohno/leptron/releases/tag/v{version}"
SOURCES_ASSET = "leptron-{version}-sources.tar.xz"


def fetch(cache, offline):
    cache.mkdir(parents=True, exist_ok=True)
    for line in (HERE / "inputs.sha256").read_text().splitlines():
        digest, url = line.split()
        name = url.rsplit("/", 1)[-1]
        path = cache / name
        if not path.exists() and not offline:
            print("Fetching", path.name, flush=True)
            with urllib.request.urlopen(url, timeout=90) as stream, tempfile.NamedTemporaryFile(dir=cache) as tmp:
                shutil.copyfileobj(stream, tmp)
                tmp.flush()
                tmp.seek(0)
                if hashlib.file_digest(tmp, "sha256").hexdigest() != digest:
                    raise SystemExit(f"Changed upstream input: {url}")
                shutil.copyfile(tmp.name, path)
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Missing or incorrect input: {path}")
        yield path


def include_python(name):
    if name in ("python/bin/python3.13", PY + "/LICENSE.txt"):
        return True
    if not name.startswith(PY + "/"):
        return False
    relative = name[len(PY) + 1:]
    if relative.startswith("lib-dynload/"):
        return Path(name).name.split(".")[0] in {
            "_bisect", "_bz2", "_json", "_lzma", "_opcode", "_random", "_struct",
            "binascii", "math", "unicodedata", "zlib",
        }
    # Imports traced with -v plus codec, exception and lazy import support.
    modules = """
        __future__ _colorize _compression _opcode_metadata _weakrefset _collections_abc
        abc argparse ast base64 bisect bz2 codecs contextlib copy copyreg dataclasses dis
        enum fnmatch functools genericpath gettext glob inspect io keyword linecache locale
        lzma opcode operator os pkgutil posixpath random reprlib runpy shutil stat string
        struct tempfile textwrap threading token tokenize traceback types typing warnings weakref
    """
    return relative in {name + ".py" for name in modules.split()} or (
        name.endswith(".py") and relative.split("/")[0] in {
            "collections", "encodings", "importlib", "json", "logging", "pathlib", "re", "zipfile"
        })


def notices_text(version):
    """NOTICES.md with the corresponding-source location of this version."""
    if version:
        where = (f"for version {version} it is the file `{SOURCES_ASSET.format(version=version)}` in the same\n"
                 f"release as this image, {SOURCES_URL.format(version=version)}")
    else:
        where = ("this development image has no version. It is for internal testing only and must\n"
                 "not be redistributed, so no source archive is published for it; build one with\n"
                 "gui/appimage/sources.py in the Leptron source repository")
    return (HERE / "NOTICES.md").read_text().replace("@SOURCES@", where)


def populate(app, files, version=None, embedded=()):
    def put(name, data):
        target = app / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    for path in files:
        if path.name.endswith(".tar.gz"):
            with tarfile.open(path) as archive:
                for entry in archive:
                    if entry.isfile() and include_python(entry.name):
                        put(entry.name, archive.extractfile(entry).read())
        elif path.suffix == ".whl":
            with zipfile.ZipFile(path) as wheel:
                for name in wheel.namelist():
                    if (name in ("PySide6/support/__init__.py", "PySide6/support/deprecated.py",
                                 "shiboken6/Shiboken.abi3.so", "shiboken6/libshiboken6.abi3.so.6.11",
                                 "PySide6/libpyside6.abi3.so.6.11")
                            or (name.count("/") == 1 and name.endswith(".py"))
                            or name in [f"PySide6/Qt{mod}.abi3.so" for mod in LIBS[:3]]
                            or name in [f"{QT}/lib/libQt6{lib}.so.6" for lib in LIBS]
                            or name.startswith(QT + "/lib/libicu") and name.endswith(".so.73")
                            or name in [f"{QT}/plugins/{plugin}.so" for plugin in PLUGINS]):
                        put("bindings/" + name, wheel.read(name))
                    elif name.endswith(".dist-info/METADATA"):
                        put("licenses/" + name, wheel.read(name))
    # Licence texts and notices, generated from pinned sources by sources.py.
    for path in sorted((HERE / "notices").iterdir()):
        put("licenses/" + path.name, path.read_bytes())
    for rel in ("python/bin/python3.13", "bindings/shiboken6/Shiboken.abi3.so",
                *(f"bindings/{QT}/lib/libQt6{lib}.so.6" for lib in LIBS),
                *(f"bindings/{QT}/plugins/{plugin}.so" for plugin in PLUGINS)):
        if not (app / rel).is_file():
            raise SystemExit("Missing bundle input: " + rel)
    put("python/bin/qt.conf", b"[Paths]\nPrefix=../../bindings/PySide6/Qt\nPlugins=plugins\n")
    for name in ("AppRun", "boot.py", "inputs.sha256"):
        put(name, (HERE / name).read_bytes())
    put("NOTICES.md", notices_text(version).encode())
    desktop = (HERE / "leptron-launcher.desktop").read_text()
    metainfo = (HERE / "leptron-launcher.appdata.xml").read_text()
    if version:
        desktop, metainfo = (text.replace("@VERSION@", version) for text in (desktop, metainfo))
    else:
        desktop = desktop.replace("X-AppImage-Version=@VERSION@\n", "")
        metainfo = metainfo.replace('  <releases>\n    <release version="@VERSION@"/>\n  </releases>\n', "")
    put("leptron-launcher.desktop", desktop.encode())
    put("usr/share/metainfo/leptron-launcher.appdata.xml", metainfo.encode())
    if embedded:
        # The exact CLI release files, installed only by the normal installer on request.
        for name, data in embedded:
            put("cli/" + name, data)
        put("cli/release.json", json.dumps({"format": 1, "version": version,
                                            "files": sorted(name for name, _ in embedded)},
                                           sort_keys=True).encode() + b"\n")
    for path in [ROOT / "LICENSE", ROOT / "gui/leptron-gui", *(ROOT / "gui/leptron_gui").glob("*.py"),
                 *(ROOT / "extra/artwork").glob("leptron-icon-*.svg")]:
        put(path.relative_to(ROOT), path.read_bytes())
    (app / "leptron-launcher.svg").symlink_to("extra/artwork/leptron-icon-light.svg")
    (app / ".DirIcon").symlink_to("leptron-launcher.svg")
    for path in [app, *app.rglob("*")]:
        if not path.is_symlink():
            path.chmod(0o755 if path.is_dir() or path.name in ("python3.13", "AppRun") else 0o644)


def build(output, cache, offline=False, version=None, embedded=()):
    """Write the image to output (which must not exist) and return its sha256."""
    files = list(fetch(cache, offline))
    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp) / "AppDir"
        populate(app, files, version, embedded)
        image = Path(tmp) / "image"
        env = dict(os.environ)
        env.pop("SOURCE_DATE_EPOCH", None)
        subprocess.run(["mksquashfs", app, image, "-noappend",
                        "-all-root", "-no-xattrs", "-mkfs-time", "0", "-all-time", "0", "-reproducible",
                        "-comp", "zstd", "-Xcompression-level", "19", "-b", "512K", "-processors", "4", "-no-progress"], check=True, env=env)
        with output.open("xb") as out, image.open("rb") as src:
            out.write((cache / "runtime-x86_64").read_bytes())
            shutil.copyfileobj(src, out)
        output.chmod(0o755)
    return hashlib.sha256(output.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    print(build(args.output, args.cache, args.offline), args.output)


if __name__ == "__main__":
    main()
