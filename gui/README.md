# Leptron Launcher: development

Leptron Launcher is the desktop interface for the Leptron CLI. Users get it as
`Leptron-Launcher-VERSION-x86_64.AppImage`; see the
[AppImage build and test procedure](appimage/README.md).

From a standalone checkout with PySide6 Qt Widgets available to Python, run

```sh
python3 gui/leptron-gui
```

The default CLI is the managed installation, else the trusted command at
`~/.local/bin/leptron`. Use `--cli ./bin/leptron` for the unmanaged source CLI. Keep the managed link
path when testing activation so a restart follows the new version. Hover
over the CLI version to see its path. The frontend is the development
source checkout and has no separate release version.

Startup and Refresh read only local information. Runtimes shows discovery
notes, versions and installed locations. Hover over a version for its path.

What the Launcher does for users, page by page, is in
[docs/launcher.md](../docs/launcher.md).

## Isolated qualification

Run `python3 -I tests/gui/test_frontend.py` for the offscreen GUI tests.
The core suite stays independent of PySide6.

Prepare a trusted portable test bundle following docs/cli.md on a build
machine. Copy it to a private test directory. Run the following from the
checkout with the bundle path substituted.

```sh
python3 -I tests/gui/qualify.py --manual /path/to/bundle
```

The harness creates a temporary home, bootstraps a test installation and
serves signed fixtures over loopback HTTPS. It runs the normal source launcher.
Leave the terminal open through restarts. Open Leptron after each start.
Check for updates, preview 1.1.0,
cancel once, then confirm a fresh preview. Restart and verify CLI 1.1.0.
Roll back, restart and verify CLI 1.0.0. Include prereleases and check again
to see 1.2.0-rc.1. Close the window to discard the temporary installation.
Never run the fixture installers directly in a real home.

For an automated run pass the bundle and a new screenshot directory instead.

```sh
python3 -I tests/gui/qualify.py /path/to/bundle /path/to/new-results
```

This runs the same Window class with a Qt timer driving the buttons, checks
navigation and close protection, and re-executes the driver twice. The
output includes window captures and local test status JSON. The portable
fixture needs Python, OpenSSH, the OpenSSL command and standard shell tools.
