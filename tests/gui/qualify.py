# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Drive the source window through two real exec restarts using a trusted test bundle."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


def drive(work):
    if (os.environ.get("LEPTRON_GUI_FIXTURE_HOME") != str(Path.home())
            or not os.environ.get("https_proxy", "").startswith("http://127.0.0.1:")
            or not (Path.home() / ".gui-test").is_file()):
        sys.exit("Only the isolated qualification harness may drive this test.")
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox
    sys.path.insert(0, str(ROOT / "gui"))
    from leptron_gui.window import Window

    app = QApplication([])
    app.setApplicationName("Leptron Launcher")
    window = Window(str(Path.home() / ".local/bin/leptron"))
    window.show()
    page = window.management
    assert window.pages.currentWidget() == window.apps
    window.nav.setCurrentRow(2)
    screen = window.screen()
    step = len(list(work.glob("stage-*.json")))
    assert step in (0, 1, 2)
    expected = ("1.0.0", "1.1.0", "1.0.0")[step]
    print("Source frontend", ROOT, "exec", step, app.platformName(), screen.availableGeometry(),
          screen.devicePixelRatio(), flush=True)
    ticks = 0
    action = "load"

    def save(name):
        assert window.width() <= screen.availableGeometry().width()
        assert window.height() <= screen.availableGeometry().height()
        assert window.grab().save(str(work / (name + ".png")))
        print(name, window.size(), page.version.text(), page.message.text(), flush=True)

    def poll():
        nonlocal ticks, action
        ticks += 1
        modal = app.activeModalWidget()
        if isinstance(modal, QMessageBox):
            assert expected in modal.text() and modal.defaultButton().text().replace("&", "") == "Cancel"
            modal.grab().save(str(work / f"confirm-{step}.png"))
            for button in modal.buttons():
                if modal.buttonRole(button) == QMessageBox.ButtonRole.AcceptRole:
                    button.click()
                    return
            raise AssertionError("Missing confirmation")
        if page.phase == "execute":
            assert not page.install.isEnabled() and not page.rollback.isEnabled()
            if action == "apply":
                window.close()
                assert window.isVisible()
                window.nav.setCurrentRow(1)
                assert window.pages.currentIndex() == 1
                window.nav.setCurrentRow(2)
                action = "running"
            return
        if page.phase:
            return
        if action == "load" and window.refresh.isEnabled():
            assert page.info and page.info["running_version"] == expected, page.detail
            assert not page.prereleases.isChecked()
            save(f"startup-{step}")
            (work / f"stage-{step}.json").write_text(json.dumps(page.info))
            if step == 2:
                app.quit()
            elif step == 0:
                action = "check"
                page.check.click()
            else:
                assert page.rollback.isEnabled()
                action = "apply"
                page.rollback.click()
        elif action == "check":
            assert page.install.isEnabled(), (page.message.text(), page.detail)
            save("available")
            action = "apply"
            page.install.click()
        elif action in ("apply", "running"):
            assert action == "running" and page.locked and not page.detail, (action, page.detail)
            assert page.restart.isVisible() and not page.check.isEnabled()
            save(f"success-{step}")
            print("Responsive timer ticks", ticks, flush=True)
            action = "restart"
            QTimer.singleShot(900, page.restart.click)

    def fail(*exc):
        sys.__excepthook__(*exc)
        os._exit(1)

    sys.excepthook = fail
    timer = QTimer()
    timer.timeout.connect(poll)
    timer.start(40)
    sys.exit(app.exec())


def qualify(bundle, work=None, image=None):
    spec = importlib.util.spec_from_file_location("fixture", bundle / "qualify.py")
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    fixture.BUNDLE = bundle

    class Integration(fixture.SelfLifecycle):
        def test_gui(self):
            env = {k: v for k, v in os.environ.items() if k in (
                "DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR",
                "QT_QPA_PLATFORM", "LANG", "XDG_CURRENT_DESKTOP", "QT_SCALE_FACTOR")}
            env.update(self.env)
            if image:
                for key in ("DBUS_SESSION_BUS_ADDRESS", "XDG_SESSION_TYPE", "QT_LINUX_ACCESSIBILITY_ALWAYS_ON"):
                    if key in os.environ:
                        env[key] = os.environ[key]
                env.pop("TMPDIR")
                subprocess.run([str(image)], env=env, check=True)
                return
            if work is None:
                subprocess.run([sys.executable, str(ROOT / "gui/leptron-gui"), "--cli", str(self.cli)],
                               env=env, check=True)
                return
            env["LEPTRON_GUI_FIXTURE_HOME"] = str(self.home)
            (self.home / ".gui-test").touch()
            subprocess.run([sys.executable, str(Path(__file__).resolve()), "--drive", str(work)],
                           env=env, check=True, timeout=150)
            self.assertTrue((work / "stage-2.json").exists())
            self.assertEqual(self.run_cli("status")["active_version"], fixture.BASE)

    suite = unittest.TestSuite([Integration("test_gui")])
    sys.exit(not unittest.TextTestRunner().run(suite).wasSuccessful())


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--manual-image":
        qualify(Path(sys.argv[2]).resolve(), image=Path(sys.argv[3]).resolve())
    if len(sys.argv) != 3:
        sys.exit("Usage: python3 -I tests/gui/qualify.py TRUSTED_BUNDLE NEW_SCREENSHOT_DIRECTORY")
    if sys.argv[1] == "--manual":
        qualify(Path(sys.argv[2]).resolve())
    output = Path(sys.argv[2]).resolve()
    if sys.argv[1] == "--drive":
        drive(output)
    else:
        output.mkdir(mode=0o700)
        qualify(Path(sys.argv[1]).resolve(), output)
