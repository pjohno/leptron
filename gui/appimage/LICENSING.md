# Leptron Launcher AppImage · licence inventory and redistribution obligations

Status on 21 December 2026: **inventory complete for the pinned inputs; publication
still blocked** on the outstanding items at the end. Nothing has been published.
`NOTICES.md` is the short notice shipped inside the image. This file is for the
maintainer and is not shipped.

The inventory was taken from the pinned inputs in `inputs.sha256` and the
built image: the file list, ELF `NEEDED` entries and version strings in each
binary. Static components found only by version strings are marked
*identified*. Confirm them against the upstream attribution files listed
under each component before publication.

## What the image contains

| Component | Version | Licence | How it is included | Notices in the image |
|---|---|---|---|---|
| Leptron Launcher (gui/, AppRun, boot.py, icons, metadata) | release version | MIT | source files | `LICENSE` |
| Leptron CLI distribution (`cli/`) | same as the image | MIT, plus its own bundled notices | unmodified release archive and installer, used only by the installer | inside the archive: `LICENSE`, `LICENSES/`, `PROVENANCE.md` |
| CPython (python-build-standalone 20261215, install_only_stripped) | 3.13.18 | PSF-2.0 | interpreter, reduced standard library (allowlist in `build.py`) | `python/lib/python3.13/LICENSE.txt` |
| bzip2 (static in `_bz2`) | 1.0.8 (identified) | bzip2-1.0.6 | statically linked by python-build-standalone | **missing**, see O3 |
| xz / liblzma (static in `_lzma`) | identified, version not printed | 0BSD (liblzma since 5.6; public domain before) | static | **missing**, see O3 |
| zlib (static in Python's `zlib` module) | 1.4 (identified) | Zlib | static | **missing**, see O3 |
| PySide6 Essentials | 6.11.3 | LGPL-3.0-only (also GPL-2.0/3.0, commercial) | Python bindings, shared libraries | `licenses/LGPL-3.0-only.txt`, `licenses/GPL-3.0-only.txt`, wheel `METADATA` |
| Shiboken6 | 6.11.3 | LGPL-3.0-only (also GPL, commercial) | shared library | as above |
| Qt Core, Gui, Widgets, DBus, Svg, WaylandClient, XcbQpa | 6.11.3 | LGPL-3.0-only (also GPL-2.0/3.0, commercial) | shared libraries in `bindings/PySide6/Qt/lib`, dynamically linked | as above |
| Qt plugins: platforms (wayland, xcb), platformthemes (xdgdesktopportal), wayland decoration (adwaita, bradient), shell (xdg-shell), EGL graphics integration, SVG icon engine and image format | 6.11.3 | LGPL-3.0-only | shared libraries | as above |
| ICU (libicudata, libicui18n, libicuuc from the Qt wheel) | 73 | Unicode-3.0 (ICU licence) | shared libraries | `licenses/icu-LICENSE` |
| Third-party code statically inside Qt Core | PCRE2 (identified), BLAKE2, SHA-3 Keccak, easing equations, Unicode data; others listed in `qtbase/src/corelib/**/qt_attribution.json` | BSD-3-Clause, CC0-1.0/Apache-2.0, public domain, BSD-3-Clause, Unicode-3.0 | compiled into libQt6Core | **missing**, see O2 |
| Third-party code statically inside Qt Gui | HarfBuzz 14.6.0 (identified), libpng 1.6.59 (identified), md4c (identified); others listed in `qtbase/src/gui/**/qt_attribution.json` | MIT-style, libpng-2.0, MIT | compiled into libQt6Gui | **missing**, see O2 |
| AppImage type2-runtime | commit `fedfad51acc2860b2916a1eef32ba4a500ff31ef` | MIT | ELF prepended to the image, static-pie | `licenses/LICENSE` (the runtime's MIT licence, which names its components) |
| libfuse (static in the runtime) | 3.15.0 (identified) | **LGPL-2.1-or-later** | statically linked | runtime licence names it; full text **missing**, see O1 |
| squashfuse (static in the runtime) | not printed | BSD-2-Clause | static | **missing**, see O1 |
| zstd (static in the runtime) | 1.5.6 (identified) | BSD-3-Clause (or GPL-2.0) | static | **missing**, see O1 |
| zlib (static in the runtime) | 1.3.2 (identified) | Zlib | static | **missing**, see O1 |
| musl libc (static in the runtime, Alpine clang 19.1.4 build) | not printed | MIT | static | **missing**, see O1 |

Not bundled: the host provides glibc, libstdc++, libgcc, GL/EGL, fontconfig,
FreeType, GLib, D-Bus, xkbcommon, Wayland, X11/XCB, zstd and zlib for Qt
(all dynamically linked from the system, see `README.md`). The image
contains no pip, no Lepton Runtime, no QML, no WebEngine.

## Corresponding source

Exact sources to offer with each published image. None are fetched or mirrored yet.

| Component | Source |
|---|---|
| Leptron and Leptron Launcher | this repository at the release tag |
| CPython 3.13.18 and its static libraries | `https://github.com/astral-sh/python-build-standalone/releases/tag/20261215` (build scripts and pinned dependency sources, including bzip2, xz and zlib), `https://www.python.org/ftp/python/3.13.18/` |
| Qt 6.11.3 (qtbase, qtsvg, qtwayland, plus the qttools and qtdeclarative parts the wheel was built with) | `https://download.qt.io/archive/qt/6.11/6.11.3/submodules/` (`*-everywhere-src-6.11.3.tar.xz`) |
| PySide6 and Shiboken6 6.11.3 | `https://download.qt.io/official_releases/QtForPython/pyside6/` (`pyside-setup-everywhere-src-6.11.3.tar.xz`) |
| ICU 73 | `https://github.com/unicode-org/icu/releases/tag/release-73-2` |
| AppImage type2-runtime | `https://github.com/AppImage/type2-runtime/tree/fedfad51acc2860b2916a1eef32ba4a500ff31ef`, with its Alpine build scripts |
| libfuse, squashfuse, zstd, zlib, musl | the exact source archives used by that runtime build (the runtime repository's build scripts and the Alpine release they ran on) |

The LGPL components must stay replaceable. Qt, PySide6, Shiboken6 and ICU
are separate shared libraries: extract with `--appimage-extract`, replace
them in `squashfs-root/bindings` and run `squashfs-root/AppRun` (documented
in `NOTICES.md`). libfuse is statically linked into the MIT-licensed
runtime. Its relinking requirement is met by offering the complete runtime
source and build scripts with the libfuse source, so anyone can rebuild the
runtime with a modified libfuse and prepend it to the same SquashFS image.

## Outstanding before publication

- **O1 · Runtime notices and sources.** Add the full licence texts of
  libfuse (LGPL-2.1), squashfuse, zstd, zlib and musl to `licenses/`, pinned
  in `inputs.sha256` like the existing notices. First confirm the exact
  versions from the type2-runtime build at `fedfad5`. Offer the matching
  source archives and runtime build scripts.
- **O2 · Qt third-party notices.** Collect the notices for the statically
  compiled third-party code in the shipped Qt libraries from the 6.11.3
  `qt_attribution.json` files of qtbase, qtsvg and qtwayland (Qt's
  `licenses-used-in-qt` page lists them). Ship them in `licenses/`.
- **O3 · Python static libraries.** The stripped install_only archive omits
  python-build-standalone's per-library licences. Add the bzip2, xz/liblzma
  and zlib notices (from the full python-build-standalone distribution or
  upstream), pinned.
- **O4 · Where sources are offered.** Choose how to provide corresponding
  source: host the archives, or give a written offer valid for three years.
  **Do not create extra releases in `pjohno/leptron` for sources.** Leptron's
  self-update rejects unexpected release assets and treats any release whose
  tag is not `vX.Y.Z[-pre]` as malformed, which stops `leptron self check` for
  everyone. Use a separate repository or host, linked from `NOTICES.md` and
  the release notes.
- **O5 · Final review.** A maintainer or legal review of the LGPL-3.0
  conditions (notice, licence text, source, replaceability; LGPL-3.0 §4e
  Installation Information does not apply to a software download that is not
  part of a User Product) and of the GPL alternative not being relied on.

Items O1–O3 add files to the image and change its checksum. They need no
code change: add the pinned URLs to `inputs.sha256` (non-binary inputs are
copied to `licenses/` automatically) and rebuild.
