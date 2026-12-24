<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="extra/artwork/leptron-wordmark-dark.svg">
    <img src="extra/artwork/leptron-wordmark-light.svg" alt="Leptron" width="360">
  </picture>
</h1>

**Install, play and manage Android apps on Linux and the Steam Deck.**

Leptron manages Android apps for
[Lepton x86_64](https://github.com/pjohno/lepton-x86_64), the Steam
compatibility tool that runs them. It keeps your apps in an Android Library,
installs and updates Lepton Runtimes, and adds apps to Steam and the desktop
menu. It comes as a desktop app, **Leptron Launcher**, and as a command-line
tool, `leptron`.

> **Independent community project, early release.** Not affiliated with,
> supported by, or endorsed by Valve. You provide the apps.
>
> **AI assistance.** AI tools have been used to aid development; the author
> maintains responsibility for the code.

## Install

Download from [GitHub Releases](https://github.com/pjohno/leptron/releases).

**Leptron Launcher** (desktop app). Download
`Leptron-Launcher-VERSION-x86_64.AppImage`, make it executable and run it. On
first run it offers to install the command-line tool for you.

```sh
chmod +x Leptron-Launcher-VERSION-x86_64.AppImage
./Leptron-Launcher-VERSION-x86_64.AppImage
```

**Command-line tool only.** Download `leptron-VERSION.tar.gz` and
`leptron-VERSION.install.sh` into the same folder, then:

```sh
sh leptron-VERSION.install.sh
```

Both need x86_64 Linux with Python 3.9 or newer (SteamOS has it). Nothing is
installed system-wide and no root access is needed. Library apps need Lepton
Runtime 0.5.0 or later, which Leptron downloads from Lepton's GitHub releases.
Releases are signed: see [INSTALL.md](INSTALL.md) to verify a download.

## Common commands

```sh
leptron runtime install 0.5.0     # install a Lepton Runtime
leptron library create            # create an Android Library (or: library use PATH)
leptron install GAME.apk          # add an APK, APKM, XAPK or ZIP to the Library
leptron list                      # the apps in the Library
leptron run com.example.game      # play, without Steam
leptron steam add com.example.game   # add to Steam (exit Steam first)
leptron update GAME-v2.apk        # stage an app update
leptron self update               # update Leptron itself
leptron help                      # every command
```

## Documentation

| Guide | For |
| --- | --- |
| [docs/steam-deck.md](docs/steam-deck.md) | Setting up a Steam Deck with Leptron Launcher, step by step |
| [docs/launcher.md](docs/launcher.md) | What Leptron Launcher does, page by page |
| [docs/cli.md](docs/cli.md) | Every command, its results and JSON output |
| [INSTALL.md](INSTALL.md) | Installation details, upgrades, rollback, recovery, uninstalling, building |
| [gui/README.md](gui/README.md), [docs/layout.md](docs/layout.md), [docs/runtime-interface.md](docs/runtime-interface.md), [docs/library-format.md](docs/library-format.md) | Developers: the Launcher's source, installed files, how Leptron calls Lepton, the Library format |

## Licence

MIT, see [LICENSE](LICENSE). Files derived from other projects keep their
original notices: see [PROVENANCE.md](PROVENANCE.md). Leptron Launcher
bundles third-party components under their own licences: see
[gui/appimage/NOTICES.md](gui/appimage/NOTICES.md).
