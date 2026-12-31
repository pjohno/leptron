# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Run separately with python3 -I tests/gui/test_frontend.py."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import unittest.mock

from PySide6.QtCore import QEventLoop, Qt, QTimer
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
        # A changed CLI restarts the Launcher by itself (os.execv): never in tests.
        from unittest.mock import patch
        cls.relaunch = patch("leptron_gui.management.Management.relaunch")
        cls.relaunch.start()
        cls.addClassCleanup(cls.relaunch.stop)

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
assert "XDG_CACHE_HOME" not in os.environ, "the person's own cache is used"
if sys.argv[1:] == ["version", "--json"]:
    print(json.dumps(dict(status="ok", product="leptron", version="dev")))
else:
    assert sys.argv[1:] == ["runtime", "list", "--all", "--json"]
    print({json.dumps(inventory)!r})
""")
        w = self.window()
        self.assertFalse(w.refresh.isEnabled())
        self.assertIn("Loading", w.version.text())
        self.assertEqual(w.windowTitle(), "Leptron Launcher")
        self.assertEqual([w.nav.item(i).text() for i in range(w.nav.count())], ["Applications", "Runtimes", "Leptron"])
        self.assertEqual(w.pages.currentWidget(), w.home)
        self.assertEqual(w.home.currentWidget(), w.loading)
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
        # Refresh keeps the current page. An unreadable Library report keeps Applications.
        self.assertEqual(w.home.currentWidget(), w.apps)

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

    def test_android_tv_releases_have_their_own_type(self):
        from leptron_gui.runtimes import InstallDialog
        release = dict(version="v1.0.0", signed=True, installed=True, size=42, prerelease=False)
        tv = dict(release, version="tv-v1.0.0", installed=False)
        dialog = InstallDialog(None, [release], True, [tv])
        self.assertFalse(dialog.review.isEnabled())
        dialog.kind.setCurrentIndex(1)
        self.assertEqual(dialog.versions.currentText(), "v1.0.0")
        self.assertEqual(dialog.versions.currentData()["version"], "tv-v1.0.0")
        self.assertTrue(dialog.review.isEnabled())
        dialog = InstallDialog(None, [release], True, [])
        dialog.kind.setCurrentIndex(1)
        self.assertIn("No Android TV releases", dialog.note.text())
        self.assertFalse(dialog.review.isEnabled())
        # An older CLI lists no Android TV releases: no type to choose.
        self.assertIsNone(InstallDialog(None, [release], True).kind.parent())

    def test_an_android_tv_install_is_confirmed_by_its_own_name(self):
        from PySide6.QtWidgets import QMessageBox
        w = self.window(ROOT / "bin/leptron")
        wait_until(w.refresh.isEnabled)
        page = w.runtimes
        page.args, page.phase = ["install", "tv-v1.0.0", "--standalone"], "prepare"
        plan = dict(root="/a", tool_id="tv", registration=None, trust="signed", reinstall=False, image_id="i",
                    base_id="b", hashes=dict(a="a" * 64, b="b" * 64), source="tv-v1.0.0", layout="standalone",
                    release=dict(version="tv-v1.0.0"), bundle_id="v1.0.0")
        shown = []
        with unittest.mock.patch.object(QMessageBox, "exec", lambda box: shown.append(box.text())):
            page.received(dict(status="ok", state="planned", operation="install", plan=plan, digest="a" * 64), "")
        self.assertEqual(shown, ["Install runtime v1.0.0 (Android TV) (User)?"])
        self.assertIn("Cancelled", page.message.text())

    def test_runtime_refusals_and_preview_identity(self):
        w = self.window(ROOT / "bin/leptron")
        wait_until(w.refresh.isEnabled)
        page = w.runtimes
        row = dict(version="v1.0.0", root="/a", path="/a", place="standalone", tool_id="one")
        page.rows = [row]
        page.remove(row)
        self.assertIn("too old to remove itself", page.message.text())
        self.assertFalse(page.job.busy)
        # A newer installed Runtime can remove it for it (decision 228).
        newer = dict(row, root="/n", path="/n", tool_id="two", state="ready",
                     describe={"capabilities": ["runtime-dependencies", "runtime-remove-other"]})
        page.rows = [row, newer]
        with unittest.mock.patch.object(page, "run") as run:
            page.remove(row)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[:2], ("prepare", ["remove", "/a"]))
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
        shown = []

        def answer():
            box = self.app.activeModalWidget()
            shown.append(box.informativeText())
            box.reject()

        QTimer.singleShot(0, answer)
        summary = ["Remove Lepton Runtime 1.0.0 (1.0 GB).", "Apps that will use Runtime 2.0.0 instead: Game.",
                   "App data is kept."]
        page.received(dict(status="ok", state="planned", plan=plan, digest="a" * 64, summary=summary), "")
        self.assertIn("Apps that will use Runtime 2.0.0 instead: Game.", shown[0])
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

    def test_runtime_from_file_asks_before_unsigned_and_reports(self):
        from unittest.mock import patch
        from leptron_gui import runtimes
        w = self.window(ROOT / "bin/leptron")
        wait_until(w.refresh.isEnabled)
        page = w.runtimes
        self.assertEqual(page.install.text(), "Download official runtimes")
        self.assertEqual(page.from_file.text(), "Install runtime from file")
        page.operations = ["install-signed", "remove-registered"]
        page.steam = False
        w.management.controls()
        self.assertTrue(page.from_file.isEnabled())
        bundle = "/tmp/lepton-x86_64-v0.5.0-dev.61.tar.gz"
        with patch.object(runtimes.QFileDialog, "getOpenFileName", return_value=(bundle, "")), \
                patch.object(runtimes.FileDialog, "exec", return_value=1), \
                patch.object(page.job, "start") as start:
            page.choose_file()
            start.assert_called_once_with(runtime_args=["install", bundle, "--standalone"], digest=None)
            self.assertEqual(page.phase, "file")
            self.assertIn("This could take several minutes.", page.message.text())
            self.assertFalse(page.from_file.isEnabled())
            unsigned = dict(status="confirmation-required", reason="unsigned", message="Not signed")
            QTimer.singleShot(0, lambda: self.app.activeModalWidget().defaultButton().click())
            page.received(unsigned, "")
            self.assertEqual(start.call_count, 1)
            self.assertIn("Cancelled", page.message.text())
            page.choose_file()

            def consent():
                box = self.app.activeModalWidget()
                next(b for b in box.buttons() if b.text() == "Install anyway").click()

            QTimer.singleShot(0, consent)
            page.received(unsigned, "")
            start.assert_called_with(runtime_args=["install", bundle, "--standalone", "--accept-unsigned"],
                                     digest=None)
            # Already accepted: a second confirmation request is not asked again.
            page.received(unsigned, "")
            self.assertIn("Not signed", page.message.text())
            page.phase, page.args = "file", ["install", bundle, "--standalone", "--accept-unsigned"]
            done = dict(status="ok", dry_run=False, plan={}, installed=dict(root="/rt/lepton_dev61"),
                        runtime=dict(version="v0.5.0-dev.61"), check=dict(status="ok"))
            page.received(done, "")
            self.assertIn("Runtime v0.5.0-dev.61 installed.", page.message.text())
            self.assertFalse(page.uncertain)
        page.phase = "file"
        page.received(dict(status="error", reason="installer", message="Installer failed"), "")
        self.assertTrue(page.uncertain)
        self.assertFalse(page.from_file.isEnabled())

    def private_home(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.addCleanup(os.environ.__setitem__, "HOME", os.environ["HOME"])
        os.environ["HOME"] = home.name
        return Path(home.name)

    def test_startup_uses_the_persons_own_caches(self):
        # Runtime descriptions and identities are kept between starts, so
        # Runtimes are not described or hashed again each time.
        cache = Path(self.home.name) / "person-cache"
        self.addCleanup(os.environ.pop, "XDG_CACHE_HOME", None)
        os.environ["XDG_CACHE_HOME"] = str(cache)
        seen = Path(self.home.name) / "cache-seen"
        self.addCleanup(seen.unlink, missing_ok=True)
        self.script(f"""
with open({str(seen)!r}, "a") as log:
    log.write(os.environ.get("XDG_CACHE_HOME", "-") + "\\n")
if sys.argv[1:] == ["version", "--json"]:
    print(json.dumps(dict(status="ok", product="leptron", version="dev")))
else:
    print(json.dumps(dict(status="ok", steam={{"state": "absent"}}, notes=[], runtimes=[])))
""")
        w = self.window()
        self.assertFalse(hasattr(w, "cache"))
        self.assertEqual(w.home.currentWidget(), w.loading)
        self.assertFalse(w.refresh.isEnabled())
        wait_until(w.refresh.isEnabled)
        self.assertNotEqual(w.home.currentWidget(), w.loading)
        w.refresh.click()
        self.assertNotEqual(w.home.currentWidget(), w.loading)
        wait_until(w.refresh.isEnabled)
        self.assertEqual(set(seen.read_text().split()), {str(cache)})

    def test_first_run_library_create_and_refusal(self):
        home = self.private_home()
        w = self.window(ROOT / "bin/leptron")
        wait_until(w.refresh.isEnabled)
        page = w.setup
        self.assertEqual(w.home.currentWidget(), page)
        self.assertEqual(page.found, [])
        self.assertTrue(page.select.isEnabled() and page.create.isEnabled())
        occupied = home / "Occupied"
        occupied.mkdir()
        (occupied / "file").write_text("")
        page.run(["create", str(occupied)])
        self.assertFalse(page.create.isEnabled())
        self.assertFalse(w.refresh.isEnabled())
        self.assertFalse(w.close())
        wait_until(lambda: not page.phase)
        self.assertIn("not empty", page.message.text())
        self.assertEqual(w.home.currentWidget(), page)
        self.assertTrue(page.create.isEnabled())
        page.run(["create", str(home / "Android_Library")])
        wait_until(lambda: w.home.currentWidget() == w.apps)
        self.assertEqual(w.apps.library.text(), str(home / "Android_Library"))
        self.assertTrue((home / "Android_Library").is_dir())
        self.assertTrue(w.apps.add.isEnabled())

    def test_first_run_uses_found_library_and_checks_reply(self):
        import subprocess
        home = self.private_home()
        cli = str(ROOT / "bin/leptron")
        subprocess.run([cli, "library", "create", "--json"], check=True, capture_output=True)
        subprocess.run([cli, "library", "disconnect", "--json"], check=True, capture_output=True)
        w = self.window(cli)
        wait_until(w.refresh.isEnabled)
        page = w.setup
        self.assertEqual(w.home.currentWidget(), page)
        self.assertEqual([b.text() for b in page.found], ["Use " + str(home / "Android_Library")])
        page.args = ["use", "/somewhere"]
        page.phase = "execute"
        page.received(dict(status="ok", library=dict(state="disconnected", path="/somewhere")), "")
        self.assertIn("Could not confirm", page.message.text())
        self.assertIsNone(page.phase)
        page.found[0].click()
        wait_until(lambda: w.home.currentWidget() == w.apps)
        self.assertEqual(w.apps.library.text(), str(home / "Android_Library"))

    def test_create_dialog_location(self):
        from unittest.mock import patch
        from leptron_gui.library import CreateDialog
        home = self.private_home()
        dialog = CreateDialog(None, str(home / "Android_Library"))
        self.addCleanup(dialog.deleteLater)
        self.assertEqual(dialog.location(), str(home / "Android_Library"))
        dialog.path.setText("relative/path")
        self.assertFalse(dialog.create.isEnabled())
        dialog.path.setText("~/Games/Library/ ")
        self.assertTrue(dialog.create.isEnabled())
        self.assertEqual(dialog.location(), str(home / "Games/Library"))
        (home / "Empty").mkdir()
        (home / "Full").mkdir()
        (home / "Full/file").write_text("")
        for chosen, expected in (("Empty", "Empty"), ("Full", "Full/Android_Library")):
            with patch("leptron_gui.library.folder_dialog", return_value=str(home / chosen)):
                dialog.browse()
            self.assertEqual(dialog.location(), str(home / expected))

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

    def test_add_to_steam_asks_which_account_when_steam_has_several(self):
        from unittest.mock import patch
        page = self.catalogue()
        args = ["steam", "add", "org.example.game", "--runtime", "/r"]
        accounts = dict(accounts=["11", "22"], account_labels=["Alice (account ID 11)", "Bob (account ID 22)"])
        refusal = dict(status="refused", reason="steam-account", message="Choose one", data=accounts)
        with patch.object(page.job, "start") as start:
            page.preview(args)
            start.assert_called_with(app_args=[*args, "--dry-run"])
            with patch("leptron_gui.shortcuts.QInputDialog.getItem", return_value=("Bob (account ID 22)", True)) as ask:
                page.received(refusal, "")
            self.assertEqual(ask.call_args.args[3], accounts["account_labels"])
            chosen = [*args, "--steam-account", "22"]
            start.assert_called_with(app_args=[*chosen, "--dry-run"])
            self.assertEqual(page.args, chosen)
            # A refusal after an explicit choice is only reported; it never asks again.
            with patch("leptron_gui.shortcuts.QInputDialog.getItem") as ask:
                page.received(dict(refusal, message="Account gone"), "")
            ask.assert_not_called()
            self.assertIn("Account gone", page.message.text())
            page.preview(args)
            with patch("leptron_gui.shortcuts.QInputDialog.getItem", return_value=("", False)):
                page.received(refusal, "")
            self.assertIn("Cancelled", page.message.text())
            page.preview(args)
            page.received(dict(refusal, data=dict(accounts=["11"], account_labels=["x"])), "")
            self.assertIn("changed", page.message.text())
            self.assertEqual(start.call_count, 4)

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

    def test_google_sign_in_follows_the_selected_runtime(self):
        from unittest.mock import patch
        page = self.catalogue()
        play = page.play
        wait_until(lambda: not play.lookup.busy)
        play.watch.stop()
        app = dict(library=dict(path="/library", id="lib"), revision="one", candidate=None,
                   package=page.selected, preferred_runtime=None, google_apps=None)
        caps = ["launch-google-sign-in"]
        rows = [dict(tool_id="g", root="/g", version="1", place="standalone", launch_token="1"*64,
                     describe=dict(gapps=True, capabilities=caps)),
                dict(tool_id="v", root="/v", version="2", place="steam", launch_token="2"*64,
                     describe=dict(gapps=False, capabilities=caps)),
                dict(tool_id="old", root="/old", version="0", place="steam", launch_token="3"*64,
                     describe=dict(gapps=True, capabilities=[]))]
        play.populate(dict(application=app, runtimes=rows), "")
        self.assertEqual(play.runtimes.count(), 3)
        self.assertIn("Google apps", play.runtimes.itemText(0))
        play.runtimes.setCurrentIndex(0)
        self.assertFalse(play.sign_in.isHidden())
        self.assertTrue(play.sign_in.isEnabled())
        # Without Google apps, or too old for a sign-in launch: no button.
        for index in (1, 2):
            play.runtimes.setCurrentIndex(index)
            self.assertTrue(play.sign_in.isHidden())
        play.runtimes.setCurrentIndex(0)
        with patch("os.posix_spawn", return_value=4242) as spawn, patch.object(play.timer, "start"), \
                patch.object(play.device, "start") as device:
            play.sign_in.click()
            args = spawn.call_args[0][1]
            self.assertEqual(args[1:3], ["run", page.selected])
            self.assertIn("--google-sign-in", args)
            self.assertEqual(args[args.index("--runtime") + 1], "/g")
            self.assertIn("press Stop", page.message.text())
            self.assertFalse(play.sign_in.isEnabled())
            play.ask_device_id()
            device.assert_called_once_with(app_args=["profile", "google-id", page.selected, "--runtime", "/g"])
            play.device_id(dict(status="ok", device_id="3870000000000000000"), "")
            self.assertIn("3870000000000000000", page.message.text())
            self.assertIn("google.com/android/uncertified", page.message.text())
        play.pid = None
        play.report.close()
        play.controls()
        self.assertIsNone(play.signing)

    def test_the_other_kind_of_runtime_is_shown_but_not_selectable(self):
        page = self.catalogue()
        play = page.play
        wait_until(lambda: not play.lookup.busy)
        app = dict(library=dict(path="/library", id="lib"), revision="one", candidate=None,
                   package=page.selected, preferred_runtime=None, google_apps=True)
        rows = [dict(tool_id="g", root="/g", version="1", place="standalone", launch_token="1"*64,
                     describe=dict(gapps=True, capabilities=[])),
                dict(tool_id="v", root="/v", version="2", place="steam", describe=dict(gapps=False),
                     app_profile=dict(status="refused", reason="profile-google-apps",
                                      message="Delete its App Profile first"))]
        play.populate(dict(application=app, runtimes=rows), "")
        self.assertEqual(play.runtimes.count(), 2)
        self.assertIn("other Google apps", play.runtimes.itemText(1))
        self.assertFalse(play.runtimes.model().item(1).isEnabled())
        self.assertIsNone(play.runtimes.itemData(1))
        self.assertEqual(play.runtimes.itemData(1, Qt.ItemDataRole.ToolTipRole), "Delete its App Profile first")

    def test_android_tv_runtimes_are_marked_and_kept_apart(self):
        page = self.catalogue()
        play = page.play
        wait_until(lambda: not play.lookup.busy)
        app = dict(library=dict(path="/library", id="lib"), revision="one", candidate=None,
                   package=page.selected, preferred_runtime=None, google_apps=False)
        rows = [dict(tool_id="t", root="/t", version="v1", place="steam", form_factor="tv", launch_token="1"*64),
                dict(tool_id="v", root="/v", version="v1", place="steam", form_factor="phone",
                     app_profile=dict(status="refused", reason="profile-form-factor", message="Other type"))]
        play.populate(dict(application=app, runtimes=rows), "")
        self.assertEqual([play.runtimes.itemText(i) for i in range(2)],
                         ["v1 (Android TV) · Steam", "v1 · Steam · other type"])
        self.assertFalse(play.runtimes.model().item(1).isEnabled())

    def test_play_filters_compatibility_and_saves_the_chosen_runtime(self):
        page = self.catalogue()
        play = page.play
        wait_until(lambda: not play.lookup.busy)
        app = dict(library=dict(path="/library", id="lib"), revision="one", candidate=None,
                   package=page.selected, preferred_runtime=dict(path="/a", tool_id="a"))
        rows = [dict(tool_id="a", root="/a", version="1", place="standalone", launch_token="1"*64),
                dict(tool_id="b", root="/b", version="2", place="steam", launch_token="2"*64),
                dict(tool_id="old", root="/old", version="0", place="steam")]
        play.populate(dict(application=app, runtimes=rows + [dict(
            tool_id="c", root="/c", version="3", place="steam", launch_token="3"*64,
            app_profile=dict(status="refused", reason="migration-required", message="Migrate first"))]), "")
        # Any ready Runtime may be chosen; the Runtime explains a migration when the app starts.
        self.assertEqual(play.runtimes.count(), 3)
        self.assertIn("needs migration", play.runtimes.itemText(2))
        self.assertEqual(play.runtimes.itemData(2, Qt.ItemDataRole.ToolTipRole), "Migrate first")
        self.assertNotIn("needs", play.runtimes.itemText(0))
        play.runtimes.clear()
        play.populate(dict(application=app, runtimes=rows), "")
        self.assertEqual(play.runtimes.count(), 2)
        self.assertIn("User", play.runtimes.currentText())
        from unittest.mock import patch
        play.runtimes.setCurrentIndex(1)
        with patch.object(play.saver, "start") as save:
            play.choose()
            # Saved at once through the CLI; nothing is launched.
            save.assert_called_once_with(app_args=["runtime", "use", "/b", "--app", page.selected])
            self.assertIn("Steam", play.runtimes.currentText())
            self.assertIsNone(play.pid)
            self.assertFalse(play.runtimes.isEnabled())
            self.assertFalse(play.button.isEnabled())
            play.saved(dict(status="ok", name="Game", package=page.selected, stale_shortcuts=1), "")
            self.assertIn("Game will use runtime 2.", page.message.text())
            self.assertIn("Steam shortcuts", page.message.text())
            self.assertEqual(play.preferred_root, "/b")
            self.assertTrue(play.runtimes.isEnabled())
            play.choose()  # the saved choice again: nothing to save
            save.assert_called_once()
            play.runtimes.setCurrentIndex(0)
            play.choose()
            with patch.object(play, "select") as reload:
                play.saved(dict(status="refused", message="Choose a Runtime with Google apps"), "")
                reload.assert_called_once()
            self.assertIn("not saved", page.message.text())
            self.assertIn("Google apps", page.message.text())
        play.select()
        wait_until(lambda: not play.lookup.busy)
        play.populate(dict(application=dict(app, revision="other"), runtimes=rows), "")
        self.assertFalse(play.button.isEnabled())

    def test_media_toggle_saves_through_the_cli(self):
        page = self.catalogue()
        media = page.media
        self.assertTrue(media.isVisible() or not page.isVisible())
        self.assertFalse(media.isChecked())
        self.script("""
assert sys.argv[1:] == ["config", "media", "org.example.game", "on", "--json"], sys.argv
print(json.dumps(dict(status="ok", package="org.example.game", media_shared=True,
                      shared_folders=dict(custom=[], defaults=["Music", "Pictures", "Videos"]))))
""")
        media.job.cli = str(self.cli)
        media.click()
        wait_until(lambda: not media.job.busy)
        self.assertTrue(media.isChecked())
        self.assertTrue(page.row["media_shared"])
        self.assertIn("next time", page.message.text())
        self.script('print(json.dumps(dict(status="refused", reason="busy-app", message="Try later"))); sys.exit(3)')
        media.click()
        wait_until(lambda: not media.job.busy)
        self.assertTrue(media.isChecked())
        self.assertIn("Try later", page.message.text())

    def test_video_and_hotplug_switches_save_through_the_cli(self):
        page = self.catalogue()
        for switch, command, field in ((page.video, "video", "video_hwaccel"),
                                       (page.hotplug, "hotplug", "gamepad_hotplug")):
            self.assertFalse(switch.isChecked())
            self.assertIn("experimental", switch.text())
            self.script("""
assert sys.argv[1:] == ["config", "%s", "org.example.game", "on", "--json"], sys.argv
print(json.dumps(dict(status="ok", package="org.example.game", %s=True)))
""" % (command, field))
            switch.job.cli = str(self.cli)
            switch.click()
            wait_until(lambda: not switch.job.busy)
            self.assertTrue(switch.isChecked())
            self.assertTrue(page.row[field])
            self.assertIn("is on the next time", page.message.text())
        self.assertIn("keyboard", page.hotplug.toolTip())

    def test_unset_switches_follow_the_chosen_runtime(self):
        page = self.catalogue()
        play = page.play
        wait_until(lambda: not play.lookup.busy)
        page.row.update(video_hwaccel=False, gamepad_hotplug=False,
                        default_switches=["video_hwaccel", "gamepad_hotplug"])
        app = dict(library=dict(path="/library", id="lib"), revision="one", candidate=None,
                   package=page.selected, preferred_runtime=dict(path="/t", tool_id="t"))
        rows = [dict(tool_id="t", root="/t", version="v1", place="steam", form_factor="tv", launch_token="1"*64,
                     launch_defaults=dict(video_hwaccel=True, gamepad_hotplug=False)),
                dict(tool_id="v", root="/v", version="v1", place="steam", launch_token="2"*64,
                     launch_defaults=dict(video_hwaccel=False, gamepad_hotplug=False))]
        play.populate(dict(application=app, runtimes=rows), "")
        self.assertEqual((page.video.isChecked(), page.hotplug.isChecked()), (True, False))
        play.runtimes.setCurrentIndex(1)
        self.assertFalse(page.video.isChecked())
        play.runtimes.setCurrentIndex(0)
        self.assertTrue(page.video.isChecked())
        # Turned off here: saved, so the Runtime's default no longer applies.
        self.script("""
assert sys.argv[1:] == ["config", "video", "org.example.game", "off", "--json"], sys.argv
print(json.dumps(dict(status="ok", package="org.example.game", video_hwaccel=False)))
""")
        page.video.job.cli = str(self.cli)
        page.video.click()
        wait_until(lambda: not page.video.job.busy)
        self.assertFalse(page.video.isChecked())
        self.assertEqual(page.row["default_switches"], ["gamepad_hotplug"])

    def test_update_rejects_changed_targets_and_stages_only(self):
        from unittest.mock import patch
        page = self.catalogue()
        args = ["update", "/tmp/package.apkm"]
        reply = dict(status="ok", package=page.selected, state="would-stage", plan="a"*64,
                     signature_verification="verified", version_code=42, current_revision="one",
                     same_version_replacement=False, replaces_candidate=None,
                     library=dict(id="lib", path="/library"))
        with patch.object(page.job, "start") as start:
            for change in (dict(package="org.example.other"), dict(current_revision="new"),
                           dict(library=dict(path="/library", id="new")), dict(same_version_replacement=True)):
                page.preview(args)
                page.received(dict(reply, **change), "")
                self.assertIsNone(page.phase)
                start.assert_called_with(app_args=[*args, "--dry-run"])
            self.assertEqual(start.call_count, 4)
            page.preview(args)

            def stage():
                box = self.app.activeModalWidget()
                next((b for b in box.buttons() if b.text() == "Stage update"), box.defaultButton()).click()

            QTimer.singleShot(0, stage)
            page.received(reply, "")
            start.assert_called_with(app_args=[*args, "--yes", "--expect", reply["plan"]], digest=reply["plan"])
            page.received(dict(reply, state="staged"), "")
            wait_until(page.host.refresh.isEnabled)
            self.assertIn("staged", page.message.text())

    def test_retained_data_is_separate_and_unknown_usage_is_explicit(self):
        from leptron_gui.profiles import usage
        page = self.catalogue()
        page.clear()
        library = dict(path="/library", id="lib", state="ready")
        page.inventory(dict(library=library, apps=[]), "")
        row = dict(package="org.example.kept", kind="retained", profile="/library/compatdata/org.example.kept",
                   state="present", identity=[1, 2], size=None)
        page.profile_inventory(dict(library=library, profiles=[row], backups=None), "")
        page.host.settled()
        self.assertEqual(page.selected, row["package"])
        self.assertFalse(page.remove.isEnabled())
        self.assertFalse(page.play.button.isEnabled())
        self.assertIn("unknown", page.profiles.choices.currentText())
        self.assertEqual(usage(0), "0 B")
        self.assertIn("unknown", page.profiles.summary.text())
        page.profiles.pending = ("retained", row)
        plan = dict(action="remove", package=row["package"], profile=[1, 2, "id"], library="/library",
                    id="lib", retained=dict(path=row["profile"]), revision=None)
        reply = dict(state="planned", plan=plan, digest="a"*64)
        self.assertIn("Permanently", page.profiles.review(reply)[2])
        for change in (dict(action="remove-canonical"), dict(profile=[1, 3]), dict(id="other")):
            with self.assertRaises(ValueError):
                page.profiles.review(dict(reply, plan=dict(plan, **change)))

    def test_unverifiable_profile_can_still_be_deleted_after_confirmation(self):
        from unittest.mock import patch
        page = self.catalogue()
        package = page.selected
        path = "/library/compatdata/" + package
        item = dict(package=package, kind="canonical", profile=path, state="present", identity=[1, 2], size=None)
        page.profiles.pending = ("canonical", item)
        refusal = dict(status="refused", reason="profile-ownership-unknown",
                       message="Confirm the canonical App Profile ownership in Runtime inspection.")
        plan = dict(action="remove-unverified", package=package, library="/library", id="lib",
                    profile=[1, 2, path], ownership="unverified", app_present=True, receipts=[])
        reply = dict(status="ok", state="planned", plan=plan, digest="a" * 64)
        with patch.object(page.job, "start") as start:
            page.preview(["profile", "remove", package, "canonical"])
            page.received(refusal, "")
            start.assert_called_with(app_args=["profile", "remove", package, "canonical", "--unverified"])
            self.assertEqual(page.phase, "preview")
            prompts = []

            def accept():
                box = self.app.activeModalWidget()
                prompts.append((box.text(), box.informativeText()))
                next(b for b in box.buttons() if b.text() == "Delete anyway").click()

            QTimer.singleShot(0, accept)
            page.received(reply, "")
            self.assertIn("cannot verify", prompts[0][0])
            self.assertIn("cannot be checked, converted or kept", prompts[0][1])
            start.assert_called_with(app_args=["profile", "remove", package, "canonical", "--unverified", "--yes",
                                               "--expect", "a" * 64], digest="a" * 64)
            page.received(dict(status="ok", state="applied", plan=plan), "")
            self.assertIn("Profile deleted", page.message.text())
            wait_until(page.host.refresh.isEnabled)
            for change in (dict(profile=[1, 2, "/elsewhere"]), dict(profile=[1, 3, path]),
                           dict(action="remove-canonical"), dict(ownership="checked")):
                page.args = ["profile", "remove", package, "canonical", "--unverified"]
                page.phase = "preview"
                page.received(dict(reply, plan=dict(plan, **change)), "")
                self.assertIn("changed", page.message.text())
            page.args = ["profile", "remove", package, "canonical", "--unverified"]
            page.phase = "preview"
            page.received(dict(status="refused", reason="runtime-unavailable", message="Install a Runtime."), "")
            self.assertIn("needs a newer Lepton Runtime", page.message.text())
            page.args = ["uninstall", package, "--keep-data"]
            page.phase = "preview"
            page.received(refusal, "")
            self.assertIn("Delete its App Profile first", page.message.text())

    def test_damaged_retained_record_and_backup_still_offer_deletion(self):
        from unittest.mock import patch
        page = self.catalogue()
        package = page.selected
        path = "/library/compatdata/" + package
        item = dict(package=package, kind="retained", profile=path, state="present", identity=[1, 2], size=None)
        page.profiles.pending = ("retained", item)
        plan = dict(action="remove-unverified", package=package, library="/library", id="lib",
                    profile=[1, 2, path], ownership="unverified", app_present=False, receipts=[])
        with patch.object(page.job, "start") as start:
            page.preview(["profile", "remove", package])
            page.received(dict(status="refused", reason="retained-identity", message="Record mismatch."), "")
            start.assert_called_with(app_args=["profile", "remove", package, "canonical", "--unverified"])
            self.assertEqual(page.profiles.review(dict(state="planned", plan=plan, digest="a" * 64))[1],
                             "Delete unverified data")
            page.finish("")
            page.profiles.pending = ("other", dict(package=package, profile="/elsewhere", state="present"))
            page.preview(["profile", "remove", "/elsewhere"])
            page.received(dict(status="refused", reason="profile-unknown", message="Not found."), "")
            self.assertEqual(start.call_count, 3)
            self.assertIn("Not found", page.message.text())
        page.profiles.entries.clear()
        page.profiles.choices.clear()
        page.profiles.add(dict(package=package, id=package + "/x", damaged=True), "backup")
        self.assertIn("(damaged)", page.profiles.choices.itemText(0))

    def test_backup_deletion_binds_target_and_marker(self):
        page = self.catalogue()
        key = page.selected + "/id"
        path = "/library/.lepton/backups/" + key
        page.profiles.pending = ("backup", dict(package=page.selected, id=key, path=path))
        plan = dict(action="delete-backup", marker="lib", target=path)
        reply = dict(state="planned", plan=plan, digest="a"*64)
        self.assertEqual(page.profiles.review(reply)[1], "Delete backup")
        for change in (dict(target="/other"), dict(action="restore"), dict(marker="other")):
            with self.assertRaises(ValueError):
                page.profiles.review(dict(reply, plan=dict(plan, **change)))
        with self.assertRaises(ValueError):
            page.profiles.completed(dict(deleted="some-other-id"))

    def test_a_backup_can_be_restored_after_confirmation(self):
        from unittest.mock import patch
        page = self.catalogue()
        package = page.selected
        key = package + "/20261231T100000+0000-abcd"
        path = "/library/.lepton/backups/" + key
        backup = dict(package=package, id=key, path=path, time="2026-12-31T10:00:00+00:00", reason="before migration",
                      size=31 << 20, damaged=False, linked=["baked/data_overlay/app"])
        library = dict(path="/library", id="lib", state="ready")
        page.profile_inventory(dict(library=library, profiles=[], backups=[backup]), "")
        page.host.settled()
        profiles = page.profiles
        self.assertTrue(profiles.restore.isVisible() or not page.isVisible())
        self.assertTrue(profiles.restore.isEnabled())
        plan = dict(action="restore-backup", library="/library", marker="lib", backup=key, record="r" * 64,
                    identity=[[1, 2], [1, 3]], runtime=None)
        reply = dict(status="ok", state="planned", plan=plan, digest="a" * 64)
        with patch.object(page.job, "start") as start:
            profiles.preview("restore")
            start.assert_called_with(app_args=["profile", "restore", key])
            prompts = []

            def accept():
                box = self.app.activeModalWidget()
                prompts.append((box.text(), box.informativeText()))
                next(b for b in box.buttons() if b.text() == "Restore").click()

            QTimer.singleShot(0, accept)
            page.received(reply, "")
            self.assertIn(f"Restore this backup of {package}?", prompts[0][0])
            self.assertIn("2026-12-31 10:00 UTC", prompts[0][1])
            self.assertIn("kept as a new backup", prompts[0][1])
            self.assertNotIn("downloaded data", prompts[0][1])
            start.assert_called_with(app_args=["profile", "restore", key, "--yes", "--expect", "a" * 64],
                                     digest="a" * 64)
            page.received(dict(status="ok", replaced="/library/.lepton/backups/" + package + "/new"), "")
            self.assertIn("Backup restored", page.message.text())
            wait_until(page.host.refresh.isEnabled)
        # The confirmation is bound to the backup, the Library and its marker.
        page.target = ("/library", "lib")
        profiles.action, profiles.pending = "restore", ("backup", backup)
        for change in (dict(backup=package + "/other"), dict(marker="other"), dict(library="/elsewhere"),
                       dict(action="delete-backup")):
            with self.assertRaises(ValueError):
                profiles.review(dict(reply, plan=dict(plan, **change)))
        shared = dict(backup, linked=["baked/data_overlay/app", "external/Android/data/" + package])
        profiles.pending = ("backup", shared)
        self.assertIn("shares the game's downloaded data", profiles.review(reply)[3])
        with self.assertRaises(ValueError):
            profiles.completed(dict(status="ok"))
        # A damaged backup can be deleted but not restored.
        page.profile_inventory(dict(library=library, profiles=[], backups=[dict(backup, damaged=True)]), "")
        page.host.settled()
        self.assertFalse(profiles.restore.isEnabled())
        self.assertTrue(profiles.delete.isEnabled())

    def test_external_session_toggles_stop_and_blocks_conflicts(self):
        from unittest.mock import patch
        page = self.catalogue()
        play = page.play
        wait_until(lambda: not play.sessions.busy and not play.lookup.busy)
        play.watch.stop()
        play.runtimes.addItem("User", ("/rt", "a"*64))
        play.scanned = page.target
        session = dict(id="a"*64, package=page.selected, stop_token="b"*64)
        report = dict(library=dict(path="/library", id="lib"), sessions=[session], status="ok")
        play.observed(report, "")
        self.assertEqual(play.button.text(), "Stop")
        self.assertTrue(play.button.isEnabled())
        self.assertFalse(play.runtimes.isEnabled())
        self.assertFalse(page.remove.isEnabled())
        self.assertFalse(page.update_app.isEnabled())
        self.assertFalse(page.host.runtimes.install.isEnabled())
        with patch.object(page.job, "start") as start:
            play.button.click()
            start.assert_called_once_with(app_args=["stop", page.selected, "--expect", session["stop_token"]],
                                          digest=session["stop_token"])
            self.assertFalse(play.button.isEnabled())
            page.finish("")
        play.observed(None, "Unavailable")
        self.assertEqual(play.button.text(), "Running")
        self.assertFalse(play.button.isEnabled())
        with patch.object(page.host, "reload") as reload:
            play.observed(dict(report, sessions=[]), "")
            reload.assert_called_once()
        page.host.settled()
        self.assertEqual(play.button.accessibleName(), "Play")
        self.assertTrue(page.remove.isEnabled())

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
        self.assertIn("Restarting Leptron Launcher", page.message.text())
        relaunch = type(page).relaunch
        relaunch.reset_mock()
        wait_until(lambda: relaunch.called)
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


    def fake_release(self, root, version="9.9.9", signed=False, code=0, reply=None):
        """A Launcher image's cli/ folder whose installer only records its arguments and replies."""
        folder = Path(root) / "cli"
        folder.mkdir(parents=True)
        log = Path(root) / "installer-args"
        reply = reply or dict(product="leptron", operation="install", status="ok", state="installed",
                              recovery_required=False, active_version=version, message="Installed.")
        (folder / f"leptron-{version}.tar.gz").write_bytes(b"archive")
        (folder / f"leptron-{version}.tar.gz.sha256").write_text("checksums\n")
        if signed:
            (folder / f"leptron-{version}.tar.gz.sha256.sig").write_text("signature\n")
        (folder / f"leptron-{version}.install.sh").write_text(
            f"printf '%s\\n' \"$PATH\" \"$@\" > '{log}'\necho '{json.dumps(reply)}'\nexit {code}\n")
        (folder / "release.json").write_text(json.dumps({"format": 1, "version": version}))
        from leptron_gui import launcher
        release = launcher.embedded(root)
        self.assertEqual(release["version"], version)
        return release, log

    def accept_dialogs(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QMessageBox
        clicked = patch.object(QMessageBox, "clickedButton",
                               lambda box: next(b for b in box.buttons()
                                                if box.buttonRole(b) == QMessageBox.ButtonRole.AcceptRole))
        execute = patch.object(QMessageBox, "exec", lambda box: 0)
        for item in (clicked, execute):
            item.start()
            self.addCleanup(item.stop)

    def test_first_run_installs_the_carried_cli_only_after_confirmation(self):
        from unittest.mock import patch
        home = self.private_home()
        release, log = self.fake_release(home / "image")
        w = Window(str(home / "missing-cli"), release)
        self.addCleanup(w.close)
        w.show()
        page = w.first_run
        wait_until(lambda: w.home.currentWidget() == page and page.install.isEnabled())
        self.assertFalse(page.take_over.isVisible())
        self.assertIn("development build", page.trust.text())
        self.assertFalse(log.exists())
        with patch.object(w.management, "relaunch") as relaunch:
            self.accept_dialogs()
            page.install.click()
            self.assertFalse(w.refresh.isEnabled())
            wait_until(lambda: relaunch.called)
        args = log.read_text().splitlines()
        self.assertEqual(args[0], os.defpath)
        self.assertEqual(args[1:], ["--json", str(release["archive"])])

    def test_first_run_take_over_needs_consent_and_signed_copy_enrols_once(self):
        from unittest.mock import patch
        home = self.private_home()
        runtime = home / ".local/share/lepton/tool"
        (runtime / "compat_tool/tools").mkdir(parents=True)
        (runtime / "lepton-runtime").write_text("")
        (runtime / "compat_tool/tools/leptron").write_text("")
        (home / ".local/bin").mkdir(parents=True)
        (home / ".local/bin/leptron").symlink_to(runtime / "compat_tool/tools/leptron")
        release, log = self.fake_release(home / "image", signed=True)
        w = Window(str(home / ".local/bin/leptron"), release)
        self.addCleanup(w.close)
        w.show()
        page = w.first_run
        wait_until(lambda: w.home.currentWidget() == page and page.install.isEnabled())
        self.assertTrue(page.take_over.isVisible())
        self.assertFalse(page.take_over.isChecked())
        self.assertIn("Lepton Runtime", page.owner.text())
        self.assertIn("signed", page.trust.text())
        page.take_over.setChecked(True)
        with patch.object(w.management, "relaunch") as relaunch:
            self.accept_dialogs()
            page.install.click()
            wait_until(lambda: relaunch.called)
        self.assertEqual(log.read_text().splitlines()[1:],
                         ["--json", "--bootstrap-trust", "--take-over-command", str(release["archive"])])
        # A home that already has release trust keeps its own policy: no bootstrap.
        from leptron_gui import launcher
        (home / ".local/share/leptron").mkdir(parents=True)
        (home / ".local/share/leptron/trust-required").write_text("1\n")
        self.assertEqual(launcher.install_args(release, False), [str(release["installer"]), "--json",
                                                                 str(release["archive"])])

    def test_first_run_refusal_stays_on_the_page(self):
        from unittest.mock import patch
        home = self.private_home()
        reply = dict(product="leptron", operation="install", status="refused", reason="refused",
                     message="leptron installer: A trusted installation requires a signed checksum manifest.")
        release, log = self.fake_release(home / "image", code=3, reply=reply)
        w = Window(str(home / "missing-cli"), release)
        self.addCleanup(w.close)
        w.show()
        page = w.first_run
        wait_until(lambda: w.home.currentWidget() == page and page.install.isEnabled())
        with patch.object(w.management, "relaunch") as relaunch:
            self.accept_dialogs()
            page.install.click()
            wait_until(lambda: page.install.isEnabled())
            self.assertFalse(relaunch.called)
        self.assertIn("requires a signed checksum manifest", page.message.text())
        self.assertEqual(w.home.currentWidget(), page)

    def choose_dialog_button(self, role):
        """Every message box answers at once with its button of ROLE."""
        from unittest.mock import patch
        from PySide6.QtWidgets import QMessageBox
        clicked = patch.object(QMessageBox, "clickedButton",
                               lambda box: next(b for b in box.buttons() if box.buttonRole(b) == role))
        execute = patch.object(QMessageBox, "exec", lambda box: 0)
        for item in (clicked, execute):
            item.start()
            self.addCleanup(item.stop)
        return clicked, execute

    def test_launcher_offers_a_newer_carried_cli_at_start_and_remembers_not_now(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QMessageBox
        from leptron_gui import launcher
        home = self.private_home()
        release, log = self.fake_release(home / "image")
        asked = []
        real = QMessageBox.setText
        spy = patch.object(QMessageBox, "setText", lambda box, text: (asked.append(text), real(box, text))[1])
        spy.start()
        self.addCleanup(spy.stop)
        clicked, execute = self.choose_dialog_button(QMessageBox.ButtonRole.RejectRole)
        w = Window(str(ROOT / "bin/leptron"), release)
        self.addCleanup(w.close)
        w.show()
        wait_until(lambda: launcher.declined() == "9.9.9")
        m = w.management
        self.assertTrue(any("Update the CLI now?" in text for text in asked))
        self.assertIn("Not now", m.message.text())
        self.assertFalse(log.exists())
        self.assertNotEqual(w.home.currentWidget(), w.first_run)
        self.assertTrue(m.matching.isVisibleTo(m))
        self.assertIn("9.9.9", m.mismatch.text())
        self.assertEqual(m.match.text(), "Install CLI 9.9.9")
        # Declined: not asked again at the next start, but the button still installs it.
        asked.clear()
        w2 = Window(str(ROOT / "bin/leptron"), release)
        self.addCleanup(w2.close)
        w2.show()
        wait_until(w2.refresh.isEnabled)
        QApplication.processEvents()
        self.assertFalse(any("Update the CLI now?" in text for text in asked))
        clicked.stop(), execute.stop()
        self.accept_dialogs()
        relaunch = type(w2.management).relaunch
        relaunch.reset_mock()
        w2.management.match.click()
        wait_until(lambda: w2.management.locked)
        self.assertIn("Restarting Leptron Launcher", w2.management.message.text())
        self.assertFalse(w2.refresh.isEnabled())
        wait_until(lambda: relaunch.called)
        self.assertEqual(log.read_text().splitlines()[1:], ["--json", str(release["archive"])])
        self.assertFalse(w2.refresh.isEnabled())

    def test_a_missing_leptron_command_is_offered_back_once_at_start(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QMessageBox
        w = Window(str(ROOT / "bin/leptron"))
        self.addCleanup(w.close)
        w.show()
        wait_until(w.refresh.isEnabled)
        m = w.management
        # A source checkout is not managed: nothing is asked.
        with patch.object(QMessageBox, "exec", side_effect=AssertionError("asked")):
            m.offer_command()
        m.info = dict(m.info or {}, managed=True, command_state="leptron")
        with patch.object(QMessageBox, "exec", side_effect=AssertionError("asked")):
            m.offer_command()
        m.info["command_state"] = "absent"
        self.choose_dialog_button(QMessageBox.ButtonRole.RejectRole)
        with patch.object(m.command_job, "start") as start:
            m.offer_command()
            self.assertFalse(start.called)
            self.assertIn("restore-command", m.message.text())
            m.offer_command()  # once per start
            self.assertFalse(start.called)
        m.command_offered = False
        with patch.object(QMessageBox, "clickedButton",
                          lambda box: next(b for b in box.buttons()
                                           if box.buttonRole(b) == QMessageBox.ButtonRole.AcceptRole)), \
                patch.object(m.command_job, "start") as start:
            m.offer_command()
            start.assert_called_once_with("restore-command")
        m.command_restored(dict(status="ok", state="restored", message="Put the leptron command back: X"), "")
        self.assertEqual(m.message.text(), "Put the leptron command back: X")
        self.assertEqual(m.info["command_state"], "leptron")
        m.command_restored(dict(status="error", message="no"), "")
        self.assertEqual(m.message.text(), "Could not put the leptron command back.")

    def test_accepting_the_start_up_offer_installs_and_restarts(self):
        from unittest.mock import patch
        home = self.private_home()
        release, log = self.fake_release(home / "image")
        self.accept_dialogs()
        restart = patch("leptron_gui.management.Management.relaunch")
        relaunch = restart.start()
        self.addCleanup(restart.stop)
        w = Window(str(ROOT / "bin/leptron"), release)
        self.addCleanup(w.close)
        w.show()
        wait_until(lambda: relaunch.called)
        self.assertEqual(log.read_text().splitlines()[1:], ["--json", str(release["archive"])])

    def test_an_older_carried_cli_is_not_offered_at_start(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QMessageBox
        home = self.private_home()
        release, log = self.fake_release(home / "image", version="0.0.1")
        with patch.object(QMessageBox, "exec", side_effect=AssertionError("asked")):
            w = Window(str(ROOT / "bin/leptron"), release)
            self.addCleanup(w.close)
            w.show()
            wait_until(w.refresh.isEnabled)
            QApplication.processEvents()
        m = w.management
        self.assertTrue(m.matching.isVisibleTo(m))
        self.assertIn("older than the installed", m.mismatch.text())
        self.assertEqual(m.match.text(), "Install older CLI 0.0.1")
        self.assertFalse(log.exists())

    def test_cli_version_precedence(self):
        from leptron_gui.launcher import newer
        self.assertTrue(newer("0.1.0-dev.35", "0.1.0-dev.34"))
        self.assertTrue(newer("0.1.0-dev.35", "0.1.0-dev.9"))
        self.assertTrue(newer("0.1.0", "0.1.0-dev.35"))
        self.assertTrue(newer("v1.0.0", "0.9.9"))
        self.assertFalse(newer("0.1.0-dev.35", "0.1.0-dev.35"))
        self.assertFalse(newer("0.1.0-dev.35", "0.1.0"))
        self.assertFalse(newer("0.1.0-rc.1", "0.1.0-rc.1.1"))
        self.assertFalse(newer("not a version", "0.1.0"))

    def test_launcher_without_a_carried_cli_or_with_the_same_version(self):
        w = self.window(ROOT / "bin/leptron")
        wait_until(w.refresh.isEnabled)
        self.assertIsNone(w.first_run)
        self.assertFalse(w.management.matching.isVisibleTo(w.management))
        home = self.private_home()
        version = (ROOT / "VERSION").read_text().strip()
        release, _ = self.fake_release(home / "image", version=version)
        w = Window(str(ROOT / "bin/leptron"), release)
        self.addCleanup(w.close)
        w.show()
        wait_until(w.refresh.isEnabled)
        self.assertFalse(w.management.matching.isVisibleTo(w.management))
        self.assertNotEqual(w.home.currentWidget(), w.first_run)

if __name__ == "__main__":
    unittest.main()
