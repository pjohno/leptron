# Changelog

Leptron uses semantic versioning. Builds before the first release are
`0.1.0-dev.N`.

## 0.1.2 (unreleased)

For Lepton Runtime 0.5.2, which makes migration backups much smaller and deletes them automatically.
Works with older Runtimes too.

- **Restore…** in Leptron Launcher restores a selected backup, after a
  confirmation. Before, deleting it was the only choice. The data a restore
  replaces is kept as a new backup.
- Backup sizes show what deleting the backup frees. Lepton 0.5.2 shares the
  installed app between a backup and the profile, and `du` would count it
  as if it were copied.
- `profile migrate --link-downloads` shares a game's downloaded data with
  the migration backup instead of copying it, at your risk (needs Lepton
  0.5.2).
- `profile backups` says how to restore a backup.

## 0.1.1

Adds Android TV Runtimes. Installing them needs Lepton's Android TV releases, the first of which is
0.5.1.

- Android TV Runtimes: `runtime install --tv` installs the newest one, `tv-0.5.1` names a specific
  one, and **Download official runtimes** in Leptron Launcher has a **Type** choice. Leptron keeps
  them apart from standard Runtimes of the same version: separate updates, and an app's data stays
  with the type that made it.
- The hardware video and controller hotplug switches, `config show` and `list` show what the app's
  Runtime does with a switch you have not set. Android TV Runtimes turn both on by default, and the
  switches showed them as off. `default_switches` in JSON names the ones not set.

## 0.1.0

First public release of Leptron: the `leptron` command-line tool and the Leptron Launcher
AppImage, both version 0.1.0. Library apps need Lepton Runtime 0.5.0 or later; an older Runtime
(v0.4.x) can be installed and removed for Steam games. Changes since 0.1.0-dev.24:

- **Add to Steam** in Leptron Launcher works again after an app's shortcut was removed in Steam
  itself. Steam keeps the removed shortcut's Runtime setting, which Leptron refused to replace.
- Generated Steam artwork: the wide cover shows the app's icon, name and a phone with the icon pulled
  out of its screen; the hero shows the phone sending the app to an old computer. Your own images and an app's TV banner still come first.
  Renew existing shortcuts with `leptron steam artwork APP`.
- `runtime remove` no longer refuses a Runtime that fails its checks: with a Runtime of interface
  1.12 the removal plan warns instead, and app data outside the Runtime's folder is kept.
- Install an older Lepton Runtime (v0.4.4) with `runtime install` or the Launcher. It is listed as
  older: Steam games can use it, Library apps need Lepton Runtime 0.5.0 or later.
- Remove an older (v0.4.x) Runtime with its own removal tool: Leptron shows that tool's plan for
  confirmation, then runs it. Its refusals are shown as they are.
- `config video APP on|off` and `config hotplug APP on|off`, and two Launcher checkboxes,
  **Hardware video decoding (experimental)** and **Controller hotplug (experimental)**, save an
  app's launch settings; the Runtime applies them at the next start, from Leptron or Steam
  (interface 1.13). A Steam launch option for the same setting wins. `config show` and `list`
  report both.
- Removing an older Lepton Runtime (v0.4.3 or earlier) with its own tool could also remove the
  `leptron` command; Leptron now puts it back. `self restore-command` does the same, `self status`
  reports `command_state`, and Leptron Launcher offers to put a missing command back at start-up.

## 0.1.0-dev.24 (unreleased)

- `runtime remove` (and **Remove** on the Runtimes page) no longer refuses a Runtime that apps or
  Steam shortcuts use: it shows them, moves them and the choice for new apps to the newest other
  Runtime of the same kind (or `--switch-to R`), then removes it. Steam must be closed when
  shortcuts move. With a Runtime of interface 1.10, Runtimes left without another with their image
  are only named, and a never-preserved base is copied first. App data is always kept.
- Launcher: choosing a Runtime for an app saves it straight away, not only when you press Play.
- Fix previews whose summary is one text (such as `profile migrate`) printing one character per line.
- The Steam Deck guide (docs/steam-deck.md) now holds what Lepton's own Deck guide covered:
  Touchscreen Native Support with a picture, choosing a game's Runtime, Google Play, and the
  clean-slate steps.
- Launcher: say that installing a Runtime can take several minutes.
- Launcher: offer to update the CLI at start-up when the Launcher carries a newer one.
- Launcher: restart by itself after the CLI changes (update, rollback or matching CLI), instead of
  waiting for a click on Restart.
- Read app names and icons from large resource tables (up to 64 MiB, such as the Play Store's).
- Runtimes page: **Download official runtimes** (was **Install runtime**) and a new
  **Install runtime from file** for local bundles, asking before an unsigned one.
- Accept an XAPK named `.zip`, as download sites often serve it; the contents decide.
- Show profile backups in a compact table with full backup IDs and a deletion hint.
- `profile remove-google-play` deletes the old Google Play (Lepton) shortcut's shared data after a
  review (needs a Runtime with interface 1.9).
- `runtime remove` (and the Runtimes page) can remove a Runtime too old to remove itself: a newer
  installed Runtime (interface 1.8) runs the same checks and removes it.
- Remove `steam add/update/artwork --google-play`: the Play Store is a Library app now (install its
  APK and add it to Steam like any app). `steam list` points out an old "Google Play (Lepton)"
  shortcut, which Lepton 0.5 no longer starts, and `steam remove --google-play` still removes it.
- `runtime remove` uses the installed Runtime with the newest removal rules (it took the first one
  it found, so an older Runtime's refusals could still apply).
- With a Runtime of interface 1.11, `runtime remove` no longer switches apps and Steam shortcuts or
  needs Steam closed: they are named and left for you; `--switch-to R` still moves them first.
- Launcher: start quickly with several Runtimes installed. It now uses your own cache, so Runtimes
  are not described again, and their Android images not hashed again, every time it starts.

## 0.1.0-dev.23 (unreleased)

- Add the app name in bold white lettering to generated Steam portraits and logos.
- Skip oversized optional game asset packs when reading APKM artwork so
  the base icon and smaller resource splits remain available.

## 0.1.0-dev.22 (unreleased)

- Let supporting Runtimes save the app preference after a successful launch
  from Steam or the command line.

## 0.1.0-dev.21 (unreleased)

- Remove canonical or other profiles by app name with a checked preview.
- Offer an available Runtime when the saved choice is missing on launch.

## 0.1.0-dev.15 (unreleased)

- Add, refresh, list and remove desktop menu entries for Library apps.
  `menu adopt --all` converts old Runtime launchers, keeping their names
  and icons. Uninstall includes menu removal in its confirmation.

## 0.1.0-dev.14 (unreleased)

- Steam artwork: `steam add` gives shortcuts an icon, logo, covers and a hero
  image rendered from the app's icon (PNG, WebP, adaptive and vector icons)
  and TV banner, with no text. `--no-artwork`, `--artwork KIND=FILE` and
  `steam artwork APP [--refresh]`. Leptron replaces or removes only the
  artwork files it made itself.
- The APK reader renders artwork (`--artwork FOLDER`), using the pinned
  `png`, `image-webp` and `tiny-skia` crates.

## 0.1.0-dev.13 (unreleased)

- `steam update` points an app's shortcuts at its Lepton Runtime, keeping
  their AppID, artwork and data; `steam list` shows shortcuts whose Runtime
  is gone, and `runtime use R --app APP` offers to update them.
- `steam add FILE` (an APK outside the Library) and `steam add --google-play`
  (needs Lepton Runtime interface 1.5 `gapps`).
- When Steam is running, Leptron asks you to exit it and waits; it never
  closes or starts Steam. `uninstall` says which shortcuts to remove.

## 0.1.0-dev.12 (unreleased)

- `runtime install FILE` works with a relative path (Deck test of dev.11).
- Completion offers `.tar.gz` bundles for `runtime install`, not APKs.

## 0.1.0-dev.11 (unreleased)

- Shell completion for bash, zsh and fish, installed by the installer
  (`leptron completion SHELL` prints it).
- `list` is a table; `info` explains one app in plain words. Plan digests and
  JSON appear only with `--json`.
- Commands that change something show their plan and ask in a terminal;
  `--yes` alone confirms. An unverified signature is explained and asked about.
- `run` chooses or asks for a Lepton Runtime when the app has none, and saves
  it. Runtimes can be named by their short version, such as `dev.41`.
- `steam add|remove|list` manage Steam shortcuts for Library apps.
- `profile remove PATH`, `reset APP --all` and `uninstall APP --delete-data`
  delete an app's older data outside its App Profile (Lepton Runtime
  interface 1.4). Uninstalling no longer stops at unused older data.
- Old command names print their replacement.

## 0.1.0-dev.5 (unreleased)

- Launch and apply Library revisions through Lepton Runtime interface 1.3.
  Manage per-app Runtime preferences and read-only or read-write Shared Folders.
- Inspect sessions and App Profiles, and preview checked Runtime maintenance,
  backups, restore and migration.
- Preview application uninstall, retaining User Data by default. Report
  retained profiles, allocated storage and standalone Runtime dependencies.

## 0.1.0-dev.4 (unreleased)

- List Library contents independently, including checked APK revisions,
  candidates, and historical Android installation receipts.
- Import and stage APK, APKM and XAPK files with explicit signature
  outcomes. Cancel, restore and repair checked file transactions and
  schedule reinstall without resetting User Data.
- Refresh missing display names and versions from stored APKs, including
  explicitly approved legacy fallback names.

## 0.1.0-dev.3 (unreleased)

- Show, create, select and disconnect an Android Library. Save both the path
  and Library identity, and detect disconnected and replaced storage.
- Inspect APK, APKM and XAPK files using the bundled native reader. Resolve
  display names and version strings from supported Android resources.

## 0.1.0-dev.2 (unreleased)

- `runtime describe` and `runtime verify` are now `runtime info` and
  `runtime check`. `info` shows the Lepton Runtime, Android System and ARM64
  Translator versions; `--verbose` adds the identity.
- `leptron version` and `leptron help [COMMAND]`. `--version` prints
  `Leptron VERSION (Lepton Runtime interface 1)`.
- Refusals and errors carry `title`, `message`, `data` and `actions`, in text
  and in JSON. Exit codes and reasons are unchanged, apart from `not-a-tool`,
  now `not-a-folder`.
- Wording: "Lepton Runtime" throughout; a test keeps retired terms out.
- `--purge` refuses a folder that overlaps Lepton's own `~/.local/share/lepton`.
- Finding Lepton Runtimes: `runtime list [--all]`; `runtime info|check R` by
  version, name, Steam tool ID or folder; `status` shows Steam's folder, the
  Runtimes and anything needing attention. Leptron looks in the standalone
  folder, Steam's folder, one extra folder and Steam's external registrations,
  and runs a Runtime's `lepton-runtime` only when its files are the user's
  alone. Older Runtimes without the interface are listed, never run.
- Lepton Runtime interface 1.1: `info` shows the Android release and the ARM64
  Translator's name and version (or source revision) when the Runtime reports
  them; 1.0 Runtimes keep working.
- `runtime available [--prereleases]` lists published Lepton Runtime
  releases. Leptron ships the Lepton release key; downloads are verified
  against the release's checksums and signature, an invalid signature is
  always refused, and an unsigned release needs confirmation.
- `runtime install VERSION|FILE`, `runtime update [R]` and `runtime use R
  --new-apps`: Runtimes are installed beside the existing ones by the
  bundle's own installer (`--runtime-only`), into Steam's folder when Steam
  is found, otherwise the standalone folder. `--reinstall` replaces only the
  same Runtime (tool ID, bundle, Android image and Base confirmed first),
  keeping its settings. Installing never changes the Runtime apps or new
  apps use. Kept `.previous-*` copies are listed as such and never run.

## 0.1.0-dev.1 (unreleased)

- First development build: `--version`, `status`, and `runtime describe` and
  `runtime verify` for a named Lepton tool, through `lepton-runtime`
  interface 1.
- Self-contained installer: install, atomic upgrade, rollback, uninstall and
  purge, without touching Lepton tools, Android Libraries, profiles or
  another program's `leptron` command.
