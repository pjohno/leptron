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

from steam_cases import FakeRuntimeCalls
from steam_home import SteamHome


class SteamIntegration(SteamHome):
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

    def test_several_accounts_are_named_for_a_caller_that_must_ask(self):
        from leptron import steam_shortcuts as shortcuts
        second = self.steam / "userdata/87654321"
        (second / "config").mkdir(parents=True)
        steam_id = str(shortcuts.STEAM_ID64_BASE + 87654321)
        (self.steam / "config/loginusers.vdf").write_text(
            '"users"\n{\n\t"' + steam_id + '"\n\t{\n\t\t"PersonaName"\t\t"Bob"\n\t}\n}\n')
        code, out, err = self.main("--json", "steam", "add", "com.example.game", "--runtime", "0.5.0-dev.41",
                                   "--dry-run")
        self.assertEqual(code, 3, out + err)
        data = json.loads(out)
        self.assertEqual(data["reason"], "steam-account")
        self.assertEqual(data["data"]["accounts"], ["12345678", "87654321"])
        self.assertEqual(data["data"]["account_labels"], ["Steam account ID 12345678", "Bob (account ID 87654321)"])
        code, out, err = self.main("--json", "steam", "add", "com.example.game", "--runtime", "0.5.0-dev.41",
                                   "--dry-run", "--steam-account", "87654321")
        self.assertEqual(code, 0, out + err)
        self.assertIn("87654321", json.loads(out)["account"])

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

    def test_the_old_google_play_shortcut_is_listed_and_removed_but_not_added(self):
        from leptron import steam_shortcuts as shortcuts
        for command in ("add", "update", "artwork"):
            with self.assertRaises(SystemExit) as usage, contextlib.redirect_stderr(io.StringIO()):
                self.main("steam", command, "--google-play")
            self.assertEqual(usage.exception.code, 2, command)
        # As earlier versions made it: a shortcut to the launch file.
        launch = shortcuts.google_play_target()
        launch.parent.mkdir(parents=True)
        launch.write_text("package=com.android.vending\n")
        changes, _ = shortcuts.plan_add(self.steam, self.user, launch, shortcuts.GOOGLE_PLAY_NAME,
                                        self.runtimes[1]["tool_id"])
        shortcuts.write(changes)
        rows, _ = shortcuts.listing(self.steam, {}, everything=True)
        self.assertEqual([(row["kind"], row["package"]) for row in rows], [("google-play", "com.android.vending")])
        code, out, err = self.main("steam", "list")
        self.assertEqual(code, 0, err)
        self.assertIn("no longer starts", out)
        self.assertIn("leptron steam remove --google-play", out)
        code, out, err = self.main("steam", "remove", "--google-play")
        self.assertEqual(code, 0, err)
        self.assertEqual(shortcuts.listing(self.steam, {}, everything=True)[0], [])
        self.assertTrue(launch.is_file())  # Leptron leaves the old launch file alone

    def test_the_old_google_play_data_is_deleted_after_review(self):
        # Decision 230: the Runtime finds and checks the shared profile;
        # Leptron previews, asks, then applies exactly the reviewed plan.
        path = str(self.steam / "steamapps/compatdata/3123456789")
        calls = []

        def call(tool, args, timeout):
            args = [str(arg) for arg in args]
            calls.append(args)
            self.assertEqual(args[:2], ["google-play-data", "remove"])
            plan = {"action": "google-play-data-remove", "blockers": [], "profiles": [{"path": path}]}
            if "--yes" not in args:
                return {"status": "ok", "result": {"state": "planned", "digest": "d" * 64, "plan": plan,
                                                   "profiles": [{"path": path, "size": 3 << 30}]}}
            self.assertEqual(args[args.index("--expect") + 1], "d" * 64)
            return {"status": "ok", "result": {"state": "removed", "removed": [path], "plan": plan}}

        with mock.patch("leptron.runtime.call", call):
            code, out, err = self.main("profile", "remove-google-play", "--dry-run")
            self.assertEqual(code, 0, err)
            self.assertIn(path, out)
            self.assertIn("every game installed through it", out)
            self.assertIn("Nothing was changed", out)
            self.assertEqual(len(calls), 1)
            code, out, err = self.main("profile", "remove-google-play", "--yes")
            self.assertEqual(code, 0, err)
            self.assertIn("Deleted the old Google Play data", out)
        self.assertEqual([("--yes" in args) for args in calls], [False, False, True])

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

    def test_checked_shortcut_changes_bind_steam_files_and_runtime(self):
        def command(*args, expected=0):
            code, out, err = self.main("steam", *args, "--json")
            self.assertEqual(code, expected, out + err)
            return json.loads(out)

        package = "com.example.game"
        args = ["add", package, "--no-artwork", "--runtime", self.runtimes[0]["root"]]
        preview = command(*args, "--dry-run")
        self.assertEqual(preview["library"]["path"], str(self.root))
        config = self.steam / "config/config.vdf"
        original = config.read_bytes()
        config.write_bytes(original + b"\n")
        self.assertEqual(command(*args, "--expect", preview["digest"], expected=3)["reason"], "plan-changed")
        self.assertFalse((self.user / "config/shortcuts.vdf").exists())
        config.write_bytes(original)
        from leptron import steam_shortcuts as shortcuts
        config.write_text(shortcuts.with_mapping(original.decode(), preview["appid"], "other_tool"))
        self.assertEqual(command(*args, "--dry-run", expected=3)["reason"], "appid-collision")
        self.assertEqual(shortcuts.assignments(self.steam)[preview["appid"]], "other_tool")
        config.write_bytes(original)
        added = command(*args, "--expect", preview["digest"])
        self.assertEqual(added["appid"], preview["appid"])
        before = (self.user / "config/shortcuts.vdf").read_bytes()
        self.assertEqual(command(*args, "--dry-run", expected=3)["reason"], "already-in-steam")
        with mock.patch("leptron.application.matching_rows", return_value=(
                [{"target": str(self.apk)}, {"target": str(self.apk) + "/."}], package)):
            refused = command("remove", package, "--dry-run", expected=3)
            self.assertEqual(refused["reason"], "ambiguous-shortcuts")
        removal = command("remove", package, "--dry-run")
        self.assertEqual(removal["removed"][0]["appid"], preview["appid"])
        self.assertEqual(command("remove", package, "--expect", preview["digest"], expected=3)["reason"],
                         "plan-changed")
        self.assertEqual(before, (self.user / "config/shortcuts.vdf").read_bytes())
        removed = command("remove", package, "--expect", removal["digest"])
        self.assertEqual(removed["state"], "removed")
        self.assertEqual(removed["removed"], removal["removed"])
