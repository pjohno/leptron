# Set up a Steam Deck with Leptron

This guide sets up Android games on a Steam Deck using Leptron Launcher, with
no terminal. You do it once, in Desktop Mode; afterwards you play from Gaming
Mode. For what each button does, see [launcher.md](launcher.md).

**You need:** a Steam Deck signed in to Steam, an internet connection, a few
GiB free, and the Android games you want to play as `.apk`, `.apkm` or
`.xapk` files. A download that arrives as a `.zip` holding the game's APKs
works too.

<!-- Video: the whole setup, start to finish -->

## 1. Get Leptron Launcher

1. Switch to **Desktop Mode** (Steam button > Power > Switch to Desktop).
2. Open [Leptron's releases](https://github.com/pjohno/leptron/releases) and
   download `Leptron-Launcher-VERSION-x86_64.AppImage`.
3. In Dolphin, open **Downloads**, right-click the AppImage > Properties >
   Permissions, tick **Is executable**, and click OK.
4. Double-click the AppImage to start it.

<!-- Screenshot: Dolphin Properties, Is executable -->

## 2. First run

1. Choose **Install Leptron**. It installs Leptron for your user only.
2. Choose where your games live: **Create a new Android Library…** (the
   default is `~/Android_Library`), or **Select an existing Android Library…**.
   An SD card formatted by SteamOS works; pick a folder on it, not the card's
   top folder.

<!-- Screenshot: Install Leptron -->
<!-- Screenshot: Android Library choice -->

## 3. Install a Lepton Runtime

The Lepton Runtime is the Steam compatibility tool that runs Android.

1. Open the **Runtimes** page and choose **Download official runtimes**.
2. Pick the newest version, and **Steam** as the location.
3. Choose **Download and review**, check what it shows, then **Install**.

<!-- Screenshot: Download official runtimes -->

## 4. Add a game

1. Open **Applications** and choose **Import application**.
2. Pick the game's file, check its name and version, and confirm.
3. Select the game and its Runtime, then press **▶ Play** to try it in a
   window. The first start installs the game into Android and takes longer.

<!-- Screenshot: Import application -->

## 5. Add it to Steam

1. **Exit Steam** (Steam menu > Exit). Leptron never closes Steam for you.
2. Select the game and choose **Add to Steam**. Check the Steam account and
   confirm.
3. Start Steam again. The game is under **Non-Steam games**, with its Lepton
   Runtime already selected.
4. Switch back to Gaming Mode. Before you start the game, turn on
   **Touchscreen Native Support** in its controller layout: Controller
   Settings > Edit Layout > Action Sets > Default > Add Always On Command >
   System > Touchscreen Native Support. Without it, touching the screen
   doesn't reach Android. The Deck's controls work as a gamepad.
5. Play.

![Always On Command set to Touchscreen Native Support](images/steam-deck-touchscreen-native-support.jpg)

<!-- Screenshot: Add to Steam confirmation -->
<!-- Screenshot: the game in Gaming Mode -->

Save inside the game before pressing **Stop** in Steam: Lepton gives the game
a few seconds to save, but can't make it save.

## Later

- **Update a game:** Applications > **Update application**, and pick the newer
  file. Saves are kept; the update is installed at the next start.
- **Update Leptron:** Leptron > **Check for updates**. To update the Launcher
  itself, download a newer AppImage.
- **New Runtime versions:** Runtimes > **Download official runtimes**. Each game keeps its
  own Runtime until you change it.
- **Remove a game:** Applications > **Uninstall** keeps its saves under
  **Saved data**, where **Delete…** removes them for good.

## Choosing a game's Runtime

Each game keeps the Runtime it was set up with, so installing a newer Runtime
never changes what your games run on. To try another one, select it next to
the game and press **▶ Play**. If the game's data needs moving to the new
Runtime, Leptron asks first and keeps a backup; you can still say no. Once a
game has data, Runtimes with Google apps and Runtimes without them can't be
swapped. In Steam, choose the Lepton version under the game's
**Properties > Compatibility**, as you would for Proton.

## Google Play (Runtimes with Google apps)

Official Runtimes have no Google apps. With a Runtime that has them (you build
it yourself), select the game and that Runtime, then choose **Sign in to
Google**: each game signs in separately. You can also import the Play Store's
own APK as an app, run it with that Runtime, and install and play games from
inside it. Lepton x86_64's
[GAPPS.md](https://github.com/pjohno/lepton-x86_64/blob/main/GAPPS.md#the-play-store-as-a-library-app)
explains both.

The **Google Play (Lepton)** shortcut that Lepton v0.4 added no longer starts.
`leptron steam remove --google-play` removes it, and
`leptron profile remove-google-play` deletes its data after showing you what
goes.

## Starting again from a clean slate

To remove everything Leptron and Lepton set up, use these steps in Konsole.
Every removal shows what it would delete and asks first; add `--dry-run` to
only look. Exit Steam first (Steam menu > Exit), and make sure no game is
running.

1. Remove the Steam shortcuts: `leptron steam remove APP` for each app (see
   `leptron steam list`), and `leptron steam remove --google-play` for an old
   **Google Play (Lepton)** shortcut.
2. Uninstall each app with its data: `leptron uninstall APP --delete-data`.
   Then remove kept App Profiles with `leptron profile clean`, and the old
   Google Play shortcut's data with `leptron profile remove-google-play`.
3. Remove the empty Library: `leptron library remove`.
4. Remove each Lepton Runtime: `leptron runtime remove R`, or **Remove** on
   the Runtimes page. A Runtime too old to remove itself is removed by a newer
   one. Start Steam again afterwards.

Leptron never deletes data you didn't confirm, and says what it kept.

## Problems

Problems with the Runtime itself, such as graphics, touch or game data, are
covered in Lepton x86_64's
[installation guide](https://github.com/pjohno/lepton-x86_64/blob/main/INSTALL-STEAM-DECK.md#troubleshooting).
