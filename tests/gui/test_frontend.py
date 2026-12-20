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
        self.assertEqual([w.nav.item(i).text() for i in range(w.nav.count())], ["Applications", "Runtimes", "Leptron"])
        self.assertEqual(w.pages.currentWidget(), w.apps)
        w.nav.setCurrentRow(1)
        self.assertEqual(w.pages.currentIndex(), 1)
        wait_until(w.refresh.isEnabled)
        self.assertIn("dev", w.version.text())
        self.assertEqual(len(w.runtimes.buttons), 2)
        self.assertIn("Duplicate", w.runtimes.grid.itemAtPosition(1, 0).widget().text())
        self.assertIn("Partial scan", w.status.text())
        self.assertIn("<b>Not usable</b>", w.runtimes.grid.itemAtPosition(3, 0).widget().text())
        self.script('print(\'{"status":"ok","runtimes":[{}],"notes":[],"steam":{}}\')')
        w.refresh.click()
        self.assertEqual(len(w.runtimes.buttons), 0)
        wait_until(w.refresh.isEnabled)
        self.assertIn("Discovery failed", w.status.text())
        self.assertIn("Incompatible", w.version.text())

    def test_runtime_release_choices(self):
        from leptron_gui.runtimes import InstallDialog
        release = dict(version="v1.0.0", signed=True, installed=True, size=42, prerelease=False)
        dialog = InstallDialog(None, [release, dict(release, version="v1.1.0", installed=False, signed=False),
                                     dict(release, version="v1.2.0-rc.1", installed=False, prerelease=True)], True)
        self.assertEqual(dialog.versions.count(), 2)
        self.assertFalse(dialog.review.isEnabled())
        dialog.versions.setCurrentIndex(1)
        self.assertFalse(dialog.review.isEnabled())
        dialog.preview.click()
        dialog.versions.setCurrentIndex(2)
        self.assertTrue(dialog.review.isEnabled())
        self.assertEqual(dialog.destination.currentData(), "steam")
        dialog.destination.setCurrentIndex(1)
        self.assertEqual(dialog.destination.currentData(), "standalone")
        self.assertEqual(dialog.destination.currentText(), "User")

    def test_runtime_refusals_and_preview_identity(self):
        w = self.window(ROOT / "bin/leptron")
        wait_until(w.refresh.isEnabled)
        page = w.runtimes
        row = dict(version="v1.0.0", root="/a", path="/a", place="standalone", tool_id="one")
        page.remove(row)
        self.assertIn("lacks checked", page.message.text())
        self.assertFalse(page.job.busy)
        page.row = row
        page.args = ["remove", "/a"]
        plan = dict(runtime="/a", version=row["version"], tool_id="one", registration=None,
                    blockers=["Still in use"])
        reply = dict(status="ok", state="planned", plan=plan, digest="a" * 64)
        page.phase = "prepare"
        page.received(reply, "")
        self.assertIn("Still in use", page.message.text())
        plan.update(runtime="/b", blockers=[])
        page.phase = "prepare"
        page.received(reply, "")
        self.assertIn("changed", page.message.text())
        self.assertFalse(page.job.busy)
        page.args = ["install", "v1.0.0", "--steam"]
        page.phase = "prepare"
        page.received(dict(reply, plan=dict(root="/a", tool_id="one", registration=None,
                                            trust="unsigned"), operation="install"), "")
        self.assertIn("changed", page.message.text())
        self.assertFalse(page.job.busy)

    def test_runtime_confirmation_and_uncertain_result(self):
        w = self.window(ROOT / "bin/leptron")
        wait_until(w.refresh.isEnabled)
        page = w.runtimes
        page.row = dict(version="v1.0.0", place="standalone", tool_id="one")
        page.args = ["remove", "/a"]
        page.phase = "prepare"
        plan = dict(runtime="/a", version="v1.0.0", tool_id="one", registration=None, blockers=[])
        QTimer.singleShot(0, lambda: self.app.activeModalWidget().reject())
        page.received(dict(status="ok", state="planned", plan=plan, digest="a" * 64), "")
        self.assertIn("Cancelled", page.message.text())
        self.assertFalse(page.job.busy)
        page.phase = "execute"
        w.management.controls()
        self.assertFalse(w.close())
        self.assertFalse(w.refresh.isEnabled())
        self.assertFalse(page.install.isEnabled())
        w.management.start("check")
        self.assertFalse(w.management.job.busy)
        page.job.digest = "a" * 64
        page.received(dict(status="ok", state="removed", digest="b" * 64, path="/a"), "")
        self.assertTrue(page.uncertain)
        self.assertTrue(w.refresh.isEnabled())
        w.refresh.click()
        wait_until(w.refresh.isEnabled)
        self.assertFalse(page.install.isEnabled())
        self.assertFalse(page.job.busy)
        self.assertIn("Outcome unknown", page.message.text())

    def catalogue(self):
        w = self.window(ROOT / "bin/leptron")
        wait_until(w.refresh.isEnabled)
        page = w.apps
        self.assertFalse(page.add.isEnabled())
        self.assertIn("Library", page.library.text())
        page.clear()
        row = dict(name="Example", package="org.example.game", state="ready",
                   stored=dict(revision="one", version_name="1.0"))
        page.inventory(dict(library=dict(id="lib", path="/library", state="ready"), apps=[row]), "")
        w.settled()
        return page

    def test_application_details_and_changed_library(self):
        page = self.catalogue()
        self.assertTrue(page.remove.isEnabled())
        self.assertIn("org.example.game", page.description.text())
        self.assertIn("1.0", page.description.text())
        page.phase = "preview"
        page.args = ["install", "/game.apk"]
        page.received(dict(status="ok", state="would-install", package="org.example.game",
                           plan="a" * 64, signature_verification="verified", version_code=1,
                           library=dict(id="different", path="/library")), "")
        self.assertIn("changed", page.message.text())
        self.assertFalse(page.job.busy)
        page.clear()
        page.inventory(dict(library=dict(id="lib", path="/library", state="ready"),
                            apps=[dict(package="org.example.game", state="damaged", message="Bad APK")]), "")
        page.host.settled()
        self.assertFalse(page.remove.isEnabled())
        self.assertIn("Bad APK", page.description.text())

    def test_import_signature_consent_and_execution_lock(self):
        from unittest.mock import patch
        page = self.catalogue()
        path = "/tmp/my game.apk"
        with patch.object(page.job, "start") as start:
            page.preview(["install", path])
            start.assert_called_once_with(app_args=["install", path, "--dry-run"])
            reply = dict(status="ok", package="org.example.game", state="would-install", plan="a"*64,
                         signature_verification="unverified", version_code=1,
                         library=dict(id="lib", path="/library"))
            QTimer.singleShot(0, lambda: self.app.activeModalWidget().defaultButton().click())
            page.received(reply, "")
            self.assertEqual(start.call_count, 1)
            self.assertIn("Cancelled", page.message.text())
            page.preview(["install", path])

            def consent():
                box = self.app.activeModalWidget()
                next((b for b in box.buttons() if b.text() == "Import unverified"), box.defaultButton()).click()

            QTimer.singleShot(0, consent)
            page.received(reply, "")
            start.assert_called_with(app_args=["install", path, "--accept-unverified", "--yes", "--expect",
                                               reply["plan"]], digest=reply["plan"])
            self.assertFalse(page.host.close())
            self.assertFalse(page.host.refresh.isEnabled())
            self.assertFalse(page.host.runtimes.install.isEnabled())
            page.host.management.start("check")
            self.assertFalse(page.host.management.job.busy)
            page.received(None, "Lost response")
            self.assertTrue(page.uncertain)
            self.assertFalse(page.add.isEnabled())
            self.assertTrue(page.host.refresh.isEnabled())
            self.assertEqual(start.call_count, 3)

    def test_uninstall_only_reviews_current_keep_data_plan(self):
        from unittest.mock import patch
        page = self.catalogue()
        package = page.row["package"]
        plan = dict(library="/library", id="lib", package=package, revision=dict(revision="one"))
        with patch.object(page.job, "start") as start:
            for action, revision in (("uninstall-delete", "one"), ("uninstall", "two")):
                page.remove.click()
                start.assert_called_with(app_args=["uninstall", package, "--keep-data", "--dry-run"])
                plan.update(action=action, revision=dict(revision=revision))
                page.received(dict(status="ok", package=package, state="planned", plan=plan,
                                   other_data=[], summary=[], digest="a"*64), "")
                self.assertIn("changed", page.message.text())
            self.assertEqual(start.call_count, 2)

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


    def managed(self, scenario="success"):
        self.log = Path(self.home.name) / "calls"
        self.log.unlink(missing_ok=True)
        self.script(f"scenario = {scenario!r}\n" + """
args = sys.argv[1:]
with open(os.path.join(os.environ['HOME'], 'calls'), 'a') as log:
    print(json.dumps(args), file=log)
def emit(code=0, **fields):
    print(json.dumps(dict({'status': 'ok'}, **fields)))
    sys.exit(code)
if args[0] == 'runtime':
    emit(steam={}, notes=[], runtimes=[])
if args[0] == 'version':
    emit(product='leptron', version='2.0')
assert args[0] == 'self' and args[-1] == '--json'
op = args[1]
pre = '--prereleases' in args
if op in ('status', 'check'):
    if scenario == 'legacy':
        emit(product='leptron', managed=True, running_version='2.0', active_version='2.0',
             previous_version='1.0', rollback_available=True)
    emit(product='leptron', managed=True, running_version='2.0', active_version='2.0',
         previous_version='1.0', rollback_available=scenario != 'revoked',
         rollback_reason='signature-invalid' if scenario == 'revoked' else None,
         recovery_required=scenario == 'pending', comparison='update-available',
         latest_version='3.0', prereleases=pre)
target = '3.0' if op == 'update' else '1.0'
if '--dry-run' in args:
    emit(operation=op, state='planned', recovery_required=False, restart_required=False,
         digest='x' if scenario == 'invalid' else 'a'*64,
         plan=dict(operation=op, target='4.0' if scenario == 'changed' else target,
                   installation={'current':'2.0'}, selection={'prereleases':pre}, authentication='verified'))
assert args[-4:] == ['--yes', '--expect', 'a'*64, '--json']
if scenario == 'missing':
    sys.exit(1)
if scenario == 'slow':
    time.sleep(0.4)
if scenario in ('plan-changed', 'busy', 'activation-failed', 'outcome-unknown', 'refused'):
    code = 1 if scenario in ('activation-failed','outcome-unknown') else 3
    emit(code, status='error' if code == 1 else 'busy' if scenario == 'busy' else 'refused',
         operation=op, reason=scenario, message='diagnostic', recovery_required=None if
         scenario in ('outcome-unknown','busy') else False)
emit(operation=op, digest='a'*64, active_version=target, previous_version='2.0',
     state='installed' if op == 'update' else 'rolled-back', recovery_required=False,
     restart_required=scenario != 'inconsistent')
""")
        window = self.window()
        wait_until(window.refresh.isEnabled)
        window.nav.setCurrentRow(2)
        page = window.management
        page.confirm = lambda *args: True
        return page

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_local_refresh_and_prerelease_consent(self):
        page = self.managed()
        page.host.refresh.click()
        wait_until(page.host.refresh.isEnabled)
        self.assertFalse(page.prereleases.isChecked())
        self.assertFalse(page.install.isEnabled())
        self.assertFalse(any('check' in args for args in self.calls()))
        page.check.click()
        wait_until(page.install.isEnabled)
        page.prereleases.click()
        self.assertFalse(page.install.isEnabled())
        page.check.click()
        wait_until(page.install.isEnabled)
        page.install.click()
        wait_until(lambda: page.locked)
        self.assertEqual(self.calls()[-3:], [
            ['self', 'check', '--prereleases', '--json'],
            ['self', 'update', '--prereleases', '--dry-run', '--json'],
            ['self', 'update', '--prereleases', '--yes', '--expect', 'a'*64, '--json']])
        self.assertTrue(page.restart.isVisible())
        self.assertTrue(page.quit.isVisible())
        self.assertFalse(any(w.isEnabled() for w in (page.check, page.install, page.rollback, page.host.refresh)))

    def test_cancel_then_fresh_rollback(self):
        page = self.managed()
        prompts = []
        page.confirm = lambda *args: prompts.append(args)
        page.rollback.click()
        wait_until(page.rollback.isEnabled)
        self.assertEqual(prompts, [('rollback', '2.0', '1.0', 'verified')])
        self.assertFalse(any('--yes' in args for args in self.calls()))
        page.confirm = lambda *args: True
        page.rollback.click()
        wait_until(lambda: page.locked)
        self.assertEqual(self.calls()[-2:], [
            ['self', 'rollback', '--dry-run', '--json'],
            ['self', 'rollback', '--yes', '--expect', 'a'*64, '--json']])
        self.assertIn("Rollback complete", page.available.text())

    def test_changed_or_invalid_preview(self):
        for scenario in ("invalid", "changed"):
            page = self.managed(scenario)
            page.confirm = lambda *_: self.fail("Must not confirm")
            page.rollback.click()
            wait_until(page.host.refresh.isEnabled)
            self.assertFalse(any('--yes' in args for args in self.calls()))
            page.host.close()

    def test_refusals_contention_and_activation_failure(self):
        for scenario, text in (("plan-changed", "plan changed"), ("busy", "Another installation"),
                               ("activation-failed", "restored"), ("refused", "refused")):
            page = self.managed(scenario)
            page.rollback.click()
            wait_until(page.host.refresh.isEnabled)
            self.assertIn(text, page.message.text())
            self.assertIn("diagnostic", page.detail)
            self.assertFalse(page.rollback.isEnabled())
            self.assertFalse(page.restart.isVisible())
            page.host.refresh.click()
            wait_until(page.rollback.isEnabled)
            self.assertEqual(sum('--yes' in args for args in self.calls()), 1)
            page.host.close()

    def test_uncertain_requires_local_review_and_restart(self):
        for scenario in ("missing", "outcome-unknown", "inconsistent"):
            page = self.managed(scenario)
            page.rollback.click()
            wait_until(lambda: page.locked)
            self.assertTrue(page.uncertain)
            self.assertFalse(page.restart.isVisible())
            self.assertFalse(page.rollback.isEnabled())
            page.recheck.click()
            wait_until(page.restart.isVisible)
            self.assertEqual(self.calls()[-1], ['self', 'status', '--json'])
            self.assertEqual(sum('--yes' in args for args in self.calls()), 1)
            self.assertFalse(page.rollback.isEnabled())
            page.host.close()

    def test_legacy_cli_keeps_inventory_read_only(self):
        page = self.managed("legacy")
        self.assertIn("Managed installation", page.version.text())
        self.assertIn("inventory only", page.message.text())
        self.assertFalse(page.rollback.isEnabled())
        self.assertFalse(page.install.isEnabled())

    def test_recovery_and_revoked_previous(self):
        page = self.managed("pending")
        self.assertFalse(page.check.isEnabled())
        self.assertFalse(page.rollback.isEnabled())
        self.assertIn("Recovery required", page.message.text())
        page.host.close()
        page = self.managed("revoked")
        self.assertFalse(page.rollback.isEnabled())
        self.assertIn("no longer authorised", page.previous.text())

    def test_close_during_activation(self):
        page = self.managed("slow")
        page.rollback.click()
        wait_until(lambda: page.phase == "execute")
        page.host.close()
        self.assertTrue(page.host.isVisible())
        self.assertFalse(page.job.timer.isActive())
        self.assertFalse(page.check.isEnabled())
        wait_until(page.restart.isVisible)
        page.quit.click()
        self.assertFalse(page.host.isVisible())


if __name__ == "__main__":
    unittest.main()
