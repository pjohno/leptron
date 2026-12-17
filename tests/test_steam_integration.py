# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Phase 2g.1: Steam shortcuts for Library apps, APK files and Google Play,
repairing shortcuts whose Lepton Runtime is gone, and never touching a
running Steam."""
import contextlib
import io
import json
import os
from unittest import mock

from library_cases import catalogue_entry
from steam_cases import CONFIG_VDF, FakeRuntimeCalls
from support import HomeTestCase


def runtime_entry(version, gapps=False):
    tool_id = "lepton_x86_64_" + version.replace(".", "_").replace("-", "_")
    return {"root": "/runtimes/" + tool_id, "tool_id": tool_id, "version": "v" + version, "place": "steam",
            "state": "ready", "reason": None,
            "describe": {"tool_id": tool_id, "version": "v" + version, "steam_registered": True, "gapps": gapps,
                         "capabilities": ["launch", "launch-checked-revision", "library-profile",
                                          "profile-retention", "profile-other"]}}


class SteamIntegration(HomeTestCase):
    def setUp(self):
        super().setUp()
        self.root = self.work / "Library"
        self.leptron("library", "create", self.root, check=0)
        self.directory, _ = catalogue_entry(self.root)
        self.apk = self.directory / "com.example.game.apk"
        self.steam = self.work / "Steam"
        self.user = self.steam / "userdata/12345678"
        (self.user / "config").mkdir(parents=True)
        (self.steam / "config").mkdir(parents=True)
        (self.steam / "config/config.vdf").write_text(CONFIG_VDF)
        self.proc = self.work / "proc"
        self.proc.mkdir()
        self.runtimes = [runtime_entry("0.5.0-dev.41"), runtime_entry("0.5.0-gapps.1", gapps=True)]
        environment = {key: value for key, value in os.environ.items() if not key.startswith("XDG_")}
        environment.update(HOME=str(self.home), LEPTRON_PROC_ROOT=str(self.proc))
        for patcher in (mock.patch.dict(os.environ, environment, clear=True),
                        mock.patch("leptron.application.steam_folder", lambda: self.steam),
                        mock.patch("leptron.discovery.discover", lambda *a, **k: {"runtimes": self.runtimes}),
                        mock.patch("leptron.application.session_runtime", self.session_runtime)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def session_runtime(self, capability, wanted=None):
        if wanted is None:
            return self.runtimes[0]["root"], self.runtimes[0]["describe"]
        for entry in self.runtimes:
            if wanted in (entry["root"], entry["tool_id"], entry["version"].lstrip("v")):
                return entry["root"], entry["describe"]
        raise AssertionError(wanted)

    def main(self, *argv):
        from leptron import cli
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main([str(arg) for arg in argv])
        return code, out.getvalue(), err.getvalue()

    def prefer(self, version):
        config = json.loads((self.directory / "config.json").read_text())
        entry = next(e for e in self.runtimes if e["version"] == "v" + version)
        config["preferred_runtime"] = {"path": entry["root"], "tool_id": entry["tool_id"]}
        (self.directory / "config.json").write_text(json.dumps(config))

    def add_old_shortcut(self, tool_id="lepton_x86_64_v0_5_0_dev_16"):
        """A shortcut made by an older Lepton, mapped to a Runtime that is gone."""
        from leptron import steam_shortcuts as shortcuts
        changes, details = shortcuts.plan_add(self.steam, self.user, self.apk, "Example Game", tool_id)
        shortcuts.write(changes)
        return details["appid"]

    def steam_running(self):
        process = self.proc / "4242"
        process.mkdir()
        (process / "comm").write_text("steam\n")
        return process

    def test_a_shortcut_whose_runtime_is_gone_is_repaired_in_place(self):
        from leptron import steam_shortcuts as shortcuts
        appid = self.add_old_shortcut()
        self.prefer("0.5.0-dev.41")
        code, out, err = self.main("steam", "list")
        self.assertEqual(code, 0, err)
        self.assertIn("lepton_x86_64_v0_5_0_dev_16 (not installed)", out)
        self.assertIn("will not start", out)
        self.assertIn("leptron steam update com.example.game", out)
        code, out, err = self.main("steam", "update", "com.example.game", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn("Would point \"Example Game\"", out)
        self.assertEqual(shortcuts.assignments(self.steam), {appid: "lepton_x86_64_v0_5_0_dev_16"})
        before = (self.user / "config/shortcuts.vdf").read_bytes()
        code, out, err = self.main("steam", "update", "com.example.game")
        self.assertEqual(code, 0, err)
        self.assertIn("AppID, artwork and data are unchanged", out)
        self.assertEqual(shortcuts.assignments(self.steam), {appid: self.runtimes[0]["tool_id"]})
        self.assertEqual((self.user / "config/shortcuts.vdf").read_bytes(), before)
        code, out, err = self.main("steam", "update", "com.example.game")
        self.assertIn("already use Lepton Runtime 0.5.0-dev.41", out)

    def test_nothing_changes_while_steam_runs(self):
        from leptron import steam_shortcuts as shortcuts
        self.add_old_shortcut()
        self.prefer("0.5.0-dev.41")
        self.steam_running()
        before = (self.steam / "config/config.vdf").read_bytes()
        code, out, err = self.main("steam", "update", "com.example.game")
        self.assertEqual(code, 3)
        self.assertIn("Leptron never closes or starts Steam", err)
        self.assertEqual((self.steam / "config/config.vdf").read_bytes(), before)
        for command in (("steam", "add", "com.example.game", "--name", "Other"),
                        ("steam", "remove", "com.example.game")):
            code, out, err = self.main(*command)
            self.assertEqual(code, 3, out + err)
            self.assertIn("Steam is running", err)
        self.assertEqual(len(shortcuts.listing(self.steam, {self.apk: "com.example.game"})[0]), 1)

    def test_the_person_exits_steam_or_the_action_ends(self):
        from leptron import steam_shortcuts as shortcuts
        process = self.steam_running()

        def exits(message):
            self.assertIn("press Enter", message)
            (process / "comm").unlink()
            process.rmdir()
            return True
        shortcuts.require_closed(exits)
        self.steam_running()
        with self.assertRaises(shortcuts.SteamError) as caught:
            shortcuts.require_closed(lambda message: True)
        self.assertEqual(caught.exception.reason, "steam-running")
        with self.assertRaises(shortcuts.SteamError) as caught:
            shortcuts.require_closed(lambda message: False)
        self.assertEqual(caught.exception.reason, "cancelled")
        # Leptron itself never stops Steam: the process is still there.
        self.assertTrue((self.proc / "4242/comm").is_file())

    def test_an_apk_file_outside_the_library(self):
        from leptron import steam_shortcuts as shortcuts
        game = self.work / "Downloads/game.apk"
        game.parent.mkdir()
        game.write_bytes(b"not a real apk")
        os.chdir(str(self.work))
        self.addCleanup(os.chdir, "/")
        code, out, err = self.main("steam", "add", "Downloads/game.apk", "--runtime", "0.5.0-dev.41")
        self.assertEqual(code, 0, err)
        self.assertIn("Added \"game\"", out)
        self.assertIn("keeps its data in Steam", out)
        rows, _ = shortcuts.listing(self.steam, {}, everything=True)
        self.assertEqual([(row["kind"], row["target"], row["tool"]) for row in rows],
                         [("external", str(game), self.runtimes[0]["tool_id"])])
        code, out, err = self.main("steam", "list")
        self.assertIn("APK file", out)
        code, out, err = self.main("steam", "remove", str(game))
        self.assertEqual(code, 0, err)
        self.assertEqual(shortcuts.listing(self.steam, {}, everything=True)[0], [])

    def test_google_play_needs_a_runtime_with_google_apps(self):
        from leptron import steam_shortcuts as shortcuts
        code, out, err = self.main("steam", "add", "--google-play", "--runtime", "0.5.0-dev.41")
        self.assertEqual(code, 3)
        self.assertIn("no Google Play", err)
        self.assertFalse(shortcuts.google_play_target().exists())
        code, out, err = self.main("steam", "add", "--google-play")
        self.assertEqual(code, 0, err)
        self.assertIn("Added \"Google Play (Lepton)\"", out)
        launch = self.home / ".local/share/lepton-google-play/google-play.lepton-launch"
        self.assertEqual(launch.read_text(), shortcuts.GOOGLE_PLAY_LAUNCH)
        rows, _ = shortcuts.listing(self.steam, {}, everything=True)
        self.assertEqual([(row["kind"], row["package"], row["tool"]) for row in rows],
                         [("google-play", "com.android.vending", self.runtimes[1]["tool_id"])])
        code, out, err = self.main("steam", "remove", "--google-play")
        self.assertEqual(code, 0, err)
        self.assertTrue(launch.is_file())  # the launch file stays: its path is the AppID

    def test_runtime_use_points_out_the_shortcuts(self):
        self.add_old_shortcut()
        code, out, err = self.main("runtime", "use", "0.5.0-dev.41", "--app", "com.example.game")
        self.assertEqual(code, 0, err)
        self.assertIn("still use another Lepton Runtime", out)
        self.assertIn("leptron steam update com.example.game", out)

    def test_uninstall_leaves_steam_alone_and_says_so(self):
        from leptron import steam_shortcuts as shortcuts
        self.add_old_shortcut()
        fake = FakeRuntimeCalls([])
        with mock.patch("leptron.runtime.call", fake):
            code, out, err = self.main("uninstall", "com.example.game")
            self.assertIn("Its 1 Steam shortcut stays in Steam", out)
            code, out, err = self.main("uninstall", "com.example.game", "--yes")
        self.assertEqual(code, 0, err)
        self.assertIn("Remove them with 'leptron steam remove com.example.game'", out)
        self.assertEqual(len(shortcuts.listing(self.steam, {self.apk: "com.example.game"})[0]), 1)
        # After uninstalling, the shortcut is still found by its Library file.
        for item in self.directory.iterdir():
            if item.is_file():
                item.unlink()
        (self.directory / "obb").rmdir()
        self.directory.rmdir()
        code, out, err = self.main("steam", "remove", "com.example.game")
        self.assertEqual(code, 0, err)
        self.assertIn("Removed \"Example Game\"", out)
