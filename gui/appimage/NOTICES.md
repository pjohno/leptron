# Leptron GUI · internal qualification image

The frontend and icon are MIT licensed. See LICENSE. This experimental image
contains the following independently licensed software. No Leptron CLI or
Lepton Runtime is included. See inputs.sha256 for exact input identities.

- CPython 3.13.18 from python-build-standalone 20261215. See
  python/lib/python3.13/LICENSE.txt for the PSF license and acknowledgments.
  The interpreter is unchanged. The standard library is reduced for this GUI.
  https://github.com/astral-sh/python-build-standalone/releases/tag/20261215
- PySide6 Essentials and Shiboken6 6.11.3 from The Qt Company and contributors,
  with dynamically linked Qt 6.11.3 Core, DBus, Gui, Widgets, Svg, WaylandClient,
  XcbQpa and selected plugins. The LGPLv3 option is intended. See licenses/
  for LGPLv3, GPLv3 and the wheel metadata. Sources and third-party notices
  are indexed at https://download.qt.io/archive/qt/6.11/6.11.3/ and
  https://doc.qt.io/qt-6/licenses-used-in-qt.html .
- ICU 73 from the Qt wheel. See licenses/icu-LICENSE.
- AppImage type2-runtime fedfad51acc2860b2916a1eef32ba4a500ff31ef.
  See licenses/LICENSE for its MIT terms and linked components including
  libfuse. https://github.com/AppImage/type2-runtime/tree/fedfad51acc2860b2916a1eef32ba4a500ff31ef

To use compatible modified shared libraries, extract with --appimage-extract,
replace the libraries in squashfs-root/bindings and run squashfs-root/AppRun.
No restriction is imposed on reverse engineering for debugging modifications.

This build is for internal testing. Before redistribution review the exact
component sources, third-party notices, relinking materials and source
delivery obligations described in gui/appimage/README.md in the checkout.
