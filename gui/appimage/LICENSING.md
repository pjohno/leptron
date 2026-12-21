# Leptron Launcher AppImage · licence inventory and redistribution obligations

Status on 21 December 2026: **the technical licensing work (O1–O5) is done;
publication still needs the maintainer's decisions in "For maintainer
review" at the end.** Nothing has been published. This file is for the
maintainer and is not shipped. It is an engineering inventory, not legal
advice or a legal certification.

`NOTICES.md` is the notice shipped in the image; `notices/` holds the licence
texts it refers to (copied to the image's `licenses/`); `sources.json` pins
the corresponding sources; `SOURCES.md` is the README of the source bundle;
`sources.py` fetches and verifies the sources, regenerates and checks the
notices, and builds the bundle; `relink/` rebuilds and swaps the runtime.

## How each component was verified

Nothing below relies on version strings alone. Each binary input is tied to
its upstream build, and each source archive to an independent upstream
checksum (recorded per entry in `sources.json`).

| Binary input (`inputs.sha256`) | Provenance established by |
|---|---|
| `runtime-x86_64` (AppImage type2-runtime) | The `continuous` release asset has exactly our SHA-256 (GitHub asset digest) and the release targets commit `fedfad51acc2860b2916a1eef32ba4a500ff31ef`, built by CI run 39320578745 (push to main, success, 19 October 2026). The binary embeds that commit. Its build recipe at that commit pins libfuse 3.15.0 and squashfuse 0.5.2 by SHA-256 and builds in `alpine:3.21`. The Alpine packages linked were read from aports `3.21-stable` as of the build date: zlib 1.3.2-r1 (`c973d294`), zstd 1.5.6-r2 (`5c2ddf18`), musl 1.2.5-r11 (`8999cf56`), mimalloc2 2.1.7-r0 (`5a1a5dc3`), clang 19.1.4. These agree with the binary's own version constants (`inflate 1.3.2`, `1.5.6`, `Alpine clang version 19.1.4`). The CI job log (job 118293253809) would list the installed packages exactly, but it needs a GitHub login and expires around 17 January 2027 (see M7). |
| `cpython-3.13.18+20261215-…-install_only_stripped.tar.gz` | The python-build-standalone release 20261215 asset has our SHA-256 and the release targets commit `e71e6429170678ded6b7c5033cb9a71254df6260`. Its `downloads.json` pins CPython 3.13.18, OpenSSL 3.5.10, bzip2 1.0.8, xz 5.8.5 and zlib 1.4 by SHA-256, matching the shipped binaries' version strings. Its full distribution's `PYTHON.json` lists the licences per extension. `_ssl` and `_hashlib` are built into the interpreter, so OpenSSL is statically linked. |
| PySide6 Essentials and Shiboken6 6.11.3 wheels | Pinned on PyPI. Every Qt library and plugin in the wheel is **byte-identical** to The Qt Company's official Qt 6.11.3 RHEL 9.6 packages (`qt.qt6.6113.linux_gcc_64`, SHA-1s published beside them). Those packages name qt5.git commit `3bc7aa8942d31739ac6ef48c460ad9d4f66153ec` (tag v6.11.3) and carry their configure options and SBOMs. The ICU 73.2 libraries match the Qt ICU package except for 9 bytes (RPATH changed to RUNPATH by the wheel). The Qt source archives match download.qt.io's `md5sums.txt`, and the PySide source matches its published `.sha256`. |

## What the image contains

| Component | Version | Licence used | How included | Notice in the image |
|---|---|---|---|---|
| Leptron Launcher (gui/, AppRun, boot.py, icons, metadata) | release | MIT | source files | `LICENSE` |
| Leptron CLI distribution (`cli/`) | same | MIT plus its own notices | unmodified release files | inside the archive |
| CPython (python-build-standalone 20261215) | 3.13.18 | PSF-2.0 | interpreter and a reduced standard library (allowlist in `build.py`) | `python/lib/python3.13/LICENSE.txt`, `licenses/cpython-3.13.18-incorporated-software.txt` |
| OpenSSL (static in the interpreter) | 3.5.10 | Apache-2.0 | static | `licenses/openssl-3.5.10-LICENSE.txt` (no NOTICE file upstream) |
| bzip2 (static in `_bz2`) | 1.0.8 | bzip2-1.0.6 | static | `licenses/bzip2-1.0.8-LICENSE.txt` |
| liblzma from XZ Utils (static in `_lzma`) | 5.8.5 | 0BSD | static | `licenses/xz-5.8.5-liblzma-COPYING.0BSD.txt` |
| zlib (static in `zlib`, `binascii`) | 1.4 | Zlib | static | `licenses/zlib-1.4-LICENSE.txt` |
| Qt Core, Gui, Widgets, DBus, Svg, WaylandClient, XcbQpa and plugins (platforms, xdgdesktopportal, Wayland shell/decoration/EGL, SVG) | 6.11.3 | LGPL-3.0-only (offered with GPL-2.0, GPL-3.0, commercial) | unmodified official shared libraries | `licenses/LGPL-3.0-only.txt`, `licenses/GPL-3.0-only.txt` |
| Third-party code inside those Qt libraries (54 attributions, from the official SBOMs) | see the file | BSD, MIT, CC0, Apache-2.0, Unicode-3.0, FTL, AFL-2.1, HPND, X11, ICC, libpng, PCRE2 exception, … | compiled in | `licenses/qt-6.11.3-third-party.txt`, `licenses/apache-tika-NOTICE.txt`, FreeType credit line in `NOTICES.md` |
| PySide6 Essentials, Shiboken6 | 6.11.3 | LGPL-3.0-only; PSF for code taken from Python | unmodified shared libraries and Python files | as Qt, plus `licenses/pyside6-shiboken6-PSF-3.7.0.txt`, wheel `METADATA` |
| ICU (from the Qt wheel) | 73.2 | Unicode-3.0 (ICU) | shared libraries, RUNPATH entry changed by the wheel | `licenses/icu-73.2-LICENSE.txt` |
| AppImage type2-runtime | `fedfad5` | MIT | ELF in front of the image, static-pie | `licenses/type2-runtime-LICENSE.txt` |
| libfuse (static in the runtime) | 3.15.0, **modified** by `patches/libfuse/mount.c.diff` | LGPL-2.1 (lib/ and include/) | static | `licenses/libfuse-3.15.0-LGPL2.txt`, `-LICENSE.txt`, `-AUTHORS.txt`, `type2-runtime-libfuse-mount.c.diff` |
| squashfuse | 0.5.2 | BSD-2-Clause | static | `licenses/squashfuse-0.5.2-LICENSE.txt` |
| Zstandard (Alpine zstd-static 1.5.6-r2) | 1.5.6 | BSD-3-Clause (GPL-2.0 alternative not used) | static | `licenses/zstd-1.5.6-LICENSE.txt` |
| zlib (Alpine zlib-static 1.3.2-r1) | 1.3.2 | Zlib | static | `licenses/zlib-1.3.2-LICENSE.txt` |
| musl libc (Alpine 1.2.5-r11) | 1.2.5 | MIT | static | `licenses/musl-1.2.5-COPYRIGHT.txt` |
| mimalloc (Alpine mimalloc2 2.1.7-r0, secure variant) | 2.1.7 | MIT | static | `licenses/mimalloc-2.1.7-LICENSE.txt` |

Corrections against the 3f.4 inventory: mimalloc was missing from the
runtime, and OpenSSL from the interpreter. The Wayland client and its
plugins come from qtbase in 6.11; only the Adwaita decoration comes from
qtwayland. zlib in python-build-standalone is 1.4, not zlib-ng.

Not bundled: the host provides glibc, libstdc++, libgcc, GL/EGL, fontconfig,
FreeType, GLib, D-Bus, xkbcommon, Wayland, X11/XCB, zstd and zlib for Qt
(dynamically linked, see `README.md`). No pip, Lepton Runtime, QML or WebEngine.

## Obligations and how they are met

| Obligation | Applies to | How it is met |
|---|---|---|
| Licence texts and copyright notices with the binaries | all | `licenses/` (generated from the pinned sources; `sources.py notices --check` proves they are unchanged) and `NOTICES.md` |
| Prominent notice that the library is used and is under the LGPL (LGPL-3 §4a/b, LGPL-2.1 §6) | Qt, PySide6, Shiboken6, libfuse | `NOTICES.md` |
| Copy of the GPL and LGPL (LGPL-3 §4b, LGPL-2.1 §6) | as above | `LGPL-3.0-only.txt`, `GPL-3.0-only.txt`, `libfuse-3.15.0-LGPL2.txt` |
| Copyright notice among the notices shown at runtime (LGPL-3 §4c, LGPL-2.1 §6) | as above | not triggered: the Launcher displays no copyright notices |
| Replaceable dynamically linked library (LGPL-3 §4d1) | Qt, PySide6, Shiboken6 | shared libraries with `$ORIGIN` search paths; replacement **tested** (below) |
| Relinkable static library (LGPL-2.1 §6a) | libfuse in the runtime | complete runtime source and build scripts in the bundle, `relink/` scripts; relinking **tested** |
| Corresponding source of the library, including modifications and build scripts (LGPL-3 §4d0/§6 via GPL-3 §6, LGPL-2.1 §6) | as above | the per-version source bundle (below) |
| Mark modified files (LGPL-2.1 §2b) | libfuse `mount.c` (modified by AppImage, not by us) | patch shipped and described in `NOTICES.md` and the bundle; see M2 |
| No restriction on reverse engineering for debugging (LGPL-3 §4, LGPL-2.1 §6) | all | stated in `NOTICES.md`; Leptron's terms (MIT) impose none |
| Installation Information (LGPL-3 via GPL-3 §6) | none | only for User Products; Leptron distributes software, not devices (see M5) |
| Apache-2.0 §4d NOTICE | Apache Tika data in Qt Core; OpenSSL | Tika's NOTICE at Qt's pinned commit is shipped; OpenSSL 3.5.10 has no NOTICE |
| FTL credit in documentation | FreeType rasterizer code in Qt Gui | credit line in `NOTICES.md` (see M6) |
| PSF-2.0 §3 summary of changes | CPython | `NOTICES.md` says the interpreter is unchanged and the standard library reduced |

Source archives are not the same as build scripts and notices: the bundle
holds (1) the exact upstream source archives, (2) build materials (the
configure options, SBOMs and SDK files of the official Qt build, Qt's CI
configuration, the runtime and python-build-standalone build scripts, the
Alpine recipes), (3) the notices, and (4) the Leptron source. Only Qt,
PySide6/Shiboken6 and libfuse create a **source obligation**; the
permissive components are included for completeness.

## Corresponding source bundle (O4)

`sources.py bundle --cache DIR --version V --out FILE` writes
`Leptron-Launcher-V-sources.tar`, a deterministic uncompressed tar (fixed
order, times, owners and modes), after checking every pinned archive and the
notices. It contains `README.md` (`SOURCES.md`), `sources.json`,
`SHA256SUMS`, the Leptron source as `git archive` of the release commit,
`notices/`, `relink/` and `upstream/` (24 archives and 21 Alpine recipe
files, about 225 MB). `notices_text()` in `build.py` writes the location
into the image's `NOTICES.md`:

- repository `pjohno/leptron-sources` (proposed; one constant in `build.py`)
- release tag `vVERSION`, asset `Leptron-Launcher-VERSION-sources.tar`

**Do not attach sources to `pjohno/leptron` releases.** Self-update treats any
unexpected asset, or any release whose tag is not `vX.Y.Z[-pre]`, as
malformed, which would stop `leptron self check` for everyone. The release
contract is unchanged.

Publishing order for each version: publish the source bundle first, check its
download and `sha256sum -c SHA256SUMS`, then publish the Launcher. Keep each
bundle available for at least as long as that Launcher version is offered
(GPL-3 §6d, which LGPL-3 incorporates), and in practice for three years.

## Replacement and relinking verification (O5)

Done on AMD (Fedora 44) on 21 December 2026 with the dev.24 image built
from `d8cab25`. The harness is kept privately with the Phase 3 documents
(`phase3f/licensing-o5/`).

1. **libfuse relink.** A one-hunk libfuse patch was built with
   `relink/rebuild-runtime.sh` (podman, `alpine:3.21`), and the original
   AppImage patch still applied. The patch makes `mount.c` write a marker
   file. `relink/replace-runtime.sh` put the runtime in front of the
   unchanged SquashFS.
   - The relinked image mounted through FUSE and wrote the marker.
   - Leptron Launcher started from it and its Install Leptron page became
     accessible.
   - `replace-runtime.sh` with the original runtime reproduced the original
     image byte for byte.
   - Today's Alpine 3.21 has zlib 1.4, zstd 1.6.0 and musl 1.2.5-r12, so
     the rebuilt runtime is newer than, not identical to, the published one
     (as documented in `SOURCES.md`).
2. **Qt.** In an AlmaLinux 9 container with GCC 11.5.0 (the compiler of the
   official RHEL 9.6 build), each library was rebuilt with a load-time
   marker:
   - **QtCore**, from qtbase with the official configure options. Its
     public and private feature headers are identical to the official
     build's. All 7,498 exported symbols, with their versions, are
     identical. Its dependencies and `$ORIGIN` RUNPATH match.
   - **QtSvg**, against the official build. All 1,002 exported symbols are
     identical.
3. **PySide6 and Shiboken6.** Built from pyside-setup with the limited API
   against the official build:
   - `libshiboken6` (475 symbols) and `libpyside6` (269) export exactly
     the wheel's symbols.
   - The binding modules needed the wheel's RPATH. `SOURCES.md` documents
     the `patchelf` step, because a standalone build also wants Qt tools
     that are not used here.
4. **Together.** All of these replaced the originals in an extracted image:
   modified QtCore, QtSvg, libshiboken6 and libpyside6, the rebuilt
   `Shiboken`, `QtCore`, `QtGui` and `QtWidgets` modules.
   - Run via AppRun, all four markers appeared and the GUI reached its
     first page.
   - Repacked with mksquashfs behind the relinked runtime, the same
     happened from the mounted image, with the libfuse marker too.
   - The only warnings were the same desktop-portal messages the unmodified
     image prints in that session.

Not exercised: rebuilding Qt Gui, Widgets or the plugins, and ICU. They
follow the same mechanism. The configure summary comparison in `SOURCES.md`
flags the extra development headers Qt Gui needs (Vulkan).

## For maintainer review (decisions and legal judgement)

These need a human decision before publication. None blocks the independent
builds or tests.

- **M1 · "Same place" for libfuse sources.** LGPL-2.1 §6(d) speaks of
  offering the source "from the same place" as the object code. The
  Launcher would be on `pjohno/leptron` releases and the sources on
  `pjohno/leptron-sources` (same host, different repository). GPL-3 §6(d),
  which governs the Qt LGPL-3 libraries, explicitly allows a different
  server with clear directions; LGPL-2.1 does not say so. Options:
  - (a) accept the separate repository with the directions in `NOTICES.md`;
  - (b) also carry the small libfuse and runtime sources (about 5 MB)
    inside the image, so they accompany it (§6(a)); this needs no contract
    change;
  - (c) get a legal opinion.
- **M2 · Upstream modification notice.** AppImage's `mount.c.diff` adds no
  dated change notice to `mount.c` (LGPL-2.1 §2(b)). Leptron ships the patch
  and describes the change, but does not alter upstream files. Decide
  whether that is enough, or whether to report it upstream.
- **M3 · Hosting.** Confirm the repository name (`pjohno/leptron-sources`,
  constant `SOURCES_URL` in `build.py`), its tag scheme (`vVERSION`) and
  its retention (at least as long as each Launcher version is offered;
  three years recommended).
- **M4 · Build scripts of the official Qt binaries.** The bundle has Qt's
  configure options, SBOMs and its CI configuration (qt5 `coin/` at the
  commit the packages name), but not The Qt Company's internal provisioning
  of the RHEL 9.6 build machines. Confirm that this, with the documented and
  tested rebuild procedure, is adequate.
- **M5 · No User Product.** The Installation Information requirement
  (LGPL-3 via GPL-3 §6) is treated as not applicable, because Leptron
  distributes software only, even for Steam Deck users. Confirm.
- **M6 · Attribution wording.** Choices that need confirming:
  - the FTL credit line ("© 2016", the date of Qt's copy of the FreeType
    rasterizer);
  - electing AFL-2.1 for the D-Bus headers, BSD-3-Clause for zstd and FTL
    for the rasterizer;
  - the PSF "summary of changes" wording.
- **M7 · CI log.** The runtime's Alpine package revisions are inferred from
  aports history at the build date (strong, consistent evidence, not the
  log). To confirm them, download the log of CI job 118293253809 with a
  GitHub login before about 17 January 2027 and compare its `apk add`
  output.
- **M8 · Development images.** Unversioned images say no source bundle is
  published for them. Development builds remain not for redistribution.

## Maintaining this

On any change to `inputs.sha256`, re-establish the provenance above. Update
`sources.json` (each entry with an independent upstream check) and the
`COPIES` and `QT_ATTRIBUTIONS` lists in `sources.py` (from the new Qt
SBOMs). Run `sources.py notices` and `sources.py notices --check`, rebuild,
and repeat the O5 checks for the changed component.
