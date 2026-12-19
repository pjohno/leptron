# Leptron development GUI

From the standalone Leptron checkout, run the following with a graphical
session and PySide6 (Qt Widgets) available to Python.

```sh
python3 gui/leptron-gui
```

The default executable is `~/.local/bin/leptron`. To use another trusted
installation or the current checkout, supply the executable explicitly.

```sh
python3 gui/leptron-gui --cli ./bin/leptron
```

The Leptron view shows the invoked CLI version and path. Runtimes shows
discovery notes and all reported entries. Select a row for its path and
diagnostic. Refresh runs both queries again. Applications and Profiles are
disabled. No installer or menu changes are needed.

Compare the views with the same executable's `version --json` and
`runtime list --all --json`. The GUI redirects the CLI cache to temporary
storage. For an unavailable CLI check, pass a nonexistent path with
`--cli`. Both views should explain the failure and allow another refresh.

Run the separate offscreen GUI tests with `python3 -I tests/gui/test_frontend.py`.
The core suite remains independent of PySide6.
