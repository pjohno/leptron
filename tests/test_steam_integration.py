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

    def test_removing_a_runtime_switches_its_apps_and_shortcuts_first(self):
        # An app preferring the Runtime, its Steam shortcut and the choice for
        # new apps move to another Runtime of the same kind; only then is the
        # Runtime asked, with a fresh plan, to remove itself (Steam closed).
        from leptron import application, settings, steam_shortcuts as shortcuts
        from steam_home import runtime_entry
        self.runtimes.append(runtime_entry("0.5.0-dev.42"))
        for entry in self.runtimes:
            entry.update(duplicate=False, path=entry["root"], registration=None)
            entry["describe"].update(root=entry["root"], image_id="i" + entry["tool_id"], base_id="b" * 64,
                                     capabilities=entry["describe"]["capabilities"]
                                     + ["runtime-dependencies", "runtime-remove-registered"])
        gone, kept = self.runtimes[0], self.runtimes[2]
        self.prefer("0.5.0-dev.41")
        appid = self.add_old_shortcut(gone["tool_id"])
        settings.set_new_apps_runtime(gone)
        calls = []

        def call(tool, args, timeout):
            args = [str(arg) for arg in args]
            calls.append(args)
            self.assertEqual((tool, args[0]), (gone["root"], "runtime-dependencies"))
            config = json.loads((self.directory / "config.json").read_text())
            switched = config["preferred_runtime"]["tool_id"] == kept["tool_id"]
            plan = {"runtime": gone["root"], "tool_id": gone["tool_id"], "version": gone["version"],
                    "registration": None, "allocated_bytes": 1 << 30, "warnings": [], "preserve_bases": [],
                    "assignments": [] if switched else [{"library": str(self.root), "package": "com.example.game"}],
                    "steam_selections": [] if switched else [{"appid": appid, "name": "Example Game"}],
                    "blockers": [] if switched else [application.APP_PREFERENCES, application.STEAM_SELECTIONS]}
            digest = ("e" if switched else "c") * 64
            if "--yes" in args:
                self.assertTrue(switched)
                self.assertEqual(args[args.index("--expect") + 1], digest)
                return {"status": "ok", "result": {"state": "removed", "path": gone["root"], "digest": digest}}
            return {"status": "ok", "result": {"state": "planned", "digest": digest, "plan": plan}}

        ok = lambda tool, *a, **k: {"status": "ok", "result": next(
            e["describe"] for e in self.runtimes if e["root"] == str(tool))}
        with mock.patch("leptron.runtime.call", call), mock.patch("leptron.runtime.describe", ok), \
                mock.patch("leptron.runtime.verify", ok), mock.patch("leptron.discovery.trust_problem",
                                                                       lambda path: None), \
                mock.patch("leptron.application.profile_kind", lambda *a, **k: None):
            code, out, err = self.main("--json", "runtime", "remove", gone["root"], "--dry-run")
            self.assertEqual(code, 0, out + err)
            preview = json.loads(out)
            self.assertEqual(preview["plan"]["blockers"], [])
            switches = preview["plan"]["switches"]
            self.assertEqual([(a["package"], a["to"]) for a in switches["apps"]], [("com.example.game", kept["root"])])
            self.assertEqual([(s["appid"], s["to_tool"]) for s in switches["shortcuts"]], [(appid, kept["tool_id"])])
            self.assertEqual(switches["new_apps"]["to"], kept["root"])
            self.assertIn("Apps that will use Runtime 0.5.0-dev.42 instead: Example Game.", preview["summary"])
            # Steam running: nothing is switched or removed.
            process = self.steam_running()
            code, out, err = self.main("--json", "runtime", "remove", gone["root"], "--yes", "--expect",
                                       preview["digest"])
            self.assertEqual(code, 3, out + err)
            self.assertEqual(shortcuts.assignments(self.steam), {appid: gone["tool_id"]})
            (process / "comm").unlink()
            process.rmdir()
            code, out, err = self.main("--json", "runtime", "remove", gone["root"], "--yes", "--expect", "f" * 64)
            self.assertEqual(json.loads(out)["reason"], "changed")
            code, out, err = self.main("--json", "runtime", "remove", gone["root"], "--yes", "--expect",
                                       preview["digest"])
            self.assertEqual(code, 0, out + err)
            self.assertEqual(json.loads(out)["state"], "removed")
        self.assertEqual(shortcuts.assignments(self.steam), {appid: kept["tool_id"]})
        self.assertEqual(json.loads((self.directory / "config.json").read_text())["preferred_runtime"]["tool_id"],
                         kept["tool_id"])
        self.assertEqual(settings.new_apps_runtime()["path"], kept["root"])
        self.assertEqual(sum("--yes" in args for args in calls), 1)

    def test_removal_never_moves_apps_to_the_other_type(self):
        from leptron import application
        from steam_home import runtime_entry
        gone, tv = self.runtimes[0], runtime_entry("0.6.0")
        tv["describe"]["form_factor"] = tv["form_factor"] = "tv"
        for entry in (gone, tv):
            entry.update(duplicate=False, path=entry["root"], display_name=entry["tool_id"])
        found = {"runtimes": [gone, tv]}
        self.prefer("0.5.0-dev.41")
        with mock.patch("leptron.application.profile_kind", lambda *a, **k: None):
            left = application.removal_switches(gone["root"], gone["describe"], found, None)
            moved = application.removal_switches(gone["root"], gone["describe"], found, "tv-0.6.0")
        self.assertEqual([app["to"] for app in left["apps"]], [None])
        self.assertEqual([(app["to"], app["to_version"]) for app in moved["apps"]], [(tv["root"], "tv-0.6.0")])

    def test_removal_leaves_apps_and_shortcuts_unless_asked_to_switch(self):
        # Interface 1.11: the person may remove a Runtime that apps and
        # shortcuts use; they are named, Steam may run, nothing is switched.
        from leptron import settings, steam_shortcuts as shortcuts
        from steam_home import runtime_entry
        self.runtimes.append(runtime_entry("0.5.0-dev.42"))
        for entry in self.runtimes:
            entry.update(duplicate=False, path=entry["root"], registration=None)
            entry["describe"].update(root=entry["root"], image_id="i" + entry["tool_id"], base_id="b" * 64,
                                     capabilities=entry["describe"]["capabilities"]
                                     + ["runtime-dependencies", "runtime-remove-registered",
                                        "runtime-remove-switches", "runtime-remove-leaves-references"])
        gone, kept = self.runtimes[0], self.runtimes[2]
        self.prefer("0.5.0-dev.41")
        appid = self.add_old_shortcut(gone["tool_id"])
        calls = []

        def call(tool, args, timeout):
            args = [str(arg) for arg in args]
            calls.append(args)
            plan = {"runtime": gone["root"], "tool_id": gone["tool_id"], "version": gone["version"],
                    "registration": None, "allocated_bytes": 1 << 30, "preserve_bases": [], "blockers": [],
                    "warnings": ["Steam shortcuts that use this Runtime will not start until another is chosen "
                                 "for them: Example Game."],
                    "assignments": [{"library": str(self.root), "package": "com.example.game"}],
                    "steam_selections": [{"appid": appid, "name": "Example Game"}]}
            if "--yes" in args:
                return {"status": "ok", "result": {"state": "removed", "path": gone["root"], "digest": "c" * 64}}
            return {"status": "ok", "result": {"state": "planned", "digest": "c" * 64, "plan": plan}}

        ok = lambda tool, *a, **k: {"status": "ok", "result": next(
            e["describe"] for e in self.runtimes if e["root"] == str(tool))}
        with mock.patch("leptron.runtime.call", call), mock.patch("leptron.runtime.describe", ok), \
                mock.patch("leptron.runtime.verify", ok), mock.patch("leptron.discovery.trust_problem",
                                                                       lambda path: None), \
                mock.patch("leptron.application.profile_kind", lambda *a, **k: None):
            code, out, err = self.main("--json", "runtime", "remove", gone["root"], "--dry-run")
            self.assertEqual(code, 0, out + err)
            preview = json.loads(out)
            self.assertEqual(preview["plan"]["blockers"], [])
            self.assertEqual((preview["plan"]["switches"]["apps"], preview["plan"]["switches"]["shortcuts"]), ([], []))
            self.assertIn("Note: Steam shortcuts that use this Runtime will not start until another is chosen for "
                          "them: Example Game.", preview["summary"])
            self.steam_running()
            code, out, err = self.main("--json", "runtime", "remove", gone["root"], "--yes", "--expect",
                                       preview["digest"])
            self.assertEqual(code, 0, out + err)
        self.assertEqual(shortcuts.assignments(self.steam), {appid: gone["tool_id"]})
        self.assertEqual(json.loads((self.directory / "config.json").read_text())["preferred_runtime"]["tool_id"],
                         gone["tool_id"])
        self.assertEqual(sum("--yes" in args for args in calls), 1)

    def test_the_newest_capable_runtime_removes_another(self):
        from leptron import application
        found = {"runtimes": [
            {"root": f"/r/{name}", "state": "ready", "duplicate": False,
             "describe": {"version": version, "interface": {"major": 1, "minor": minor},
                          "capabilities": ["runtime-remove-other"]}}
            for name, version, minor in (("a", "v0.5.0-dev.66", 10), ("b", "v0.5.0-dev.67", 10),
                                         ("c", "v0.5.0-dev.64", 9), ("d", "v0.5.0-dev.68", 11))]}
        with mock.patch("leptron.discovery.trust_problem", lambda path: None):
            self.assertEqual(application.remover_for("/r/x", found)[0], "/r/d")
            found["runtimes"].pop()
            self.assertEqual(application.remover_for("/r/x", found)[0], "/r/b")

    def test_a_runtime_with_removal_switches_removes_an_older_one(self):
        # Interface 1.10: a Runtime that reports what to switch removes an
        # older one for it, even one that could remove itself.
        from steam_home import runtime_entry
        self.runtimes.append(runtime_entry("0.5.0-dev.42"))
        for entry in self.runtimes:
            entry.update(duplicate=False, path=entry["root"], registration=None)
            entry["describe"].update(root=entry["root"], image_id="i" + entry["tool_id"], base_id="b" * 64,
                                     capabilities=entry["describe"]["capabilities"]
                                     + ["runtime-dependencies", "runtime-remove-registered"])
        gone, newer = self.runtimes[0], self.runtimes[2]
        newer["describe"]["capabilities"] += ["runtime-remove-other", "runtime-remove-switches"]
        calls = []

        def call(tool, args, timeout):
            calls.append((tool, [str(arg) for arg in args]))
            return {"status": "ok", "result": {"state": "planned", "digest": "c" * 64, "plan": {
                "runtime": gone["root"], "tool_id": gone["tool_id"], "version": gone["version"],
                "registration": None, "blockers": []}}}

        ok = lambda tool, *a, **k: {"status": "ok", "result": next(
            e["describe"] for e in self.runtimes if e["root"] == str(tool))}
        with mock.patch("leptron.runtime.call", call), mock.patch("leptron.runtime.describe", ok), \
                mock.patch("leptron.discovery.trust_problem", lambda path: None):
            code, out, err = self.main("--json", "runtime", "remove", gone["root"], "--dry-run")
        self.assertEqual(code, 0, out + err)
        tool, args = calls[-1]
        self.assertEqual(tool, newer["root"])
        self.assertEqual(args[args.index("--target") + 1], gone["root"])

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

    def test_checked_add_replaces_the_tool_steam_keeps_after_its_own_removal(self):
        from leptron import steam_shortcuts as shortcuts

        def command(*args, expected=0):
            code, out, err = self.main("steam", *args, "--json")
            self.assertEqual(code, expected, out + err)
            return json.loads(out)

        args = ["add", "com.example.game", "--no-artwork", "--runtime", self.runtimes[0]["root"]]
        path = self.user / "config/shortcuts.vdf"
        app = command(*args, "--expect", command(*args, "--dry-run")["digest"])["appid"]
        registered = path.read_bytes()
        # "Remove from Steam" in Steam drops the shortcut and keeps the tool.
        path.write_bytes(b"\x00shortcuts\x00\x08\x08")
        config = self.steam / "config/config.vdf"
        config.write_text(shortcuts.with_mapping(config.read_text(), app, "lepton_removed"))
        preview = command(*args, "--dry-run")
        self.assertEqual(command(*args, "--expect", preview["digest"])["appid"], app)
        self.assertEqual(shortcuts.assignments(self.steam)[app], self.runtimes[0]["tool_id"])
        self.assertEqual(config.read_text().count('"{}"'.format(app)), 1)
        # The same AppID in an account's shortcuts, or unreadable shortcuts: not a leftover.
        path.write_bytes(registered)
        self.assertFalse(shortcuts.reusable_assignment(self.steam, app))
        path.write_bytes(b"broken")
        self.assertFalse(shortcuts.reusable_assignment(self.steam, app))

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
