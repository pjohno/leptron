# Leptron Launcher · notices

Leptron Launcher and the Leptron CLI are MIT licensed: see `LICENSE`. The
`cli/` folder holds the unmodified Leptron CLI distribution for this version,
with its own `LICENSE`, `LICENSES/` and `PROVENANCE.md` inside the archive.
`inputs.sha256` identifies the exact binary inputs listed below. The licence
texts and notices referred to here are in `licenses/`.

## Corresponding source

The complete corresponding source of the software below is published with
the Launcher: @SOURCES@.
The release's signed checksum file lists it beside the image. It contains
the exact upstream source archives, the libfuse modification, the build
scripts and configuration used, the Leptron source, these notices and
instructions for rebuilding, replacing and relinking the libraries. It is
kept for as long as the release that contains this image.

## Software in this image

**Qt 6.11.3** from The Qt Company: Qt Core, Gui, Widgets, D-Bus, SVG,
Wayland Client and XCB QPA libraries and the platform, theme, Wayland shell,
decoration, EGL and SVG plugins, dynamically linked and used under the GNU
Lesser General Public License version 3 (`licenses/LGPL-3.0-only.txt`, which
supplements the GNU GPL version 3 in `licenses/GPL-3.0-only.txt`). They are the
unmodified official Qt 6.11.3 binaries. These libraries contain third-party code,
listed with its copyright notices and licences in
`licenses/qt-6.11.3-third-party.txt`, including PCRE2, HarfBuzz, libpng,
md4c, double-conversion, TinyCBOR, the Unicode data, Wayland protocols and
the MIME data of Apache Tika (`licenses/apache-tika-NOTICE.txt`).
Portions of this software are copyright © 2016 The FreeType Project
(www.freetype.org). All rights reserved.

**PySide6 Essentials and Shiboken6 6.11.3** from The Qt Company, unmodified,
used under the GNU LGPL version 3 (as above; see also the wheel metadata in
`licenses/*.dist-info/`). Parts derived from Python are under the PSF licence
in `licenses/pyside6-shiboken6-PSF-3.7.0.txt`.

**ICU 73.2** (Unicode licence, `licenses/icu-73.2-LICENSE.txt`), the build
that comes with Qt, with only its library search path entry changed from
RPATH to RUNPATH by the PySide6 wheel.

**CPython 3.13.18** from python-build-standalone 20261215 (PSF licence,
`python/lib/python3.13/LICENSE.txt`). Summary of changes to Python:
python-build-standalone builds CPython with its own patches to the build
system and to some source files (for example `getpath`, so that the
relocatable interpreter finds its standard library), builds many extension
modules into the interpreter and strips debug symbols. The exact patches
are `cpython-unix/patch-*.patch`, applied by `cpython-unix/build-cpython.sh`,
in its source. Leptron does not modify the
interpreter or any module; it ships only the part of the standard library the
Launcher uses. The acknowledgements for code incorporated into
CPython are in `licenses/cpython-3.13.18-incorporated-software.txt`. The
interpreter and its modules statically contain OpenSSL 3.5.10 (Apache
License 2.0, `licenses/openssl-3.5.10-LICENSE.txt`), bzip2 1.0.8
(`licenses/bzip2-1.0.8-LICENSE.txt`), liblzma from XZ Utils 5.8.5 (0BSD,
`licenses/xz-5.8.5-liblzma-COPYING.0BSD.txt`) and zlib 1.4
(`licenses/zlib-1.4-LICENSE.txt`).

**AppImage type2-runtime** at commit fedfad51acc2860b2916a1eef32ba4a500ff31ef
(MIT, `licenses/type2-runtime-LICENSE.txt`), the program at the start of this
file. It is statically linked with:

- **libfuse 3.15.0**, under the GNU Lesser General Public License version 2.1
  (`licenses/libfuse-3.15.0-LGPL2.txt`, `licenses/libfuse-3.15.0-LICENSE.txt`,
  authors in `licenses/libfuse-3.15.0-AUTHORS.txt`). The AppImage project
  **modified** `lib/mount.c` with `licenses/type2-runtime-libfuse-mount.c.diff`
  so that the fusermount helper is taken from the `FUSERMOUNT_PROG`
  environment variable. `licenses/libfuse-3.15.0-CHANGES.txt` describes the
  change and gives its dates from that project's history. Leptron made no
  changes to libfuse.
- squashfuse 0.5.2 (BSD-2-Clause, `licenses/squashfuse-0.5.2-LICENSE.txt`)
- Zstandard 1.5.6 (BSD-3-Clause, `licenses/zstd-1.5.6-LICENSE.txt`; Zstandard
  is offered under BSD-3-Clause or GPL-2.0, and is used here under BSD-3-Clause)
- zlib 1.3.2 (`licenses/zlib-1.3.2-LICENSE.txt`)
- musl libc 1.2.5 (MIT, `licenses/musl-1.2.5-COPYRIGHT.txt`)
- mimalloc 2.1.7 (MIT, `licenses/mimalloc-2.1.7-LICENSE.txt`)

## Licence choices

Where a component is offered under a choice of licences, it is used under
the permissive one: the FreeType rasterizer in Qt Gui under the FreeType
License (FTL), the D-Bus headers used by Qt D-Bus under the Academic Free
License 2.1, the BLAKE2 reference code under CC0-1.0, the Vulkan API registry
headers under the MIT licence, and Zstandard under BSD-3-Clause. Qt, PySide6
and Shiboken6 are used under the GNU LGPL version 3.

## Using modified versions of the libraries

To use compatible modified Qt, PySide6, Shiboken6 or ICU libraries, extract
the image with `--appimage-extract`, replace the files under
`squashfs-root/bindings/` and run `squashfs-root/AppRun`. To use a modified
libfuse, rebuild the runtime from its source with the modified library and
put it in front of this image's SquashFS filesystem, which starts where the
runtime ends. The source archive above includes instructions and scripts for
both. Reverse engineering to debug such modifications is not restricted. No
signing key is needed: the image does not check its own contents. Only the
official release and self-update checks need Leptron's release signature,
and they are not part of running a modified image.
