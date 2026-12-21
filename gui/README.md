# Leptron Launcher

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

## Manage applications

Applications opens first. The CLI supplies the selected Android Library,
application names, package IDs, stored versions and preferred runtimes.
If no Library is selected, use `leptron library use PATH` for an existing
Library or `leptron library create` for a new one, then Refresh.

Choose Import application and select one APK, APKM or XAPK. Review the
package ID, version code, signature status and Library before confirming.
Only choose Import unverified for files you trust. A failed signature
check blocks import. Android installs the stored app on first launch.

Import requires the built CLI with its native APK reader and the Library
identity in the installation preview. A bare source CLI lacks that reader.
Uninstall requires a compatible Runtime. It removes the application from
the Library and keeps its data. Review any menu and Steam effects before
confirming. Uninstall keeps the profile available under Saved data.

Select a compatible User or Steam Runtime and press Play. Selecting alone
does not change your profile or Steam configuration. The Runtime records
the preference after Android starts successfully. Closing the window leaves
the launcher running. The GUI checks for external sessions too. Stop requests
a graceful shutdown of the identified session. Running means the CLI cannot
safely offer Stop. Wait for the session to end before making changes.

Exit Steam before adding or removing its shortcut. Add to Steam uses the
selected Runtime and shows the account for review. Removal can affect
multiple accounts. Add to menu uses the saved application preference.
Refresh after changes made outside Leptron. Use the CLI for account selection
or repairs.

Update application accepts a local APK, APKM or XAPK. Check the package,
version and signing information before staging. Play starts the Android
installation workflow. Check the recorded Android result after launch.

The profile and backup selector shows allocated bytes when available.
Delete permanently removes just the reviewed data. Uninstalled apps can
still have a Saved data row, including when only a backup remains.

If the outcome is uncertain, wait for activity to finish and Refresh to
inspect the Library. Reopen Leptron before attempting another change.

## Manage runtimes

Choose Install runtime to fetch the release list. Select a version and
install location. Steam is offered when detected. Include prereleases reveals
additional choices. Download and review asks the native CLI to verify the
signed release and check the default destination. Installation uses the
normal private CLI download cache. Discovery uses a temporary cache.

Check the version, directory and Steam registration effect before choosing
Install. A newer version installs alongside existing runtimes. Remove
checks the selected installation and asks for separate confirmation.
Older runtimes without checked removal stay installed. Resolve any refusal
before starting another review.

Keep Leptron open during a change. If the outcome is unknown, wait for
any installer to finish, refresh the inventory and check Steam registration
before reopening Leptron. There is no automatic retry or recovery.

## Manage the CLI

Choose Check for updates for stable releases. Include prereleases requires
a new check. Update requests an authenticated preview. Roll back requests
a local preview of the retained version. The CLI owns eligibility, signing,
activation and recovery. Older inventory-only commands cannot make changes
through this GUI.

Review the versions and confirm or cancel. Each attempt needs a fresh plan.
Close is blocked during execution. There is no installer cancellation or
automatic retry. After success choose Restart Leptron or Close. Restart
replaces the Python process image with the same source frontend and arguments
and reads the active native CLI again. The source files remain unchanged.

For an unknown outcome wait for any installer to finish. Follow the trusted
standalone installer recovery instructions in INSTALL.md. Use Recheck
installation to read local status, verify the active version and restart
before considering another change. See docs/cli.md for the JSON contract.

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
