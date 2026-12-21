# Leptron Launcher AppImage (x86_64)

Leptron Launcher is the desktop interface, published as
`Leptron-Launcher-VERSION-x86_64.AppImage` beside the CLI. A release image
built by `scripts/build-dist.py --launcher` carries that release's exact CLI
archive and installer in `cli/`, with the CLI's own two-line checksum file and,
when signed, a signature over exactly those two lines. On first run, when no
CLI answers, the Launcher offers **Install Leptron** and runs that installer on
that archive. See [INSTALL.md](../../INSTALL.md#leptron-launcher) for users.
The image never carries a Lepton Runtime. The existing
[source and private venv workflow](../README.md) remains available.

The image contains `leptron-launcher.desktop` (Name, Icon, `X-AppImage-Version`),
the matching icon and `.DirIcon`, and AppStream metadata in
`usr/share/metainfo/leptron-launcher.appdata.xml`, so AppImage managers such as
Gear Lever can integrate it. Nothing depends on the image's file name or folder,
and Leptron never writes a desktop entry for it.

## Build from the standalone repository root

Use Python 3.11+ with HTTPS trust roots, tar/gzip and ZIP support, and
mksquashfs with Zstandard. The reference build used Fedora 44 x86_64,
Python 3.14.11, squashfs-tools 4.6.1 and libzstd 1.6.0. Use these versions
for byte comparisons. No pip install, compiler, Qt SDK, root or FUSE needed.

For a release, build through `sh scripts/build-dist.sh --launcher
--appimage-cache DIR --sources SOURCES` (see INSTALL.md, "Preparing a
release"), which also writes the release's corresponding-source archive
`leptron-VERSION-sources.tar.xz`. Building the image alone, as below, gives an
internal development image without an embedded CLI or version; it must not be
redistributed.

```sh
mkdir -p dist
cache=$(mktemp -d)
python3 gui/appimage/build.py --cache "$cache" dist/Leptron.AppImage
python3 gui/appimage/build.py --offline --cache "$cache" "$cache/repeat"
cmp dist/Leptron.AppImage "$cache/repeat"
sha256sum dist/Leptron.AppImage
```

Use new output names. Retain the verified cache alongside the source revision.
Each entry in inputs.sha256 pins a binary input's URL and digest. The
licence texts shipped in the image's `licenses/` are the committed files in
`notices/`, generated from the pinned sources in `sources.json`:

```sh
python3 gui/appimage/sources.py fetch --cache SOURCES      # about 220 MB, verified
python3 gui/appimage/sources.py notices --cache SOURCES --check
```

When an input changes, update `sources.json` to the matching upstream
sources (and its `modifications` entry if a patch to LGPL code changes),
regenerate with `sources.py notices` and update `NOTICES.md` and
`LICENSING.md` in the same change.
The upstream continuous runtime URL can change. A mismatch stops the build.
Recover the matching cached file or review and requalify a new pin. Never
substitute the latest checksum automatically.

The builder copies an allowlist from stripped standalone CPython, Essentials
and Shiboken archives. This keeps Python imports, Qt plugins and linked
libraries explicit and avoids a freezer hook or second unpacking stage.
Only Core, Gui and Widgets have Python bindings. Qt DBus, WaylandClient,
XcbQpa, Svg, ICU and selected platform, portal, decoration, EGL and SVG
plugins support those bindings. No pip, Qt Designer, QML or WebEngine.
Recheck imports, plugin loading and licences on every dependency change.
SquashFS uses fixed timestamps, ownership, modes and compression parameters.
The Type 2 runtime executes AppRun directly. The embedded desktop file is
metadata for AppImage managers. Leptron installs no menu entry for the image.

## Run

On a glibc 2.34+ x86_64 desktop, use an executable filesystem. The host
supplies /bin/sh, fonts, D-Bus, desktop portal for colour preferences,
GPU drivers, GL/EGL, libstdc++, glib, fontconfig, FreeType, xkbcommon,
Wayland client/cursor or X11/XCB libraries including xcb-cursor. These
are system dependencies. Check extracted platform plugins with ldd if
startup fails. XCB is a fallback and requires separate desktop validation.
The GUI needs no system Python or Qt. The independently installed CLI
still needs its usual host Python and tools.

```sh
chmod +x ./Leptron.AppImage
./Leptron.AppImage
```

Without --cli the Launcher uses the managed installation
(`~/.local/share/leptron/current/bin/leptron`) when present, otherwise
`~/.local/bin/leptron`, and offers its carried CLI only in that case. An
explicit --cli path is supported for development and disables the offers.
The first-run installer runs as `/bin/sh` with only HOME, the XDG data, state
and config paths, the locale and the default PATH, like self-update's handoff. The private interpreter starts with -I -S -B.
qt.conf and relative library paths locate bundled plugins and libraries.
The GUI reads the portal palette through a Qt argument. It never prepends
the mount to PATH or LD_LIBRARY_PATH. Boot removes AppImage variables
and inherited Python and Qt plugin overrides. The existing QProcess adapter
retains the desktop session and XDG paths except for its temporary discovery
cache. Restart execs the same interpreter with its original invocation,
including boot.py, flags and GUI arguments. The mount lasts across exec.

Normal launch needs access to /dev/fuse and a working mount helper.
On a machine where mounting is disabled, use a new private executable
directory and the [AppImage extraction fallback](https://docs.appimage.org/user-guide/troubleshooting/fuse.html).

```sh
image=$PWD/Leptron.AppImage
work=$(mktemp -d "$HOME/leptron-test.XXXXXXXX")
(cd "$work" && "$image" --appimage-extract)
"$work/squashfs-root/AppRun"
```

Allow about 114 MB for extracted files plus filesystem overhead. Keep the
tree until the GUI closes. No SteamOS package or permission changes needed.

## Qualification

Copy one verified image to each host and compare SHA-256. Use a trusted
[portable signed fixture](../../docs/cli.md) prepared on a build host.
Never run fixture installers against a real home. From the repository root
in the graphical session, with bundle and image set to absolute paths, run

```sh
python3 -I tests/gui/qualify.py --manual-image "$bundle" "$image"
```

This creates a disposable CLI installation and loopback release service.
Check that Applications opens first. Open Leptron after each restart.
Check 1.0.0, an empty Runtime inventory, working Refresh, palette, icon, text and
fit. Check for updates, cancel a preview, then confirm a fresh 1.1.0 plan.
Try closing during execution and switch tabs. Check that installation
continues and management stays locked. Restart, check 1.1.0, preview and
confirm rollback, restart and verify 1.0.0. Close normally. Repeat with
the extracted AppRun. Separately open the image without a fixture for a
read-only inventory check. Avoid management actions on live installations.

Leptron Launcher's first run, take-over consent, declined take-over, the
extracted AppRun and the matching-CLI offer are qualified with disposable homes
and two complete releases (all four payloads, source archives included)
signed by a temporary key, built from a private committed copy of the checkout
(needs the Rust/musl environment, the input cache and the source cache):

```sh
python3 -I tests/gui/launcher_qa.py --cache "$cache" --sources-cache SOURCES
```

Automated qualification uses host Python, PyGObject, AT-SPI 2, a working
accessibility bus and readable same-user /proc. These are test tools.
Use an active Wayland session or a dedicated headless Weston socket.
The driver checks GUI accessibility, mapped libraries, native CLI environment,
confirmation, blocked closure and both exec transitions. Only run it with
trusted inputs. Leave Python assertions enabled.

```sh
python3 -I tests/gui/appimage.py "$bundle" "$image"
python3 -I tests/gui/appimage.py "$bundle" "$work/squashfs-root/AppRun"
python3 -I tests/gui/appimage.py --measure --source "$bundle" /usr/bin/python3 gui/leptron-gui
python3 -I tests/gui/appimage.py --measure "$bundle" "$image"
python3 -I tests/gui/test_frontend.py
python3 tests/run-tests.py
```

For the source comparison and Qt tests use the source environment's
interpreter where needed. On Deck keep it separate from every image run.
Repeat the paired measurements three times. Times start before process
creation and end at accessibility registration and managed status with
Refresh available. RSS and PSS come from the GUI's smaps_rollup one second
later. Excludes helper processes and kernel cache. Run the standalone suite
on a build machine with the documented musl toolchain.

## Redistribution review

See [LICENSING.md](LICENSING.md) for the inventory of the image, how each
input was traced to its upstream build, the obligations, the replacement and
relinking checks and the decisions still open before publication;
[NOTICES.md](NOTICES.md) for the notice shipped in the image; and
[SOURCES.md](SOURCES.md), the README of the release's source archive
`leptron-VERSION-sources.tar.xz` that `build-dist.py --sources` (through
`sources.py bundle`) builds, with [relink/](relink/) for the AppImage runtime
and the tested Qt build environment.
Recheck all of them whenever an input in `inputs.sha256` changes.
