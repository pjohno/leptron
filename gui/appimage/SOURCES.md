# Leptron · corresponding source of release VERSION

This archive, `leptron-VERSION-sources.tar.xz`, is published in the same
release as `Leptron-Launcher-VERSION-x86_64.AppImage`, and the release's
signed checksum file lists both. It holds the exact source of every component
in that image, the changes made to them, the build scripts and configuration,
and the notices. With it you can rebuild the image, rebuild the libraries it
uses (with your own modifications), and put them in the image in place of
the originals. No Leptron signing key is needed for any of this. It is made
by `scripts/build-dist.py --sources` (through `gui/appimage/sources.py
bundle`) in the Leptron repository, from the commit it was released from.

Check it first, inside the unpacked `leptron-VERSION-sources/` folder:

```sh
sha256sum -c SHA256SUMS
```

`sources.json` lists each upstream archive with its original URL, SHA-256,
licence and an independent upstream check (Qt's MD5 list, the PySide
`.sha256` file, Alpine's SHA-512 recipe sums, ICU's SHASUM512, or the pins
in python-build-standalone and type2-runtime).

## Contents

| Path | What it is |
|---|---|
| `leptron-VERSION-source.tar` | Leptron and Leptron Launcher at the commit in `leptron-source.txt` (MIT) |
| `notices/` | the licence texts and notices shipped in the image's `licenses/` |
| `relink/` | scripts to rebuild the AppImage runtime and swap it into an image, and the tested Qt build environment (`qt-build-environment.Containerfile`) |
| `upstream/qtbase-, qtsvg-, qtwayland-everywhere-src-6.11.3.tar.xz` | Qt 6.11.3 source (LGPL-3.0-only) |
| `upstream/pyside-setup-everywhere-src-6.11.3.tar.xz` | PySide6 and Shiboken6 6.11.3 source, with the wheel build scripts (LGPL-3.0-only) |
| `upstream/*-Linux-RHEL_9_6-GCC-Linux-RHEL_9_6-X86_64.7z` | The Qt Company's official 6.11.3 builds, the same bytes as the libraries in the image: `config_*.opt` (configure options), `config_*.summary`, SBOMs, headers and CMake files |
| `upstream/qt5-3bc7aa8….tar.gz` | the Qt 6.11.3 superproject commit those builds name, with The Qt Company's CI build configuration in `coin/` |
| `upstream/icu-linux-Rhel8.6-x86_64.7z`, `upstream/icu4c-73_2-src.tgz` | ICU 73.2 as built for Qt, and its source |
| `upstream/fuse-3.15.0.tar.xz` | libfuse 3.15.0 source (LGPL-2.1), unmodified as released; the change made for the runtime is the type2-runtime patch below, described in `notices/libfuse-3.15.0-CHANGES.txt` |
| `upstream/type2-runtime-fedfad5….tar.gz` | AppImage runtime source, the libfuse patch `patches/libfuse/mount.c.diff` and its build scripts (MIT) |
| `upstream/squashfuse-0.5.2.tar.gz`, `zstd-1.5.6`, `zlib-1.3.2`, `musl-1.2.5`, `mimalloc-2.1.7` | the other libraries statically linked into the runtime |
| `upstream/alpine-aports/` | Alpine 3.21 build recipes and patches of the zlib, zstd, musl and mimalloc packages the published runtime was linked with |
| `upstream/Python-3.13.18.tar.xz`, `python-build-standalone-e71e642….tar.gz` | CPython source and the scripts and pins that built the interpreter |
| `upstream/openssl-3.5.10`, `bzip2-1.0.8`, `xz-5.8.5`, `zlib-1.4` | libraries statically linked into the interpreter |
| `upstream/apache-tika-NOTICE.txt` | NOTICE of the Apache Tika MIME data compiled into Qt Core |

The image is assembled from binary inputs (`gui/appimage/inputs.sha256` in
the Leptron source): The Qt Company's PySide6 Essentials and Shiboken6
wheels, python-build-standalone's CPython and the AppImage project's
runtime. The Qt libraries in the wheel are byte-identical to the official
Qt 6.11.3 RHEL 9.6 builds in `upstream/`; ICU differs only in its RUNPATH
entry. The upstream archives above are the sources those binaries were
built from.

## Rebuild the image

From the Leptron source (see its `INSTALL.md` and `gui/appimage/README.md`):

```sh
tar xf leptron-VERSION-source.tar && cd leptron-VERSION
sh scripts/build-dist.sh --launcher --appimage-cache CACHE --out OUT
```

## Use modified Qt, PySide6 or Shiboken6 libraries

The libraries are ordinary shared libraries found through `$ORIGIN`
search paths. Build a compatible modified version and put it in place:

```sh
./Leptron-Launcher-VERSION-x86_64.AppImage --appimage-extract
cp libQt6Core.so.6.11.3 squashfs-root/bindings/PySide6/Qt/lib/libQt6Core.so.6
./squashfs-root/AppRun
```

| In the image | Built from |
|---|---|
| `bindings/PySide6/Qt/lib/libQt6*.so.6` | qtbase (Core, Gui, Widgets, DBus, XcbQpa, WaylandClient), qtsvg (Svg) |
| `bindings/PySide6/Qt/plugins/…` | qtbase, qtsvg (`iconengines`, `imageformats`), qtwayland (`wayland-decoration-client/libadwaita.so`) |
| `bindings/PySide6/Qt/lib/libicu*.so.73` | ICU 73.2 |
| `bindings/PySide6/*.abi3.so*`, `bindings/shiboken6/*.abi3.so*` | pyside-setup |

A compatible library must be Qt 6.11.3 with the same configuration. Use a
RHEL 9 compatible system with GCC 11 (as The Qt Company did) and the
official options from `config_qtbase.opt` in the qtbase package.
`relink/qt-build-environment.Containerfile` is the AlmaLinux 9 environment
in which the steps below were tested. For
example, for Qt Core, with ICU headers from `icu4c-73_2-src.tgz` and the
ICU libraries from the ICU package in `ICU_ROOT`:

```sh
mkdir build && cd build
../qtbase-everywhere-src-6.11.3/configure -prefix "$PWD/install" -release -nomake examples -nomake tests \
  -qt-libjpeg -qt-libpng -qt-pcre -qt-harfbuzz -qt-doubleconversion -no-libudev -bundled-xcb-xinput \
  -- -DOpenGL_GL_PREFERENCE=LEGACY -DICU_ROOT="$ICU_ROOT"
ninja Core
cmake --install src/corelib --prefix "$PWD/install"   # install/lib/libQt6Core.so.6.11.3, RUNPATH $ORIGIN
diff config.summary config_qtbase.summary             # from the official qtbase package
```

Install the development packages that make your `config.summary` match the
official one for the module you replace (the summary lists every detected
feature; for Qt Gui this includes the Vulkan headers). Check the result
against the official library, for example that the exported symbols agree:

```sh
diff <(nm -D --defined-only --with-symbol-versions official/libQt6Core.so.6.11.3 | awk '{print $NF}' | sort) \
     <(nm -D --defined-only --with-symbol-versions install/lib/libQt6Core.so.6.11.3 | awk '{print $NF}' | sort)
```

Other modules can be built against the official build: unpack the three Qt
packages into one folder (keeping symbolic links, `7z x -snl`) and pass it
as `CMAKE_PREFIX_PATH`:

```sh
cmake -S qtsvg-everywhere-src-6.11.3 -B build-svg -G Ninja -DCMAKE_PREFIX_PATH="$QT" -DCMAKE_BUILD_TYPE=Release
ninja -C build-svg Svg
cmake --install build-svg/src/svg --prefix "$PWD/install-svg"
```

PySide6 and Shiboken6, with libclang and Python 3.10 or later:

```sh
cd pyside-setup-everywhere-src-6.11.3
python3 -m pip install -r requirements.txt
LLVM_INSTALL_DIR=/usr python3 setup.py build --qtpaths="$QT/bin/qtpaths" --limited-api=yes \
  --module-subset=Core,Gui,Widgets --ignore-git
```

The results are in `build/*/package_for_wheels/PySide6/` and `…/shiboken6/`.
A plain build points its modules at the build machine's Qt. Give them the
wheel's search path before copying them into `squashfs-root/bindings/`:

```sh
for f in libpyside6.abi3.so.6.11 QtCore.abi3.so QtGui.abi3.so QtWidgets.abi3.so; do
  patchelf --force-rpath --set-rpath '$ORIGIN/:$ORIGIN/Qt/lib:$ORIGIN/../shiboken6/' "PySide6/$f"
done
```

To make a new image with the changed files, pack the tree and put the
runtime in front of it:

```sh
mksquashfs squashfs-root image.squashfs -root-owned -noappend -comp zstd
cat runtime-x86_64 image.squashfs > Leptron-Launcher-modified.AppImage
chmod +x Leptron-Launcher-modified.AppImage
```

## Use a modified libfuse

libfuse is statically linked into the AppImage runtime, the small program at
the start of the image. Rebuild the runtime with your libfuse changes and
put it in front of the unchanged SquashFS filesystem:

```sh
relink/rebuild-runtime.sh upstream out my-libfuse-change.diff
relink/replace-runtime.sh out/runtime-x86_64 Leptron-Launcher-VERSION-x86_64.AppImage modified.AppImage
```

`rebuild-runtime.sh` follows type2-runtime's own build (Alpine 3.21, clang,
`patches/libfuse/mount.c.diff`, then your patches) in a podman or docker
container. It writes the Alpine package list it used to
`out/runtime-build-packages.txt`. Alpine updates its 3.21 packages over time,
so zlib, Zstandard and musl may be newer than those in the published runtime
(zlib 1.3.2-r1, zstd 1.5.6-r2, musl 1.2.5-r11, mimalloc2 2.1.7-r0). Their exact
recipes are in `upstream/alpine-aports/` and can be built with Alpine's
`abuild` if you need the same versions. Without a container, follow the
same steps on any Alpine 3.21 system.

## Limits of the rebuild procedure

The procedure above was tested by rebuilding Qt Core, Qt SVG, Shiboken6 and
PySide6 from this archive and running the Launcher with all of them in
place. Know its limits:

- Rebuilt libraries are compatible, not byte-identical: The Qt Company's own
  build machines are not reproduced. Exported symbols and feature headers
  matched the official libraries in the tested builds.
- Your `config.summary` may differ from the official one where the build
  machine had other development packages: the tested Qt Core build differed
  only in debug information, OpenSSL, GSSAPI and Vulkan, none of which the
  Launcher uses. Install the matching packages if you need those features.
- The other Qt libraries and plugins in the image (Gui, Widgets, D-Bus,
  XCB and Wayland support, the decoration plugin) come from the same qtbase
  and qtwayland sources and the same configure step, but were not rebuilt
  one by one in the test.
- ICU is the build that comes with Qt. Its source is here; rebuilding it is
  ICU's own documented process and was not part of the test.
- PySide6's `requirements.txt` installs current build tools from PyPI, and
  libclang comes from the build system, so those versions can differ from
  The Qt Company's.
- The AppImage runtime rebuilt with `relink/rebuild-runtime.sh` uses the
  Alpine 3.21 packages current at the time (see above).

## Licences

`notices/` (the image's `licenses/`) holds every licence text and notice.
The image's `NOTICES.md` explains which applies to which component. Qt,
PySide6 and Shiboken6 are used under the GNU LGPL version 3; libfuse under
the GNU LGPL version 2.1. Everything else is under permissive licences.
