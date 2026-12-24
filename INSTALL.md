# Installing Leptron

Leptron installs for one user, needs Python 3.9 or newer on x86_64 Linux, and
runs before any Lepton Runtime is installed. It installs no system packages and needs no
root access.

A published release has six files: the CLI's archive and installer, Leptron
Launcher's AppImage, the corresponding source of the Launcher's bundled
components, and one signed checksum file covering all four, with its
signature. Every published build, including alpha, beta and release-candidate
prereleases, has all six.

| File | Purpose |
|---|---|
| `leptron-VERSION.tar.gz` | The program |
| `leptron-VERSION.install.sh` | The installer. It knows the archive's checksum and refuses any other archive |
| `Leptron-Launcher-VERSION-x86_64.AppImage` | Leptron Launcher, the desktop interface, with this exact archive and installer inside |
| `leptron-VERSION-sources.tar.xz` | Corresponding source: the exact source of Qt, PySide6, Shiboken6, libfuse, the AppImage runtime, Python and the other components in the AppImage, their build scripts and configuration, relinking instructions, the licence notices and Leptron's own source |
| `leptron-VERSION.tar.gz.sha256` | SHA256 of the archive, installer, AppImage and source archive, in that order (`sha256sum -c` reads it) |
| `leptron-VERSION.tar.gz.sha256.sig` | Detached OpenSSH signature of that checksum file |

Internal development builds may omit the signature, the source archive, or
both the source archive and the AppImage; their checksum file then lists only
the files the build has, in the same order. They are for testing and must
not be redistributed. `leptron self update` accepts only complete releases.

Install either package. The CLI works on its own. Leptron Launcher offers to
install its matching CLI on first run, through this same installer: see
[Leptron Launcher](#leptron-launcher).

Only run a trusted installer. The embedded archive checksum cannot authenticate
the installer itself, so verify the signature and the checksums of the files you
use before installing for the first time. Leptron releases are signed with the
Lepton release key, in Leptron's own `leptron-release` namespace: a Lepton
Runtime signature never passes as a Leptron one, nor the reverse. Its public key
is also in Lepton's `compat_tool/release-keys/allowed_signers`. In the folder
holding the downloaded files:

```sh
printf 'leptron-release namespaces="leptron-release" ssh-ed25519 %s\n' \
    AAAAC3NzaC1lZDI1NTE5AAAAIF2amudmzGr0yA3WJkFeT3LLGwnl7lIK4+2h7vc0e9wA > leptron_allowed_signers
ssh-keygen -Y verify -f leptron_allowed_signers -I leptron-release -n leptron-release \
    -s leptron-VERSION.tar.gz.sha256.sig < leptron-VERSION.tar.gz.sha256
sha256sum --ignore-missing -c leptron-VERSION.tar.gz.sha256
```

## Install or upgrade

```
sh leptron-VERSION.install.sh
```

- The program goes to `~/.local/share/leptron/versions/VERSION/` and is
  read-only. `~/.local/share/leptron/current` points to the version in use.
- An upgrade installs the new version beside the old one, then switches
  `current` atomically. The installer checks the active CLI before committing.
  Use `--recover` after interruption or repeat the install to recover first.
- The command is `~/.local/bin/leptron`. If that file already exists and is
  not Leptron's, the installer leaves it as it is and tells you how to run
  Leptron instead:
  - If it is a Lepton Runtime's own `leptron` command, or a broken link,
    `--take-over-command` replaces it. The installer records the old link,
    and uninstalling Leptron puts it back.
  - Another program's `leptron` is never replaced.
- Installing a different build of a version that is already installed needs
  `--reinstall`.

If `~/.local/bin` is not on your `PATH`, log in again, or run
`~/.local/bin/leptron` by its full path.

## Recovery and transaction results

Keep a trusted copy of the standalone installer available. The following
commands also work with the retained `install.sh` in an intact version folder.
Recovery and rollback need no archive, working active CLI, network or runtime.

```sh
sh leptron-VERSION.install.sh --recover --json
sh leptron-VERSION.install.sh --rollback --json
```

Run recovery with the same HOME and XDG paths as the original operation.
The private `install-transaction.json` in Leptron's data folder records the
original links, target, staging directory, command plan and commit decision.
Before commit, recovery restores the original links and any replaced build.
After commit, recovery finishes trust enrolment, command integration and
completions. A changed command owner is preserved. Recovery refuses conflicting
records. Resolve an interruption before requesting another rollback, prune
or removal. A same-version replacement requires Linux directory exchange
support and does not provide a second rollback slot for that version.

`--json` emits one object with `status`, `operation` and `message`. Locked
operations report `active_version`, `previous_version` and `recovery_required`.
Activation includes a transaction ID and target version. Recovery reports
`idle`, `restored`, `completed` or `trust-completed` as its state. A failed probe
reports cancellation when restoration succeeds. Exit codes are 0 for success,
1 for error, 2 for usage, 3 for refusal and 4 for contention. If the process
was killed, check with `--recover` before retrying. In particular, repeating a
completed rollback would switch the versions again.

## Roll back

```
sh ~/.local/share/leptron/current/install.sh --rollback
```

This explicitly requests a local switch to the previous recorded build.
The installer checks that build and its manifest, then probes the active
CLI. Enrolled installations also require support for the current trust
format and a signature authorised by the current policy. A previous folder
can be present but ineligible, for example after its signing key was revoked.
Running it again goes forward again. `--prune` removes any version other
than the current and previous ones.

## Uninstall

```
sh ~/.local/share/leptron/current/install.sh --uninstall
```

This removes the program and Leptron's `leptron` command, and restores a
command the installer replaced. Leptron's settings, data, logs and cache are
kept.

```
sh ~/.local/share/leptron/current/install.sh --uninstall --purge
```

This also removes Leptron's own folders (`~/.config/leptron`,
`~/.local/share/leptron`, `~/.local/state/leptron`, `~/.cache/leptron`),
after you type `purge` (`--yes` skips the question). Before removing
anything, it checks every folder. It refuses, and removes nothing, if one of
them:
- holds an Android Library, a Lepton Runtime, an App Profile or a Steam
  compatibility tool;
- is, or is inside, Lepton's own folder `~/.local/share/lepton`;
- is a link;
- reaches into another filesystem.

Leptron's cache, including any Lepton Runtime bundles it downloaded, is
Leptron's own and is removed.

Neither form touches your Android Libraries, App Profiles, Lepton Runtimes,
Steam or any other file.

## Trying Leptron without touching your own setup

Set `HOME` (and unset the `XDG_*` variables) for the session. The installer
and Leptron then use only that folder:

```
env -u XDG_CONFIG_HOME -u XDG_DATA_HOME -u XDG_STATE_HOME -u XDG_CACHE_HOME \
    HOME="$PWD/leptron-test-home" sh leptron-VERSION.install.sh
```


## Build requirements

Building from the detached source tree requires Python 3.9 or newer, Cargo
and Rust 1.98 or newer, the Rust `x86_64-unknown-linux-musl` target, a host C
toolchain and a musl C compiler for the target. The build invokes Cargo with
the supplied lockfile. Cargo needs access to the dependencies on the first
build, or an already populated local registry cache for offline builds.

```sh
rustup target add x86_64-unknown-linux-musl
sh scripts/build-dist.sh
```

On Linux with a musl compiler installed as `musl-gcc`, it is selected for
the target C dependencies. To use a different compiler, set
`CC_x86_64_unknown_linux_musl`. Rust uses the host `cc` linker driver with
its self-contained musl target. `CARGO_TARGET_DIR` can put temporary build
outputs outside the source tree. Official Rust toolchain copyright notices
are included in the artifact along with the crate notices. The build
checks that the result has no ELF interpreter.

To build the complete release including Leptron Launcher, also give
`--launcher` and a folder for the hash-locked AppImage inputs. This needs
`mksquashfs` with Zstandard and, on the first run, network access to fetch
the inputs listed in `gui/appimage/inputs.sha256`. Keep that folder: the
upstream AppImage runtime URL moves, and `--offline` rebuilds from it.

```sh
sh scripts/build-dist.sh --launcher --appimage-cache ~/leptron-appimage-inputs
sha256sum -c dist/leptron-VERSION.tar.gz.sha256   # run inside dist/
```

The build is reproducible: the same source, toolchain, inputs and key give
byte-identical files. See `gui/appimage/README.md` for the image itself.

### Preparing a release

A build that will be published, including any alpha, beta or release
candidate, must carry its corresponding source. Build it with `--sources`
and a second hash-checked cache for the source archives, from a clean,
committed checkout (the archive contains Leptron's source at `HEAD`):

```sh
python3 gui/appimage/sources.py fetch --cache ~/leptron-launcher-sources        # first time: about 220 MB
python3 gui/appimage/sources.py notices --cache ~/leptron-launcher-sources --check
git status --short                                                               # must print nothing
sh scripts/build-dist.sh --launcher --appimage-cache ~/leptron-appimage-inputs \
    --sources ~/leptron-launcher-sources --signing-key RELEASE-KEY
( cd dist && sha256sum -c leptron-VERSION.tar.gz.sha256 )
```

This writes `dist/leptron-VERSION-sources.tar.xz` and lists it as the
fourth line of the signed checksum file. Build twice and compare: the source
archive's tar is byte-for-byte reproducible, and its xz compression is too
with the same liblzma version. Publish all six files together in the
release `vVERSION` of `pjohno/leptron` and keep the source archive for as long
as the release exists. Add nothing else: `leptron self update` rejects
releases with missing or unexpected files.

When a bundled component changes (a new wheel, CPython, runtime or Qt
version), update `gui/appimage/inputs.sha256`, then `gui/appimage/sources.json`
with the matching upstream sources, run `sources.py fetch` and
`sources.py notices` to regenerate `gui/appimage/notices/`, and update
`NOTICES.md` and `gui/appimage/LICENSING.md`. The tests check that the
notices, the source list and the release names agree.

Day-to-day development builds need no `--sources`; such builds are internal
only (see the start of this file).

## Release signing and trust

The builder accepts `--signing-key PATH` for an external OpenSSH Ed25519
key. It verifies the detached manifest signature against the trusted source
tree's `keys/leptron_allowed_signers` before writing the distribution.
Releases are signed with the Lepton release key, the one entry in that file.
Use only disposable keys in an isolated copy for development. Never put
private keys in the tree. The key file takes one
`leptron-release ssh-ed25519 PUBLIC_KEY_BASE64` entry per line.
The release signer and namespace are both `leptron-release`.

The internal verifier uses the persistent policy of the trusted installation.
It ignores any keys in the download. Discovery still reads metadata only.
The ordinary unsigned development workflow remains available in an
unenrolled installation. For the first trusted installation or an explicit
transition from a development build, verify the signed distribution and
bootstrap key list independently **before running any installer code**.
Then use `sh leptron-VERSION.install.sh --bootstrap-trust` with the archive,
checksum file and signature beside it. If replacing an existing same-version development build,
also specify `--reinstall`. The installer embeds the public keys from the
build source. This opt-in commits the initial policy only after successful
activation. From 0.1.0 the embedded key is the Lepton release key.

After enrolment, ordinary upgrades and reinstallations always require the
signed archive and script under the established policy. An ordinary uninstall
retains the trust requirement. Keep development testing in a separate home.
Never delete trust records to fix an error. The marker `trust-required`
and anchor live under Leptron's XDG data directory. The signed history is
under its XDG state directory. A pending signed policy can be completed by
`--recover` only if its chain and prior records agree. Damaged trust records
without matching recovery evidence require independent intervention.
Software rollback never replaces policy history. Restoring all local trust
records together is outside this protection.

For isolated tests run `python3 tests/run-tests.py -k test_self_auth`.
Tests require OpenSSH signature support and use synthetic assets.

## End-user requirements and SteamOS

The installed program needs an executable x86_64 Linux filesystem, a POSIX
shell for the installer and Python 3.9 or newer with its standard library.
APK inspection uses the included static native reader. Steam, a Lepton
Runtime, Rust, Java and Android SDK tools are unnecessary for Library
selection and APK inspection. An existing `apksigner` on PATH is optional
for host signature verification. SteamOS uses the same x86_64 Linux
artifact. The static reader avoids depending on the build host's libc.
Use an account-owned install and a Linux filesystem that supports ownership
and hard links for the Library. It has been tested on Linux without Steam
and on a Steam Deck with SteamOS.

## Leptron Launcher

`Leptron-Launcher-VERSION-x86_64.AppImage` is a normal portable AppImage for
x86_64 desktops with glibc 2.34 or newer. Download it, make it executable and
run it:

```sh
chmod +x Leptron-Launcher-VERSION-x86_64.AppImage
./Leptron-Launcher-VERSION-x86_64.AppImage
```

Its licences and notices are in the image (`--appimage-extract`, then
`NOTICES.md` and `licenses/`), and its corresponding source is
`leptron-VERSION-sources.tar.xz` in the same release, as `NOTICES.md` says.
To run the Launcher with modified Qt, PySide6, Shiboken6 or libfuse
libraries, follow the source archive's `README.md`; no signing key is needed.

It does not depend on its file name, its folder or an AppImage manager.
Moving, replacing or deleting it leaves the installed CLI, Lepton Runtimes,
Android Libraries, App Profiles and shortcuts unchanged: menu and Steam
shortcuts run the installed CLI, never the AppImage. To update the Launcher,
download and run a newer AppImage.

On first run, if no Leptron CLI is installed, the Launcher explains what it
will do and offers **Install Leptron**. That runs the installer carried in the
image on the archive carried in the image, exactly as above, into
`~/.local/share/leptron`. In a signed Launcher the image also carries the CLI's
own signed two-line checksum file, so a first installation in a new home
enrols the same release key as `--bootstrap-trust`, and an existing trusted
installation checks the signature against its own policy. If
`~/.local/bin/leptron` is a Lepton Runtime's command, the Launcher asks before
replacing it (`--take-over-command`); uninstalling Leptron restores it. If
you decline, the Launcher still works through the managed installation.

The CLI and the Launcher are released together with the same version, then
update independently: the CLI with `leptron self update`, the Launcher by
replacing the AppImage. A different CLI version is tolerated. The Leptron page
shows both versions and offers to install the CLI carried in the Launcher.

### Optional: Gear Lever

[Gear Lever](https://gearlever.mijorus.it/) can place the AppImage, add a
menu entry and check GitHub for updates. Use repository `pjohno/leptron` and
the release file pattern `Leptron-Launcher-*-x86_64.AppImage`, which matches
only the AppImage, not the source archive or the CLI files. Leptron needs no
AppImage manager. A manager does not check Leptron's signature: to verify a
download yourself, check it against the signed checksum file.
