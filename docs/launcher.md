# Leptron Launcher

Leptron Launcher is Leptron's desktop app. It does everything through the
installed `leptron` command, so the Launcher and the command line always agree.
It has three pages: **Applications**, **Runtimes** and **Leptron**.

<!-- Screenshot: the main window, Applications page -->

## Getting it

Download `Leptron-Launcher-VERSION-x86_64.AppImage` from
[GitHub Releases](https://github.com/pjohno/leptron/releases), make it
executable (in Dolphin: Properties > Permissions > **Is executable**) and run
it. It is a normal AppImage for x86_64 desktops with glibc 2.34 or newer, and
works without an AppImage manager.

Moving, replacing or deleting the AppImage changes nothing else: Steam and menu
shortcuts run the installed `leptron` command, never the AppImage. To update
the Launcher, download and run a newer AppImage.

[Gear Lever](https://gearlever.mijorus.it/) can place it, add a menu entry and
check for updates: use repository `pjohno/leptron` and the file pattern
`Leptron-Launcher-*-x86_64.AppImage`.

## First run

1. **Install Leptron.** If the `leptron` command isn't installed yet, the
   Launcher explains what it will do and offers **Install Leptron**. It
   installs the copy carried inside the AppImage, for your user only. Your
   Android Library, Lepton Runtimes, App Profiles and Steam aren't changed.
2. **Android Library.** Choose **Select an existing Android Library…** or
   **Create a new Android Library…**. The Library is the folder that holds your
   apps and their data. It needs a Linux filesystem such as ext4 (how SteamOS
   formats SD cards).

<!-- Screenshot: first run, Install Leptron -->
<!-- Screenshot: first run, Android Library choice -->

## Applications

The list shows the apps in the Library, their versions and their Runtimes.

- **Import application**: choose an APK, APKM or XAPK (also offered as a
  `.zip` by some download sites). Check the package ID,
  version, signature and Library, then confirm. A failed signature check blocks
  the import. Only use **Import unverified** for files you trust. Android
  installs the app the first time it starts.
- **▶ Play**: select a Runtime, then Play. Any installed Runtime can be
  chosen, as in Steam. One marked **needs migration** asks to migrate the app's
  data when the app starts, and you can still say no. Choosing a Runtime
  saves it for the app straight away. **Stop** asks the running
  app to close cleanly. Runtimes with Google apps are marked **Google apps**.
  Once an app has data, Runtimes of the other kind are shown as **other
  Google apps** (or **other type**, for standard and Android TV) and can't be
  chosen: delete the app's App Profile first to
  switch.
- **Sign in to Google**: shown when the selected Runtime has Google apps.
  Android installs the app and opens the Play Store, where you sign in. The
  sign-in is kept with this app's data; each app signs in separately. Press
  **Stop** when you have finished, then **▶ Play**. If Google says the device
  is not certified, Leptron shows the device ID to register.
- **Share Music, Pictures and Videos (read-only)**: the app sees these
  folders, but can't change them. This applies the next time the app starts,
  from the Launcher or from Steam.
- **Hardware video decoding (experimental)**: decodes video on the GPU for
  apps that play it through Android.
- **Controller hotplug (experimental)**: connect and disconnect controllers
  while the app runs. Android can then read all of the computer's input
  devices, including the keyboard, so leave it off unless you need it.

  Both apply the next time the app starts, from the Launcher or from Steam,
  with a Runtime with interface 1.13 or later. A Steam launch option for the
  same setting wins. Android TV Runtimes turn both on until you turn them off
  here, except controller hotplug when your user account can read the keyboard
  directly. The switches show what the selected Runtime does.
- **Add to Steam** / **Remove from Steam**: exit Steam first. Adding uses the
  selected Runtime and shows the Steam account for you to check. Removing can
  affect several accounts, and keeps the app's data.
- **Add to menu** / **Remove from menu**: a desktop menu entry for the app.
- **Update application**: choose a newer APK, APKM, XAPK or `.zip`. Check the version
  and signer, then confirm. Android installs the update at the next Play.
- **Uninstall**: removes the app from the Library. Its data is kept under
  **Saved data**.
- **Saved data**: each App Profile and backup, with its size. **Delete…**
  permanently removes only the data you reviewed. For a backup,
  **Restore…** puts the app's data back as it was in that backup, after a
  confirmation; the data it replaces is kept as a new backup.
- **Search for old data**: looks for data that older launches left outside
  the Library (an older Steam shortcut, or `leptron run` before v0.5.0), so you
  can delete it. It checks every app, so it can take a while.

<!-- Screenshot: Applications page with an app selected -->

Use **Refresh** after changes made outside the Launcher. If a change's outcome
is uncertain, wait for any activity to finish, then Refresh.

## Runtimes

Lists the installed Lepton Runtimes, their versions and where they are.
Android TV Runtimes are marked **(Android TV)**. Hover
over a version to see its folder.

- **Download official runtimes**: fetches the list of releases (**Include prereleases**
  shows more). Choose the type (**Standard**, or **Android TV** for TV apps such
  as those made for a remote control), a version and an install location; **Steam** is offered
  when Steam is installed. **Download and review** downloads the release and
  checks its signature; check the version, folder and Steam registration, then
  choose **Install**. A new version installs beside the existing ones.
- **Install runtime from file**: choose a bundle you built or downloaded
  (`NAME.tar.gz`, with `NAME.install.sh` and `NAME.tar.gz.sha256` beside it)
  and an install location. Leptron checks the bundle before installing it.
  A bundle without a signature (for example one you built yourself) only
  installs after you choose **Install anyway**; a bad signature is always
  refused.
- **Remove**: checks the selected Runtime and shows what it affects before
  you confirm. Apps and Steam shortcuts that use it are named and left as
  they are: an app asks for another Runtime when it next starts, and a
  shortcut needs another chosen. The choice for new apps moves to another
  Runtime. App data is always kept. (With Runtimes before interface 1.11,
  apps and shortcuts are moved first and Steam must be closed.)

Restart Steam after installing or removing a Runtime, so it sees the change.

<!-- Screenshot: Download official runtimes dialog -->

## Leptron

Shows the versions of the Launcher and of the installed `leptron` command.

- **Check for updates**, then **Update**: shows the new version for you to
  confirm. **Include prereleases** needs a fresh check.
- **Roll back**: returns to the previous version kept on this computer.
- **Install the matching CLI**: installs the `leptron` command carried in this
  Launcher, if it differs from the installed one. When the carried one is
  newer, Leptron Launcher also asks at start-up: **Update** installs it and
  restarts the Launcher; **Not now** doesn't ask again for that version. The
  previous CLI is kept, so **Roll back** returns to it.
- **Recheck installation**: reads the installation again after an interrupted
  change.

If the `leptron` command (`~/.local/bin/leptron`) is missing, Leptron Launcher
asks at start-up whether to put it back. Removing an older Lepton Runtime
(v0.4.3 or earlier) outside Leptron can remove it; removing one with Leptron
puts it back by itself. The menu and Steam shortcuts don't need it.

After an update, a rollback or installing the matching CLI, Leptron Launcher
restarts by itself to use the new command. If it cannot, choose **Restart
Leptron Launcher**. If an update was interrupted, see [INSTALL.md](../INSTALL.md) for recovery.
