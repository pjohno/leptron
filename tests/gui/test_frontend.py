# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Run separately with python3 -I tests/gui/test_frontend.py."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gui"))
from leptron_gui.client import Query
from leptron_gui.window import Window


def wait_until(done):
    loop = QEventLoop()
    timer = QTimer()
    timer.timeout.connect(lambda: loop.quit() if done() else None)
    timer.start(10)
    QTimer.singleShot(4000, loop.quit)
    if not done():
        loop.exec()
    if not done():
        raise AssertionError("GUI did not settle")


class Frontend(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.home.cleanup)
        original = dict(os.environ)
        cls.addClassCleanup(os.environ.update, original)
        cls.addClassCleanup(os.environ.clear)
        os.environ.clear()
        os.environ.update(HOME=cls.home.name, PATH=original["PATH"], QT_QPA_PLATFORM="offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.cli = Path(self.home.name) / "fake CLI ; $"
        self.cli.unlink(missing_ok=True)

    def script(self, body):
        self.cli.write_text("#!/usr/bin/env python3\nimport sys, os, time, json\n" + body)
        self.cli.chmod(0o700)

    def query(self, body, timeout=2000):
        self.script(body)
        job = Query(str(self.cli), "version", timeout=timeout)
        results = []
        job.completed.connect(lambda *args: results.append(args))
        job.start()
        job.start()
        wait_until(lambda: not job.busy)
        self.assertEqual(len(results), 1)
        return results[0]

    def window(self, path=None):
        window = Window(str(path or self.cli))
        self.addCleanup(window.close)
        window.show()
        return window

    def test_source_cli(self):
        w = self.window(ROOT / "bin/leptron")
        wait_until(w.refresh.isEnabled)
        self.assertIn((ROOT / "VERSION").read_text().strip(), w.version.text())
        self.assertIn("No installed runtimes", w.status.text())
        self.assertIn("Steam was not found", w.status.text())
        self.assertFalse((Path(self.home.name) / ".cache/leptron").exists())

    def test_navigation_refresh_and_status(self):
        inventory = dict(status="ok", steam={"state": "present"}, notes=[{"message": "Partial scan"}],
                         runtimes=[dict(path="/tmp/A", state="ready", place="steam", duplicate=True,
                                        version="0.5"), dict(path="/tmp/B", place="standalone",
                                                             state="attention", duplicate=False,
                                                             message="<b>Not usable</b>")])
        self.script(f"""
assert sys.stdin.read() == ""
assert os.path.isabs(os.environ["XDG_CACHE_HOME"])
if sys.argv[1:] == ["version", "--json"]:
    print(json.dumps(dict(status="ok", product="leptron", version="dev")))
else:
    assert sys.argv[1:] == ["runtime", "list", "--all", "--json"]
    print({json.dumps(inventory)!r})
""")
        w = self.window()
        self.assertFalse(w.refresh.isEnabled())
        self.assertIn("Loading", w.version.text())
        self.assertEqual(w.windowTitle(), "Leptron")
        self.assertEqual(w.nav.count(), 4)
        for i in (2, 3):
            self.assertFalse(w.nav.item(i).flags().value)
        w.nav.setCurrentRow(1)
        self.assertEqual(w.pages.currentIndex(), 1)
        wait_until(w.refresh.isEnabled)
        self.assertIn("dev", w.version.text())
        self.assertEqual(w.table.rowCount(), 2)
        self.assertIn("duplicate", w.table.item(0, 1).text())
        self.assertIn("Partial scan", w.status.text())
        w.table.setCurrentCell(1, 0)
        self.assertIn("<b>Not usable</b>", w.details.text())
        self.script('print(\'{"status":"ok","runtimes":[{}],"notes":[],"steam":{}}\')')
        w.refresh.click()
        self.assertEqual(w.table.rowCount(), 0)
        wait_until(w.refresh.isEnabled)
        self.assertIn("Discovery failed", w.status.text())
        self.assertIn("Incompatible", w.version.text())

    def test_missing_cli(self):
        w = self.window()
        wait_until(w.refresh.isEnabled)
        self.assertIn("unavailable", w.version.text())
        self.assertIn("unavailable", w.status.text())

    def test_bad_responses(self):
        for script, expected in [
            ('print("not JSON")', "Invalid JSON"),
            ('print("[]")', "JSON object"),
            ('print(json.dumps(dict(status="busy", message="Locked"))); sys.exit(3)', "Locked"),
            ('print("x" * 5000000)', "too large"),
            ('os._exit(1)', "exit 1"),
        ]:
            with self.subTest(script=script):
                self.assertIn(expected, self.query(script)[1])

    def test_timeout(self):
        self.assertIn("timed out", self.query("time.sleep(10)", 100)[1])

    def test_close_while_loading(self):
        self.script("time.sleep(10)")
        w = self.window()
        QTimer.singleShot(50, w.close)
        wait_until(lambda: not w.isVisible())
        self.assertFalse(any(q.busy for q in w.queries))


if __name__ == "__main__":
    unittest.main()
