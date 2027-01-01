# Leptron's command line

## Commands in this build

```
leptron status [--json]
leptron self status [--json]
leptron self available [--prereleases] [--json]
leptron self check [--prereleases] [--json]
leptron self update [VERSION] [--prereleases] [--dry-run | --yes --expect DIGEST] [--json]
leptron self rollback [--dry-run | --yes --expect DIGEST] [--json]
leptron self restore-command [--json]
leptron runtime list [--all] [--for APP] [--json]
leptron runtime info R [--verbose] [--timeout SECONDS] [--json]
leptron runtime check R [--timeout SECONDS] [--json]
leptron runtime available [--prereleases] [--json]
leptron runtime install VERSION|FILE [--steam | --standalone] [--reinstall] [--yes]
                        [--accept-unsigned] [--dry-run] [--json]
leptron runtime install --tv [VERSION] [the same options]
leptron runtime install VERSION (--steam | --standalone) (--prepare | --yes --expect DIGEST) --json
leptron runtime remove R [--switch-to R2] (--dry-run | --yes --expect DIGEST) --json
leptron runtime update [R] [--steam | --standalone] [--yes] [--accept-unsigned] [--dry-run] [--json]
leptron runtime use [R --new-apps | --default --new-apps] [--json]
leptron version [--json]          # also: leptron --version
leptron help [COMMAND ...]        # also: leptron COMMAND --help
leptron completion bash|zsh|fish
```

The Library, app, Steam and App Profile commands are described below.

**R** names a Lepton Runtime by its version (`0.5.0` or `v0.5.0`), the part
of a prerelease version after the dash (`dev.41` for `0.5.0-dev.41`), its name
(`Lepton 0.5.0`), its Steam tool ID, or its folder (anything with a `/`). A
name that fits more than one Runtime is refused (`ambiguous`) with the
candidates; one that fits none is refused (`unknown-runtime`).

**Android TV Runtimes** have the same version numbers as standard ones, so
their names start with `tv-`: `tv-0.5.1` (or `tv-v0.5.1`, or `tv-dev.41`). A
version without `tv-` always means the standard Runtime. Leptron treats the two
as different kinds: neither is an update of the other, and an app whose data
was made with one is not started with the other (`profile-form-factor`) until
its App Profile is deleted.

- `runtime list` shows the usable Lepton Runtimes Leptron finds (see
  [layout.md](layout.md)), newest first: version, Android System, ARM64
  Translator and place. `--all` adds older Runtimes and those needing
  attention. With `--json`, every Runtime found is listed, with its `state`:
  `ready`, `older`, or `attention` (and a `reason`).
- `runtime info` shows a Lepton Runtime's version, Android System, ARM64
  Translator and place. `--verbose` adds the Steam tool ID, folder, Android
  image and Android Base.
- `runtime check` asks the Runtime whether its files are complete and
  unchanged. It never repairs anything, and never uses the cache.
- `runtime available` lists the published Lepton Runtime releases, newest
  first, with the date and whether each is a prerelease, signed, or already
  installed. Prereleases are shown with `--prereleases`, or while no stable
  release exists. Android TV releases are listed too, as `tv-VERSION`; with
  `--json` they are in `tv_releases`, apart from `releases`. It reads GitHub's release list and downloads nothing.
- `runtime install` installs a Lepton Runtime **beside** the ones already
  installed, from a published release (`VERSION`) or a bundle file
  (`NAME.tar.gz` with `NAME.install.sh` and `NAME.tar.gz.sha256` beside it).
  `--tv` installs the newest Android TV release, `--tv 0.5.1` or `tv-0.5.1` a
  specific one; a bundle file needs no option.
  Leptron verifies the bundle (see below), then runs the bundle's own
  installer with `--runtime-only`: Leptron itself never extracts, registers or
  sets up a Runtime. It goes into Steam's compatibility tools folder when
  Steam is found, otherwise into Lepton's standalone folder; `--steam` and
  `--standalone` choose. Afterwards Leptron checks the new Runtime. An
  installed Runtime is never replaced: installing the same one again is
  refused (`already-installed`).
- `--reinstall` replaces the installed copy of the **same** Lepton Runtime,
  for example when `runtime check` finds damage. Leptron first has the
  bundle's installer report the bundle's identity without changing anything,
  and goes on only when the Steam tool ID, bundle, Android image and Android
  Base all match the installed copy (a matching version alone is not
  enough; otherwise `different-runtime`). It asks before replacing anything
  (`--yes` skips that question). The Runtime's settings are kept, a copy
  holding saved app profiles is kept beside it, and a failure restores the
  installed copy.
- `runtime update` installs the newest published release newer than R
  (default: the newest installed Lepton Runtime, standard if there is one)
  beside it. An Android TV Runtime gets Android TV releases only. R stays installed
  and apps keep the Lepton Runtime they use. A stable Runtime is offered
  stable releases only, while one exists.
- `runtime use` shows the Lepton Runtime that new apps use. `use R
  --new-apps` chooses it (it must have the management interface), `use
  --default --new-apps` returns to asking each time. Nothing else changes
  this choice: installing or updating a Runtime never does.
- `--dry-run` shows what would be done, and downloads and runs nothing.
- `status` adds Steam's folder, the number of Runtimes found and anything
  needing attention. It runs no Runtime: Runtimes not yet read are counted
  as such.
- `status` also shows the Lepton Runtime for new apps, or that Leptron asks each time.
- `--json` may come before or after the command.

## Checked Runtime operations

For a graphical caller, read `runtime list --all --json` first. Look for
`install-signed` or `remove-registered` in `runtime_operations`. If absent,
keep the corresponding operation unavailable. Keep using the trusted
native command and argument arrays. Never fall back to a plain install
or an unchecked removal after a failed request.

**Install a specific published version.** Use `runtime available --json`
for discovery. Its signed flag indicates that a signature is advertised.
Filter prereleases unless requested, including when no stable release
exists. Pass the chosen release tag and one explicit layout throughout.

```sh
leptron runtime install "$version" --standalone --prepare --json
# After reviewing the returned plan and confirming it
leptron runtime install "$version" --standalone --yes --expect "$digest" --json
```

Use --steam for the normal native Steam location. --prepare downloads
and verifies the signed files, runs installer preflight and returns
`state=planned`, `operation=install`, plan and digest without installing.
The plan includes root, layout, registration (possibly null), tool ID,
bundle, image and Base IDs and authenticated file hashes. Show the exact
destination and registration before confirmation. A newer version uses
the same flow. No replacement, profile migration or changes to selections.

The second call checks the release and preflight again. Keep the native
download cache under the user's home available to both calls. The current
GUI's temporary inventory cache is unsuitable for downloads. Checked
releases use `$XDG_CACHE_HOME/leptron/downloads/checked` with the usual
~/.cache fallback. Confirm success only for `state=installed` with the
reviewed digest. Legacy --dry-run stays advisory and downloads nothing.

**Remove one installation.** Use the exact canonical root from inventory.

```sh
leptron runtime remove "$root" --dry-run --json
# Only after reviewing a plan without blockers and confirming it
leptron runtime remove "$root" --yes --expect "$digest" --json
```

The Runtime must advertise runtime-remove-registered and runtime-dependencies.
Older tools remain visible. Preview can refuse or return `state=planned` with nonempty
`plan.blockers`. In either case keep the installation. `plan.switches`
lists the apps, Steam shortcuts and new-app choice Leptron moves before
removal; the confirmed digest covers them. Successful removal
returns `state=removed`, path and digest. JSON execution requires --expect.
Do not infer success from a process exit alone. On outcome-unknown or lost
output during apply, inspect local inventory and registration before further
changes. Never automatically retry.

## Everyday use

- **Completion.** Leptron's installer installs completion for bash, zsh and
  fish: commands, options, package IDs, Lepton Runtimes, Steam accounts,
  folders and APK files. It works in a new shell. Bash needs the
  bash-completion package; zsh needs
  `fpath=("${XDG_DATA_HOME:-$HOME/.local/share}/zsh/site-functions" $fpath)`
  before `compinit` in `~/.zshrc`. Without the installer, load it by hand:
  `source <(leptron completion bash)`. A completion file that is not
  Leptron's is never replaced.
- **Confirming.** A command that changes or deletes something shows what it
  will do. In a terminal it asks; `--yes` answers yes. In a script (or with
  `--json`) it changes nothing without `--yes`. `--yes --expect DIGEST`
  still applies only the exact plan reviewed earlier.
- **Choosing a Lepton Runtime.** `run` (and `steam add`) use the app's own
  Lepton Runtime. When it has none, the only usable Runtime is chosen, or
  Leptron asks which one, and the choice is saved for the app (change it with
  `runtime use R --app APP`).
- **Desktop menu.** `menu add APP` creates a launcher in the applications
  menu. It starts `leptron run PACKAGE` through the installed Leptron, so
  the app uses the same App Profile and Runtime preference as a CLI launch.
  Keep the app's Library selected when starting it. Run `menu add APP`
  again after updating the APK to refresh the icon.
  - `menu list [APP]` shows the selected Library's entries, including legacy
    launchers. `info APP` warns when one still uses the Runtime's launcher.
  - `menu add APP` asks before adopting an old launcher and keeps its name
    and icon. Use `menu adopt --all` to convert every legacy entry for the
    selected Library. Preview with `--dry-run` or confirm with `--yes`.
  - `menu remove APP` removes the launcher and its managed icon.
    `uninstall APP` includes this step in its confirmation. Leptron checks
    the recorded file hashes before replacing or deleting files.
- **Steam.** Steam must be closed while Leptron changes its files. Leptron
  never closes or starts Steam: in a terminal it asks you to exit Steam and
  press Enter, and if Steam is still running nothing changes. Leptron keeps a
  `.leptron-backup` copy of each Steam file it changes.
  - `steam add APP [--name NAME] [--runtime R] [--steam-account ACCOUNT]
    [--dry-run]` adds a shortcut that starts a Library app with its Lepton
    Runtime and its one App Profile, the same data `leptron run` uses.
  - `steam add FILE` adds an APK, APKM or XAPK outside the Library. Its data
    stays in Steam's own folder for that shortcut, and the shortcut points at
    the file, so keep the file where it is.
  - The Play Store is added like any Library app: install its APK
    (`com.android.vending`) and `steam add com.android.vending`. Use a
    Runtime with Google apps.
  - `steam update APP|FILE [--runtime R]` points the
    shortcuts at the app's Lepton Runtime (or R), for example when the one
    they used was removed. Only Steam's compatibility tool setting changes:
    the AppID, name, artwork and data stay. `runtime use R --app APP` offers
    to do the same.
  - **Artwork.** `steam add` also gives the shortcut artwork made from the
    app's icon: the icon, a logo, a portrait cover, a horizontal cover with
    the app's name and a phone (the app's own TV banner when it has one) and
    a hero image with the phone and a computer. `--no-artwork` skips it, and
    `--artwork KIND=FILE` (portrait, horizontal, hero, logo or icon; PNG,
    JPEG or ICO as Steam takes them) uses your own image. Artwork comes from
    `.apk` and `.apkm` files; an app without an icon Leptron can read gets a
    plain one.
  - `steam artwork APP|FILE [--artwork KIND=FILE] [--refresh]`
    adds or renews the artwork of existing shortcuts, for example after an
    app update. Leptron only replaces or removes artwork files it made
    itself: anything else in Steam's artwork folder for the shortcut, such
    as artwork you chose in Steam, is kept and listed. Your own `--artwork`
    images stay until you give another.
  - `steam remove APP|FILE|--google-play` removes the shortcuts from every
    account, and the artwork Leptron made for them, and keeps the data.
    `--google-play` is the old "Google Play (Lepton)" shortcut earlier
    versions added, which Lepton 0.5 no longer starts; `steam list` points it
    out.
  - `steam list [APP]` lists every shortcut that uses a Lepton Runtime and
    says which ones will not start because their Runtime is not installed.
  - `uninstall` does not change Steam; it says which shortcuts remain to
    remove.
- **Older data.** An app can have data outside its App Profile: the data of
  an older Steam shortcut, or of `leptron run` before v0.5.0. `info APP` and
  `profile list --other` show it. `profile remove PATH` deletes one such folder;
  `reset APP --all` deletes the App Profile's User Data and all the app's
  other data, so the next start begins afresh; `uninstall APP --delete-data`
  includes it. Data in use by a running app is never deleted. These need a
  Lepton Runtime with interface 1.4. `profile list` searches for it only
  with `--other`, because that asks a Runtime about every app.
- **Old command names** print their replacement and exit 2, for example
  `'add-to-steam' is now 'leptron steam add APP'`.

## Android Library and APK inspection

- `leptron library [--json]` lists the selected Library and known candidates.
  A disconnected or replaced Library keeps its saved path and identity.
  Reconnect the expected Library to resume. Candidate discovery reads only the
  saved selection, the default path and a validated known legacy setting.
  The report also counts record files in Lepton's existing retained-data
  registry. The records and their data stay under Lepton's ownership.
- `leptron library create [PATH]` creates and selects an Android Library in an
  empty directory. The suggested path is `~/Android_Library/`. Disconnect
  an existing selection before creating a new Library. An existing Library
  can be selected with `library use PATH`. It is not converted or repaired.
- `leptron library disconnect` clears only Leptron's selection.
- `leptron inspect FILE [--locale TAG] [--json]` reads APK, APKM and XAPK
  (also as `.zip`) metadata including package, display name, launcher label, version, ABI,
  split and XAPK OBB inventory. Package identity comes from the literal
  manifest package. The application label is the catalogue display name;
  a resolved launcher label is reported separately. Unresolved application
  names fall back to the package identifier.
- Without a locale, unqualified resources are preferred, then English. An
  explicit locale such as `fr-CA` considers compatible locale resources,
  then default values and English. This is an offline view without device
  overlays. JSON reports the label source and whether resource inspection
  was incomplete. The command leaves input files and Libraries as they are.

## Application catalogue

- `leptron list [--long] [--json]` shows a table of the selected Library's
  apps: name, package ID, version, Lepton Runtime and Steam shortcuts, then a
  note for anything that needs attention. Without a terminal the columns are
  separated by tabs. `--long` shows the detailed records instead (stored
  revisions, staged updates and recorded Android installations) and also
  checks APK bytes against the stored hashes.
- `leptron info APP [--long] [--json]` shows one app: its version, signature
  check, whether Android has installed it, its Lepton Runtime, App Profile,
  Steam shortcuts, any other data and Shared Folders. It checks the stored
  APK and any candidate. Use an exact package ID or an unambiguous
  application name. `--long` shows the detailed records.
- Disconnected or replaced Libraries are reported directly. Interrupted
  transactions are shown as repair-required. Neither catalogue command
  repairs files or accesses Steam, Android or a Runtime.

## Application transactions

- `install FILE [--name NAME] [--obb FILE]` adds an APK, APKM or XAPK
  to the selected Library. An XAPK may also be named `.zip`, as download
  sites often serve it: what is inside decides, and a ZIP without an APK is
  refused. Lepton installs it into Android at first launch.
  The installation preview and stored result include `library.path` and
  `library.id` in JSON. Compare both with the displayed catalogue and pass
  the reviewed `plan` to `--expect` when confirming the same file.
  `update FILE` prepares a candidate and keeps the active Library APK.
- Installation and updates report verified, unverified or failed host signatures.
  A signature is unverified when `apksigner` is not installed. In a terminal
  Leptron explains this and asks; otherwise an unverified input needs
  `--accept-unverified` (`--yes` does not accept it). An update
  cannot bypass an established signer. Failed verification and unproven
  signer changes are refused.
- `update APP --cancel` cancels a candidate. `update APP --restore-apk`
  restores the Library APK and keeps installed Android versions and User
  Data in place. `reinstall APP` schedules the current APK without resetting
  its App Profile. `library repair [APP]` resumes a checked file journal.
  Restore and repair defer to Runtime-aware handling when profile records
  make offline safety uncertain.
- `library refresh-metadata APP|--all [--locale TAG]` can fill missing display
  and version names from the active, byte-checked APK. Use
  `--adopt-unresolved` to include legacy names equal to a package ID with
  unknown provenance. The preview shows the exact proposed changes and
  keeps known custom names. It updates display metadata without reinstalling.
- Use `--dry-run` to review a plan. For actions that require confirmation,
  confirm in a terminal, give `--yes`, or apply a reviewed plan with
  `--yes --expect PLAN`. Use `--replace-same-version` as a separate
  opt-in for different bytes with the same version. A changed plan is refused.
  Bulk results identify individual successes and refusals.

## Leptron itself

The three discovery commands below are read-only. They need no Lepton Runtime, Steam,
Podman or Qt. They never fetch artifacts or check in the background.
An enrolled installation uses OpenSSH `ssh-keygen -Y verify` to establish
local rollback eligibility. Missing verification support disables rollback
while leaving the inventory readable.

- `self status` reads only the local installation. It reports `running_version`,
  `program`, `mode` (source or installed), `managed`, `active_version`,
  `previous_version`, `command_state` and `rollback_available`. `command_state`
  is what `~/.local/bin/leptron` is: `absent`, `leptron`, `lepton-runtime`,
  `dangling`, `other-link` or `other-file`. Unrecognised links give null
  versions. Managed means this process runs from the active version with
  matching installation records. The previous version is inventory.
  `rollback_available` requires a successful local installer review, including
  command ownership, integrity and the current trust policy. `rollback_reason`
  is null on success or gives a reason such as `signature-invalid`,
  `no-rollback` or `recovery-required`. `recovery_required` indicates an
  outstanding installer journal or trust write. Always preview again before
  execution.
- `self restore-command` links `~/.local/bin/leptron` to the installed CLI
  again when nothing is there; its `state` is `restored`, or `present` when
  something is (it is left as it is). Removing an older Lepton Runtime (v0.4.3
  or earlier) with its own tool can remove the command; `runtime remove` puts it
  back by itself, and Leptron Launcher offers to at start-up.
- `self available` reads the public `pjohno/leptron` GitHub release list.
  It returns `releases` in descending SemVer order with `tag`, `version` and
  `prerelease`. Its `state` is `available`, `no-releases` or `no-stable-releases`.
- `self check` includes the local status and compares the running version with
  `latest_version` (null if none). The running build need never have been
  published. The `comparison` is `update-available`, `up-to-date`,
  `installed-ahead`, `unknown-version`, `no-releases` or `no-stable-releases`.
  The `state` repeats this result for an active managed invocation. Otherwise
  it is `unmanaged-installation`, even for a checkout of the same version.

Both network commands default to stable releases, even when only prereleases
exist. `--prereleases` includes both for that invocation. Drafts are ignored.
Published tags must have the form `vVERSION` with a matching prerelease flag.
The uploaded assets must be exactly `leptron-VERSION.tar.gz`, its `.sha256`
and `.sha256.sig` sidecars, `leptron-VERSION.install.sh`,
`Leptron-Launcher-VERSION-x86_64.AppImage` and `leptron-VERSION-sources.tar.xz`.
Nothing else is accepted, and nothing may be missing. The filenames omit the
tag's leading v. The signed `.sha256` lists the archive, the installer, the
AppImage and the source archive, in that order. Self-update checks those lines
and records the AppImage's and the source archive's checksums, but never
downloads either. Both commands return `repository`, `prereleases`
and `authentication: "not-checked"`. A listed signature is only GitHub metadata.

Success returns exit 0 and `status: "ok"`, including empty results and available
updates. Discovery fails closed on malformed published releases. Errors return
exit 1 and `status: "error"` with a `reason` such as `network`, `rate-limit`,
`malformed-response` or `incomplete-discovery` (including pagination beyond
five pages of 100). A partial list cannot establish the newest version.

### Confirm a Leptron update or local rollback

Run the active installed command. Updates require an enrolled installation
and the independently trusted Leptron signing policy described in INSTALL.md.
No unsigned override exists. No operation runs in the background.

```sh
leptron self update --dry-run --json
leptron self update --yes --expect DIGEST --json
leptron self rollback --dry-run --json
leptron self rollback --yes --expect DIGEST --json
```

Replace DIGEST with the top-level `digest` from that operation's preview.
Use the same VERSION and channel options in both calls. With no VERSION the
newest eligible release is selected. Supply a version to pin it explicitly.
Use `--prereleases` even for an explicitly named prerelease. Updates must
advance SemVer. Use local rollback to return to the recorded previous
installation. An unenrolled development home can roll back locally and its
plan reports `local-development`. In an enrolled home the retained build must
still be authorised. Neither rollback step uses the network.

The update preview downloads and verifies the release in private temporary
storage, then discards it. It does not activate anything. A successful preview
returns `state: "planned"` and a `plan` containing the installation, destination,
selection, policy identity and checksums. Execution downloads and verifies
again. A terminal can review and confirm in one invocation without flags.
JSON and other non-interactive callers must use the checked pair. Bare
`--yes` is refused. A changed selection, installation or policy needs a new
preview. The installer reconstructs the plan under lock before activation.

A completed handoff includes the installer's JSON as `installer` and its
exit code as `installer_exit`. Success reports `installed` or `rolled-back`.
Busy installers return CLI exit 3 with `status: "busy"` and installer exit 4.
Refusals also return 3. Errors return 1. An interrupted or inconsistent
reply gives `reason: "outcome-unknown"` with unknown recovery requirements.
Do not repeat a change blindly. Check `self status` and use a trusted
standalone installer's `--recover --json` for an unknown result or a pending
transaction. Review the resulting state before planning any further action.

### Reading self-management JSON in a frontend

For valid update and rollback requests use the top-level `operation`,
`status`, `state` and `reason`. The nested installer response is preserved.

| Result | Meaning |
|---|---|
| `ok`, `planned` | Show the plan and request confirmation. |
| `ok`, `installed` or `rolled-back` | Activation verified. `restart_required` is true for a running GUI. |
| `busy` | Another writer holds the lock. Refresh status when it finishes. |
| `refused` | The operation was declined. Inspect the reason and obtain a fresh preview. |
| `error`, `activation-failed` | The installer restored the old links after failed activation. |
| `error`, `outcome-unknown` | The final state needs reconciliation. Restart and recovery flags are null. |
| Other `error` | Show the failure and inspect recovery requirements. |

Check `recovery_required` independently. True requires recovery, false means
no recovery was reported and null means uncertain. For missing or invalid CLI
output after execution, treat the outcome as unknown too. After recovery
compare the active version to the running version before resuming GUI work.
Never infer success from the exit code alone.

### Repeat the isolated CLI qualification

On a build host with the normal distribution toolchain and OpenSSH, run
the following from the repository root. Choose a new private output path.

```sh
work=$(mktemp -d)
python3 -I tests/test_self_lifecycle.py --prepare "$work/bundle"
python3 -I "$work/bundle/qualify.py" -v
```

Copy the complete trusted test bundle to a private directory on the target
and run `python3 -I qualify.py -v` there. Expect six passing tests. The
bundle includes an intentionally broken test release. Never use its installers
directly against a real home. The harness creates disposable homes, starts a
loopback HTTPS server, verifies signed test artifacts and checks interruption
and recovery. It needs Linux with procfs, Python, standard shell utilities,
OpenSSH and the OpenSSL command for temporary TLS certificates. Normal
updates use Python HTTPS and OpenSSH without the OpenSSL command.
Private signing keys stay in temporary build storage and are discarded.

## Lepton Runtime releases and trust

Leptron reads releases from the Lepton project on GitHub, anonymously, over
`https` only and only from GitHub's release hosts, also after redirects.
When it downloads a release (`runtime install`, `runtime update`), the
files go to `$XDG_CACHE_HOME/leptron/downloads/VERSION/`, a
private folder; a file is kept only once it matches the release's `.sha256`
file, which must list exactly the archive and the installer.

Leptron ships the Lepton release key (`keys/allowed_signers`). A signed
release must carry a valid signature by that key; an invalid signature is
refused (`signature-invalid`) and can never be overridden. A release without
a signature is **unsigned**: its checksums only show that the files were not
damaged, so Leptron asks before installing it. Without a terminal to ask on
(or with `--json`) an unsigned bundle is refused (`unsigned`) unless
`--accept-unsigned` is given; `--yes` does not accept it. The same rules
apply to a bundle given as a file, with its `.sig` file when there is one.

## Results

With `--json`, every command prints exactly one JSON object on stdout.

| Exit code | Meaning |
|---|---|
| 0 | Done |
| 1 | Error |
| 2 | Usage: the command line was wrong |
| 3 | Refused (also busy, or confirmation required) |

A refusal or error carries these fields:

| Field | Content |
|---|---|
| `status` | `refused`, `busy`, `confirmation-required` or `error` |
| `reason` | A stable code. Programs act on this, never on the text |
| `source` | `runtime` when the Lepton Runtime decided, `leptron` when Leptron did |
| `title` | One line saying what did not happen |
| `message` | What happened, for a person |
| `data` | Details: always `runtime` (the folder given), plus any the Runtime reported, such as `problems` |
| `actions` | What to do next: a list of `{text, command}`; `command` may be null |

Without `--json`, the same title, message and actions go to stderr, and
stdout stays empty.

## Words

Leptron says:

| Say | Not |
|---|---|
| Lepton Runtime | Lepton tool, compatibility tool (except Steam's own terms, such as "Steam's compatibility tools folder") |
| Android System | Android image or container version |
| ARM64 Translator | ARM translator |
| App Profile | container, Container Storage |
| `leptron runtime …`, `leptron profile …` | plural command groups |

`tests/test_terms.py` checks Leptron's messages, help and documentation
against this list.

### Library launch and maintenance

Use `leptron runtime use R --app APP` to set a Library app's preferred
Runtime. New imports record the configured `--new-apps` preference, when
one exists. Use `leptron run APP --runtime R` to choose a Runtime for one
launch. Use `leptron update APP --now` to apply a stored APK or staged
candidate without launching its activity. Installation is decided by Android.
The checked launch path requires the `launch-checked-revision` capability.
`leptron session list` lists Runtime sessions. `leptron stop APP` selects
only a manageable session for the app's canonical App Profile.

An app keeps the kind of Runtime its App Profile was made with: with Google
apps (GApps) or without. The first launch may use any Runtime. After that,
`run`, `runtime use R --app APP` and `runtime list --for APP` refuse a
Runtime of the other kind (reason `profile-google-apps`) until the App
Profile is deleted with `leptron profile remove APP canonical`. Google
sign-ins and Google data cannot move between the two kinds.

`leptron run APP --google-sign-in` installs the app, then opens the Play
Store instead of the app, so you can sign in to Google in the app's own App
Profile. Each app has its own sign-in. It needs a Runtime with Google apps
whose interface offers `launch-google-sign-in`, and saves that Runtime for
the app. The session stays open while Google services update; stop it with
`leptron stop APP` when you have finished. If Google says the device is not
certified, `leptron profile google-id APP` prints the device ID to register
at https://www.google.com/android/uncertified.

Use `leptron config share APP NAME PATH` to make an explicit read-only
share. Add `--writable` to permit writes. Listing `config share --defaults`
does not enable any folder.

`leptron config media APP on` shares the person's Music, Pictures and Videos
folders read-only; `off` stops it. Other folders are left as they are. Lepton
applies the change the next time the app starts, from Leptron or from Steam.

`leptron config video APP on|off` turns experimental hardware video decoding
on or off for the app, and `leptron config hotplug APP on|off` experimental
controller hotplug. Controller hotplug lets Android read all of the
computer's input devices, including the keyboard. Both are saved with the
app and apply the next time it starts, from Leptron or Steam, with a Lepton
Runtime with interface 1.13 or later; a Steam launch option for the same
setting wins. Until you set one, the Runtime decides: standard Runtimes leave
both off. Android TV Runtimes turn both on, but not controller hotplug when
your user account can read the keyboard directly. `config show` lists what
applies.

Destructive operations show their plan and ask, or take `--yes`. A script
can preview first and then apply exactly that plan with `--yes --expect
DIGEST`, using the `digest` or `plan` the preview returned. Longer Runtime operations can require Podman, the original Android
Base or an idle profile. No operation stops a running app on your behalf.

- `profile backup APP`, `profile backups [APP]`, `profile restore BACKUP`
  and `profile delete-backup BACKUP` manage Runtime backups. Leptron
  Launcher offers **Restore…** and **Delete…** for a selected backup. A
  restore keeps the data it replaces as a new backup.
- With a Runtime that hard-links backups (`backup-hard-links`, Lepton
  0.5.2), a backup shares the installed app with the profile instead of
  copying it, and its size is what deleting it frees (`own_bytes`).
  Migration backups are deleted automatically after 5 normal sessions and
  14 days; other backups are kept until you delete them.
- `profile migrate APP --runtime R --link-downloads` also shares the game's
  downloaded data (`Android/data/PACKAGE`) with the backup, which saves that
  space, but saves kept there are then not protected: if the game changes
  those files, the backup changes too. It needs a Runtime with
  `migrate-link-downloads`.
- `uninstall APP` keeps verified canonical User Data. Use `--delete-data`
  to include that profile in the confirmed removal. A subsequent install
  can restore it explicitly with `profile restore PACKAGE --app APP`.
- `profile adopt PACKAGE` previews recording a checked legacy retention entry
  in the versioned guard. `profile list --kept` lists profiles with a local
  guard. `profile clean` previews guarded profiles with no matching app.
- `profile remove-google-play` previews deleting the shared Android data of
  the old "Google Play (Lepton)" shortcut (games installed through it, their
  saves and the sign-in). It has no Library receipt, so only this finds it.
  A Runtime with `google-play-data-remove` (interface 1.9) checks the folder
  and refuses while anything uses it.
- `library empty` previews uninstalling all app entries and retaining their
  profiles. `library remove` removes the marker and clears Leptron's
  selection when the directory contains only that marker.
- `storage` reports allocated bytes for detected Library and Runtime
  contents. `storage free` reports filesystem capacity and lists previous
  Runtime copies. Use `storage free --previous PATH` to preview one identified
  standalone copy, or `storage free --base BASE_ID` to preview one preserved
  Library Base. Inaccessible contents and shared files can affect totals.
- `runtime list --for APP` checks discovered Runtimes against the canonical
  profile. `runtime info R` includes available dependency evidence.
  `runtime remove R` previews removing one eligible standalone or Steam installation.
  With a Runtime of interface 1.11 (`runtime-remove-leaves-references`),
  Library apps that prefer it and Steam shortcuts that start with it are
  only named: they are left as they are, an app asks for another Runtime
  when it next starts, and a shortcut needs another chosen in Steam or with
  `leptron steam update`. `--switch-to R2` moves them first instead (Steam
  closed). With an older Runtime (1.10) they are always switched first, to
  `--switch-to R2` or the newest other Runtime of the same kind (with or
  without Google apps); an app whose data needs the other kind keeps no
  preference instead. The choice for new apps moves either way. The preview
  lists every change in `plan.switches` and the summary. Incomplete
  evidence, a default Runtime, local profiles and running apps can still
  block removal. A running app is named in the refusal. App data is never removed: a
  profile left without its image is named, and a base that was never
  preserved is copied into place first. A Runtime too old to remove
  itself (no `runtime-remove-registered`) is removed by a newer installed
  Runtime with `runtime-remove-other` (interface 1.8), with the same checks.
  The installed Runtime with the newest removal rules (1.11, then 1.10,
  then the newest interface and version) does the checks and the removal.

Leptron remembers the IDs and paths of previously selected Libraries in
its own settings for dependency checks. Disconnecting one keeps that
evidence. Reconnect a Library or explicitly select its new path when a
Runtime removal is blocked by unavailable storage.

## Application detail commands for graphical clients

Use JSON for these requests. Refresh when the selected Library or target
changes. Treat tokens as opaque and never retry an uncertain operation
automatically.

- `runtime list --for APP` returns the application identity, each
  Runtime's `app_profile` check and a `launch_token` on every ready Runtime
  with checked launches, whatever its check says: a Runtime that needs a
  migration offers it when the app starts, as in Steam. Pass the
  corresponding absolute root and token to
  `run APP --runtime ROOT --expect TOKEN`.
- `session list --library` matches active canonical profiles in the
  selected Library. Only offer `stop APP --expect TOKEN` with a current
  non-null `stop_token`. The CLI checks ownership and the specific session
  again before asking the Runtime to stop it.
- `profile list --details` includes backup inventory and allocated byte
  counts. A null size or backup inventory indicates unavailable information.
  Add `--other` to include other data; `other_searched` is false without it.
  Obtain a fresh removal plan and confirm the exact profile or backup.
- `update FILE --dry-run` includes Library identity and current revision.
  Verify the package before submitting the checked staging command.
- Preview `steam add APP --runtime ROOT` or `steam remove APP` with
  `--dry-run`. Check the account or removal list and repeat with
  `--expect DIGEST` in place of the preview flag. Exit Steam first.
  Menu changes use `--dry-run` followed by `--yes --expect DIGEST`.
