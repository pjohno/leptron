# Leptron Launcher · notices

Leptron Launcher and the Leptron CLI are MIT licensed. See LICENSE. The `cli/`
folder holds the unmodified Leptron CLI distribution for this version, with
its own LICENSE, LICENSES/ and PROVENANCE.md inside the archive. See
inputs.sha256 for the exact identities of the inputs below.

This image contains the following independently licensed software:

- CPython 3.13.18 from python-build-standalone 20261215, with the bzip2,
  xz/liblzma and zlib libraries statically linked into its compression
  modules. See python/lib/python3.13/LICENSE.txt for the PSF licence. The
  interpreter is unchanged; the standard library is reduced for this program.
  https://github.com/astral-sh/python-build-standalone/releases/tag/20261215
- PySide6 Essentials and Shiboken6 6.11.3 from The Qt Company and contributors,
  with dynamically linked Qt 6.11.3 Core, DBus, Gui, Widgets, Svg, WaylandClient,
  XcbQpa and selected plugins, used under the LGPLv3. These Qt libraries also
  contain third-party code such as PCRE2, HarfBuzz, libpng and md4c. See
  licenses/ for the LGPLv3, GPLv3 and the wheel metadata. Sources and
  third-party notices: https://download.qt.io/archive/qt/6.11/6.11.3/ and
  https://doc.qt.io/qt-6/licenses-used-in-qt.html
- ICU 73 from the Qt wheel. See licenses/icu-LICENSE.
- AppImage type2-runtime fedfad51acc2860b2916a1eef32ba4a500ff31ef (MIT), with
  statically linked musl, libfuse (LGPL-2.1), squashfuse, zstd and zlib.
  See licenses/LICENSE.
  https://github.com/AppImage/type2-runtime/tree/fedfad51acc2860b2916a1eef32ba4a500ff31ef

To use compatible modified shared libraries, extract with --appimage-extract,
replace the libraries in squashfs-root/bindings and run squashfs-root/AppRun.
To use a modified libfuse, rebuild the runtime from its source and prepend it
to this image's SquashFS filesystem (it starts at the end of the runtime).
No restriction is imposed on reverse engineering for debugging modifications.

Development builds are not for redistribution. Before publication the
maintainer completes the notices and source offer described in
gui/appimage/LICENSING.md in the Leptron source repository.
