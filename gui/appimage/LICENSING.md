# Leptron Launcher AppImage · licence inventory and redistribution obligations

Status on 21 December 2026: **the technical licensing work (O1–O5) is done
and the maintainer has decided M1–M8 (see "Maintainer decisions").** The
corresponding source is the fourth payload of every published release.
Nothing has been published. One provenance item stays open until the CI log
arrives (M7), and the interpretations recorded under "Remaining legal
uncertainty" are not legal advice. This file is for the maintainer and is not
shipped. It is an engineering inventory, not a legal certification.

`NOTICES.md` is the notice shipped in the image; `notices/` holds the licence
texts it refers to (copied to the image's `licenses/`); `sources.json` pins
the corresponding sources and records the upstream libfuse change and the
runtime's build packages; `SOURCES.md` is the README of the source archive;
`sources.py` fetches and verifies the sources, regenerates and checks the
notices, builds the source archive and checks the runtime's CI log;
`relink/` rebuilds and swaps the runtime and holds the tested Qt build
environment.

## How each component was verified

Nothing below relies on version strings alone. Each binary input is tied to
its upstream build, and each source archive to an independent upstream
checksum (recorded per entry in `sources.json`).

| Binary input (`inputs.sha256`) | Provenance established by |
|---|---|
| `runtime-x86_64` (AppImage type2-runtime) | The `continuous` release asset has exactly our SHA-256 (GitHub asset digest) and the release targets commit `fedfad51acc2860b2916a1eef32ba4a500ff31ef`, built by CI run 39320578745 (push to main, success, 19 October 2026). The binary embeds that commit. Its build recipe at that commit pins libfuse 3.15.0 and squashfuse 0.5.2 by SHA-256 and builds in `alpine:3.21`. The Alpine packages linked were read from aports `3.21-stable` as of the build date: zlib 1.3.2-r1 (`c973d294`), zstd 1.5.6-r2 (`5c2ddf18`), musl 1.2.5-r11 (`8999cf56`), mimalloc2 2.1.7-r0 (`5a1a5dc3`), clang 19.1.4. These agree with the binary's own version constants (`inflate 1.3.2`, `1.5.6`, `Alpine clang version 19.1.4`). These Alpine revisions are **inferred, not yet confirmed**: the CI job log (job 118293253809) lists the installed packages exactly, but it needs a GitHub login and expires around 17 January 2027 (see M7). |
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
| libfuse (static in the runtime) | 3.15.0, **modified** by `patches/libfuse/mount.c.diff` (AppImage, not Leptron) | LGPL-2.1 (lib/ and include/) | static | `licenses/libfuse-3.15.0-LGPL2.txt`, `-LICENSE.txt`, `-AUTHORS.txt`, `-CHANGES.txt`, `type2-runtime-libfuse-mount.c.diff` |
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
| Relinkable static library (LGPL-2.1 §6a) | libfuse in the runtime | complete runtime source and build scripts in the source archive, `relink/` scripts; relinking **tested** |
| Corresponding source of the library, including modifications and build scripts (LGPL-3 §4d0/§6 via GPL-3 §6, LGPL-2.1 §6) | as above | `leptron-VERSION-sources.tar.xz` in the same release (below), listed in the signed checksum file |
| Mark modified files (LGPL-2.1 §2b) | libfuse `mount.c` (modified by AppImage, not by us) | the unchanged upstream patch plus `libfuse-3.15.0-CHANGES.txt` (what changed, by whom, dates from upstream git history), in the image and the source archive; see M2 |
| No restriction on reverse engineering for debugging (LGPL-3 §4, LGPL-2.1 §6) | all | stated in `NOTICES.md`; Leptron's terms (MIT) impose none |
| Installation Information (LGPL-3 via GPL-3 §6) | none | only for User Products; Leptron distributes downloadable software, not devices (M5) |
| Apache-2.0 §4d NOTICE | Apache Tika data in Qt Core; OpenSSL | Tika's NOTICE at Qt's pinned commit is shipped; OpenSSL 3.5.10 has no NOTICE |
| FTL credit in documentation | FreeType rasterizer code in Qt Gui | credit line in `NOTICES.md`: "© 2016", the latest year of Qt's copy (`qgrayraster.c`, "Copyright 2000-2016"), as FTL asks for the year of the version used |
| PSF-2.0 §3 summary of changes | CPython | `NOTICES.md`: python-build-standalone's patches (named by file in its source) and stripped symbols; Leptron's own change is only the reduced standard library |
| Choice of licence for dual-licensed parts | FreeType rasterizer, D-Bus headers, BLAKE2, Vulkan registry, Zstandard | permissive alternative elected and stated in `NOTICES.md` ("Licence choices"): FTL, AFL-2.1, CC0-1.0, MIT, BSD-3-Clause; each text is in the shipped notices |

Source archives are not the same as build scripts and notices: the source
archive holds (1) the exact upstream source archives, (2) build materials (the
configure options, SBOMs and SDK files of the official Qt build, Qt's CI
configuration, the runtime and python-build-standalone build scripts, the
Alpine recipes), (3) the notices, and (4) the Leptron source. Only Qt,
PySide6/Shiboken6 and libfuse create a **source obligation**; the
permissive components are included for completeness.

## Corresponding source in the release (O4, M1, M3)

Every published release of `pjohno/leptron` carries six assets: the CLI
archive and installer, the Launcher AppImage, `leptron-VERSION-sources.tar.xz`,
and the checksum file with its signature. The signed checksum file lists the
four payloads in that order. `leptron self update` requires all six and the
four lines, rejects anything missing or extra, records the Launcher's and the
source archive's checksums, and never downloads either of them.

`scripts/build-dist.py --launcher --sources CACHE` writes the source archive
during release preparation, from a clean git checkout only. It calls
`sources.py bundle`, which checks every pinned archive and the notices, then
writes a deterministic tar (fixed order, times, owners and modes) compressed
with xz (Python's `lzma`, preset 6). Top folder `leptron-VERSION-sources/`:
`README.md` (`SOURCES.md`), `sources.json`, `SHA256SUMS`, the Leptron source
as `git archive` of `HEAD` with its commit in `leptron-source.txt`, `notices/`,
`relink/` and `upstream/` (24 archives and 21 Alpine recipe files, about
225 MB; xz saves little because the archives are already compressed). The tar
is reproducible byte for byte; the xz layer also needs the same liblzma
version. The image's `NOTICES.md` names the file and its release
(`notices_text()` in `build.py`). Ordinary development builds skip all of
this (no `--sources`); they are internal only.

The archive stays attached to its release for as long as the release exists;
there is no separate expiry. Because it is in the same release as the
AppImage, the source is offered from the same place as the object code
(LGPL-2.1 §6(d), GPL-3 §6(d)).

**Contract change.** The previous contract allowed a release without the
Launcher. Nothing was ever published in `pjohno/leptron` (the public release
list was empty on 21 December 2026), so no published release, Gear Lever
user or installed CLI depends on the old format. Installed development
versions keep working: the installer accepts two-, three- and four-line
signed checksum files, records `sources_sha256` when present, and rollback
re-verifies each version's stored signature from its own record. A CLI from
before this change would reject the new releases (an unexpected asset), so
development installations must be updated by the installer, not by
`self update`.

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

**Bundle completeness (M4).** For each LGPL component, the source archive
contains the exact source and everything used to configure and build it:

| Component | Source | Configuration and build scripts | Relink or replace |
|---|---|---|---|
| Qt Core, Gui, Widgets, D-Bus, XcbQpa, WaylandClient, plugins | `qtbase-everywhere-src-6.11.3.tar.xz` | official `config_qtbase.opt` / `.summary`, SBOMs and CMake files (Qt 7z packages), qt5 `3bc7aa8` with `coin/`; tested environment `relink/qt-build-environment.Containerfile` | `README.md` steps; tested for Core |
| Qt SVG and its plugins | `qtsvg-…` | as above (qtsvg package) | tested |
| Adwaita decoration plugin | `qtwayland-…` | as above (qtwayland package) | same mechanism, not tested |
| ICU 73.2 | `icu4c-73_2-src.tgz` | ICU package built for Qt | ICU's own build, not tested |
| PySide6, Shiboken6 | `pyside-setup-everywhere-src-6.11.3.tar.xz` (with its `setup.py` and build scripts) | `README.md` command lines; wheel RPATHs | tested |
| libfuse 3.15.0 | `fuse-3.15.0.tar.xz` | type2-runtime `fedfad5` (`patches/libfuse/mount.c.diff`, build scripts), Alpine recipes | `relink/rebuild-runtime.sh`, `relink/replace-runtime.sh`; tested |

Material limits of the procedure are listed in `SOURCES.md` ("Limits of the
rebuild procedure"): compatible, not byte-identical, libraries; feature
differences that depend on the build machine's packages; build tools from
PyPI and the distribution; Alpine packages newer than those in the published
runtime. The Qt Company's build infrastructure is not reproduced, and the
maintainer has decided that this is not required.

## Maintainer decisions (21 December 2026)

- **M1, M3 · Source location.** The source archive is a normal asset of each
  release in `pjohno/leptron` (`leptron-VERSION-sources.tar.xz`), covered by
  the signed checksum file; no separate repository, nothing embedded in the
  image, kept as long as the release. Implemented as described above.
- **M2 · libfuse change notice.** The upstream patch is shipped unchanged.
  `notices/libfuse-3.15.0-CHANGES.txt`, generated from `sources.json`
  ("modifications"), says which file changed, how, and by whom, with the
  dates from AppImage/type2-runtime's git history: patch added in
  `c9553b05` (2023-08-22, git author "probonopd") and changed to its current
  content in `f5636118` (2024-11-24, git author "TheAssassin"). Those dates
  were read from the GitHub commits API for the patch path up to `fedfad5`,
  and the patch at `f5636118` is byte-identical to the shipped one. It also
  says Leptron made no change. No fork of the runtime.
- **M4 · Qt build environment.** The tested rebuild procedure is the basis;
  The Qt Company's infrastructure is not reproduced. Completeness and limits
  are recorded above and in `SOURCES.md`.
- **M5 · Installation Information.** Leptron distributes downloadable
  software independently of any hardware and supplies no Steam Deck or other
  User Product, so the installation-information provisions of GPL-3 §6
  (through LGPL-3 §4e) are treated as not applicable. In any case nothing
  stops a user from extracting, modifying and running the Launcher with
  replaced libraries: the image checks no signature of its own contents, and
  no Leptron key is needed (`NOTICES.md`, `SOURCES.md`). Release and
  self-update authentication are unchanged.
- **M6 · Attribution.** Finalised against the upstream texts: FTL credit
  with the year of Qt's copy (2016); permissive alternatives elected for the
  dual-licensed parts (FTL, AFL-2.1, CC0-1.0, MIT, BSD-3-Clause), with each
  elected text present in the shipped notices; the PSF summary of changes
  now names python-build-standalone's patches instead of calling the
  interpreter unchanged. No licensing conflict was found.
- **M7 · CI log.** Still open; see below.
- **M8 · Development builds.** Internal development builds need no published
  source. Every build intended for redistribution, including alpha, beta,
  prerelease and release-candidate builds, is built with `--sources` and
  published with all six assets (`INSTALL.md`, "Preparing a release"). An
  unversioned image's `NOTICES.md` says it is internal and not for
  redistribution.

## Open: M7 · runtime CI log

The Alpine package revisions in the runtime (zlib 1.3.2-r1, zstd 1.5.6-r2,
musl 1.2.5-r11, mimalloc2 2.1.7-r0, clang 19.1.4) remain **inferred** until
the log is checked. The log needs a GitHub login (any account) and expires
around **17 January 2027**.

- Job: https://github.com/AppImage/type2-runtime/actions/runs/39320578745/job/118293253809
- Download, with the GitHub CLI logged in:

  ```sh
  gh api repos/AppImage/type2-runtime/actions/jobs/118293253809/logs > type2-runtime-job-118293253809.log
  sha256sum type2-runtime-job-118293253809.log
  ```

  or in a browser: open the job page while logged in, then the gear menu,
  **View raw logs**, and save the page.
- Check it (prints the log's SHA-256; exit 1 on any mismatch):

  ```sh
  python3 gui/appimage/sources.py ci-log --log type2-runtime-job-118293253809.log
  ```

When it matches, keep the log with the private evidence, record its SHA-256
in `sources.json` (`runtime_build.log_sha256`) and change `status` there and
the wording above from "inferred" to "confirmed". If it does not match,
correct `sources.json` (and the Alpine recipe pins), regenerate the notices
and rebuild the source archive.

## Remaining legal uncertainty (for final review)

These are interpretations, not settled facts. They do not block the
technical work, and none of them is a legal certification.

- That releasing the source archive as an asset of the same GitHub release
  satisfies "from the same place" (LGPL-2.1 §6(d)). This is the conventional
  arrangement, but it has not been reviewed by a lawyer.
- That the upstream patch together with `libfuse-3.15.0-CHANGES.txt`
  satisfies LGPL-2.1 §2(b) for a modification made by AppImage, which itself
  adds no notice inside `mount.c`. Reporting this upstream is optional.
- That the installation-information provisions do not apply (M5).
- That PCRE2's binary-like-packages exception and the HPND, X11 and ICC terms
  are met by shipping their texts, as done for every attribution.

## Maintaining this


On any change to `inputs.sha256`, re-establish the provenance above. Update
`sources.json` (each entry with an independent upstream check) and the
`COPIES` and `QT_ATTRIBUTIONS` lists in `sources.py` (from the new Qt
SBOMs), and `modifications` when a patch to LGPL code changes. Run
`sources.py notices` and `sources.py notices --check`, rebuild with
`--sources`, and repeat the O5 checks for the changed component.
`tests/test_launcher_notices.py` checks that the notices, `sources.json` and
the release's asset names agree.
