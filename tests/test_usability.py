# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Phase 2e.7: completion, old command names, readable output, confirmation
and Steam shortcuts."""
import argparse
import json
import os
import struct
import zlib
from pathlib import Path
from unittest import mock

from library_cases import catalogue_entry
from steam_cases import CONFIG_VDF, FakeRuntimeCalls
from support import HomeTestCase, ROOT



class Completion(HomeTestCase):
    def complete(self, *words):
        code, out, err = self.leptron("__complete", *words, check=0)
        self.assertEqual(err, "")
        return out.splitlines()

    def test_commands_options_and_values(self):
        commands = self.complete("")
        for name in ("install", "run", "steam", "runtime", "completion", "uninstall"):
            self.assertIn(name, commands)
        self.assertNotIn("__complete", commands)
        self.assertEqual(self.complete("ru"), ["run", "runtime"])
        self.assertEqual(self.complete("steam", ""), ["add", "artwork", "list", "remove", "update"])
        self.assertIn("--delete-data", self.complete("uninstall", "--d"))
        self.assertEqual(self.complete("completion", "z"), ["zsh"])
        # help completes command names, never options.
        self.assertEqual(self.complete("help", "runtime", "u"), ["update", "use"])
        self.assertEqual(self.complete("--json", "vers"), ["version"])

    def test_paths_and_the_runtime_protocol(self):
        folder = self.work / "apks"
        (folder / "sub").mkdir(parents=True)
        for name in ("a.apk", "b.XAPK", "c.txt"):
            (folder / name).write_text("")
        prefix = str(folder) + "/"
        self.assertEqual(self.complete("install", prefix),
                         [prefix + "a.apk", prefix + "b.XAPK", prefix + "sub/"])
        self.assertEqual(self.complete("library", "use", prefix), [prefix + "sub/"])
        (folder / "lepton-x86_64-v0.5.0.tar.gz").write_text("")
        (folder / "lepton-x86_64-v0.5.0.tar.gz.sha256").write_text("")
        self.assertEqual(self.complete("runtime", "install", prefix),
                         [prefix + "lepton-x86_64-v0.5.0.tar.gz", prefix + "sub/"])
        # The Lepton Runtime's scripts call with --shell=bash and quoted words.
        quoted = "'" + prefix + "a"
        self.assertEqual(self.complete("--shell=bash", "install", quoted), [prefix + "a.apk"])
        self.assertEqual(self.complete("--", "install", prefix + "a"), [prefix + "a.apk"])

    def test_completion_never_fails(self):
        for words in (["no-such", "--x=", ""], ["run", "--runtime=", ""], ["\x7f\n"], ["--shell=fish"]):
            self.complete(*words)

    def test_scripts_are_marked_and_call_the_completer(self):
        for shell in ("bash", "zsh", "fish"):
            code, out, err = self.leptron("completion", shell, check=0)
            self.assertIn("LEPTRON_COMPLETION=1", out)
            self.assertIn("leptron __complete", out)


class OldNames(HomeTestCase):
    def test_old_names_print_their_replacement(self):
        for old, new in (("add-to-steam", "leptron steam add"), ("remove-from-steam", "leptron steam remove"),
                         ("forget", "leptron library disconnect"), ("apply", "leptron update APP --now")):
            code, out, err = self.leptron(old, "com.example", check=2)
            self.assertIn("'{}' is now '{}".format(old, new), err)
            self.assertEqual(out, "")


class Output(HomeTestCase):
    def setUp(self):
        super().setUp()
        self.root = self.work / "Library"
        self.leptron("library", "create", self.root, check=0)
        catalogue_entry(self.root)

    def test_steam_list_without_steam_says_nothing_was_listed(self):
        code, out, err = self.leptron("steam", "list", check=3)
        self.assertIn("Steam shortcuts not listed", err)
        self.assertNotIn("not changed", err)

    def test_list_is_a_table(self):
        code, out, err = self.leptron("list", check=0)
        rows = [line.split("\t") for line in out.splitlines()]
        self.assertEqual(rows[0], ["Name", "Package ID", "Version", "Lepton Runtime", "Steam"])
        self.assertEqual(rows[1], ["Example Game", "com.example.game", "One (1)", "not chosen", "-"])
        self.assertNotIn("recorded revisions", out)
        code, out, err = self.leptron("list", "--long", check=0)
        self.assertIn("Android installation unknown", out)

    def test_narrow_tables_keep_package_ids_whole(self):
        from leptron import ui
        rows = [("Name", "Package ID", "Version"),
                ("A very long application name indeed", "com.example.a.very.long.package", "1.2.3-beta (123456789)")]
        lines = ui.columns(rows, width=70)
        self.assertIn("com.example.a.very.long.package", lines[1])
        self.assertLessEqual(max(len(line) for line in lines), 70)
        self.assertIn("…", lines[1])

    def test_info_explains_the_app(self):
        code, out, err = self.leptron("info", "com.example.game", check=0)
        self.assertIn("Example Game (com.example.game)", out)
        self.assertIn("Installed:        not yet", out)
        self.assertIn("leptron runtime use R --app com.example.game", out)
        self.assertNotIn("Live state", out)


class Confirmation(HomeTestCase):
    def args(self, **values):
        base = dict(dry_run=False, expect=None, yes=False, json=True)
        base.update(values)
        return argparse.Namespace(**base)

    def test_yes_alone_confirms_and_expect_still_checks(self):
        from leptron import transactions
        result = {"plan": "abc", "package": "com.example.game"}
        self.assertTrue(transactions.confirm(self.args(yes=True), result, True))
        self.assertTrue(transactions.confirm(self.args(), result, False))
        self.assertFalse(transactions.confirm(self.args(dry_run=True, yes=True), result, True))
        with self.assertRaises(transactions.Refusal) as caught:
            transactions.confirm(self.args(), result, True)
        self.assertEqual(caught.exception.reason, "confirmation-required")
        self.assertIn("--yes", str(caught.exception))
        with self.assertRaises(transactions.Refusal) as caught:
            transactions.confirm(self.args(yes=True, expect="other"), result, True)
        self.assertEqual(caught.exception.reason, "plan-changed")

    def test_unverified_signature_is_explained(self):
        from leptron import transactions
        self.assertIn("apksigner", transactions.UNVERIFIED)


class SteamShortcuts(HomeTestCase):
    def setUp(self):
        super().setUp()
        self.steam = self.work / "Steam"
        self.user = self.steam / "userdata/12345678"
        (self.user / "config").mkdir(parents=True)
        (self.steam / "config").mkdir(parents=True)
        (self.steam / "config/config.vdf").write_text(CONFIG_VDF)
        (self.steam / "config/loginusers.vdf").write_text(
            '"users"\n{\n\t"76561198000000000"\n\t{\n\t\t"AccountName"\t\t"player"\n'
            '\t\t"PersonaName"\t\t"Player One"\n\t}\n}\n')
        self.target = self.work / "Library/com.example.game/com.example.game.apk"
        self.target.parent.mkdir(parents=True)
        self.target.write_bytes(b"apk")
        self.proc = self.work / "proc"
        self.proc.mkdir()
        patcher = mock.patch.dict(os.environ, {"LEPTRON_PROC_ROOT": str(self.proc)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_add_list_and_remove(self):
        from leptron import steam_shortcuts as shortcuts
        accounts = shortcuts.users(self.steam)
        self.assertEqual([user.name for user, _ in accounts], ["12345678"])
        user, _ = shortcuts.select_user(self.steam)
        changes, details = shortcuts.plan_add(self.steam, user, self.target, "Example Game", "lepton_x86_64_t")
        expected = zlib.crc32('"{}"Example Game'.format(self.target).encode()) | 0x80000000
        self.assertEqual(details["appid"], expected)
        shortcuts.write(changes)
        data = (self.user / "config/shortcuts.vdf").read_bytes()
        self.assertTrue(data.startswith(b"\x00shortcuts\x00\x000\x00\x02appid\x00" + struct.pack("<I", expected)))
        self.assertTrue(data.endswith(b"\x08\x08"))
        self.assertTrue((self.steam / "config/config.vdf.leptron-backup").is_file())
        self.assertEqual(shortcuts.assignments(self.steam), {expected: "lepton_x86_64_t"})
        rows, complete = shortcuts.listing(self.steam, {self.target: "com.example.game"})
        self.assertTrue(complete)
        self.assertEqual([(row["package"], row["appid"], row["name"], row["tool"]) for row in rows],
                         [("com.example.game", expected, "Example Game", "lepton_x86_64_t")])
        with self.assertRaises(shortcuts.SteamError) as caught:
            shortcuts.plan_add(self.steam, user, self.target, "Other name", "lepton_x86_64_t")
        self.assertEqual(caught.exception.reason, "already-in-steam")
        changes, removed = shortcuts.plan_remove(self.steam, self.target)
        self.assertEqual([row["appid"] for row in removed], [expected])
        shortcuts.write(changes)
        self.assertEqual(shortcuts.listing(self.steam, {self.target: "com.example.game"})[0], [])
        self.assertEqual(shortcuts.assignments(self.steam), {})
        self.assertIn('"AutoUpdateWindowEnabled"', (self.steam / "config/config.vdf").read_text())

    def test_nothing_is_written_while_steam_runs(self):
        from leptron import steam_shortcuts as shortcuts
        user, _ = shortcuts.select_user(self.steam)
        changes, _ = shortcuts.plan_add(self.steam, user, self.target, "Example Game", "lepton_x86_64_t")
        process = self.proc / "4242"
        process.mkdir()
        (process / "comm").write_text("steam\n")
        before = (self.steam / "config/config.vdf").read_bytes()
        with self.assertRaises(shortcuts.SteamError) as caught:
            shortcuts.write(changes)
        self.assertEqual(caught.exception.reason, "steam-running")
        self.assertFalse((self.user / "config/shortcuts.vdf").exists())
        self.assertEqual((self.steam / "config/config.vdf").read_bytes(), before)

    def test_a_file_changed_after_planning_is_refused(self):
        from leptron import steam_shortcuts as shortcuts
        user, _ = shortcuts.select_user(self.steam)
        changes, _ = shortcuts.plan_add(self.steam, user, self.target, "Example Game", "lepton_x86_64_t")
        (self.steam / "config/config.vdf").write_text(CONFIG_VDF + "\n")
        with self.assertRaises(shortcuts.SteamError) as caught:
            shortcuts.write(changes)
        self.assertEqual(caught.exception.reason, "steam-changed")
        self.assertFalse((self.user / "config/shortcuts.vdf").exists())

    def test_several_accounts_need_a_choice(self):
        from leptron import steam_shortcuts as shortcuts
        (self.steam / "userdata/87654321/config").mkdir(parents=True)
        with self.assertRaises(shortcuts.SteamError):
            shortcuts.select_user(self.steam)
        user, _ = shortcuts.select_user(self.steam, "87654321")
        self.assertEqual(user.name, "87654321")


class RuntimeFlows(HomeTestCase):
    def setUp(self):
        super().setUp()
        self.root = self.work / "Library"
        self.leptron("library", "create", self.root, check=0)
        catalogue_entry(self.root)
        self.old = str(self.work / "Steam/steamapps/compatdata/2630313801")
        row = {"path": self.old, "origin": "steam", "appid": 2630313801, "exists": True, "made_by": None,
               "supported": False, "size": 4096}
        self.fake = FakeRuntimeCalls([row])
        environment = {key: value for key, value in os.environ.items() if not key.startswith("XDG_")}
        environment["HOME"] = str(self.home)
        for patcher in (mock.patch.dict(os.environ, environment, clear=True),
                        mock.patch("leptron.runtime.call", self.fake),
                        mock.patch("leptron.application.session_runtime",
                                   lambda capability, wanted=None: ("/fake", {"capabilities": [capability]}))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def main(self, *argv):
        import contextlib
        import io
        from leptron import cli
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main([str(arg) for arg in argv])
        return code, out.getvalue(), err.getvalue()

    def applied(self):
        return [call[:2] for call in self.fake.calls if "--yes" in call]

    def test_backup_size_retries_partial_counts_in_podman(self):
        from leptron import application
        folder = self.root / ".lepton/backups/com.example.game/save"
        folder.mkdir(parents=True)
        item = {"id": "com.example.game/save", "path": str(folder)}
        with mock.patch("leptron.application.subprocess.run", side_effect=[
                mock.Mock(returncode=1, stdout=b"4096 partial"),
                mock.Mock(returncode=0, stdout=b"2345678 complete")]) as run:
            self.assertEqual(application.backup_size(self.root, item), 2345678)
            self.assertEqual(run.call_args.args[0][:3], ["podman", "unshare", "du"])

    def test_backup_size_is_the_runtimes_own_size_when_it_hard_links(self):
        # #79: du would count the installed app the backup shares with the profile.
        from leptron import application
        folder = self.root / ".lepton/backups/com.example.game/save"
        folder.mkdir(parents=True)
        item = {"id": "com.example.game/save", "path": str(folder), "own_bytes": 31 << 20}
        with mock.patch("leptron.application.subprocess.run") as run:
            self.assertEqual(application.backup_size(self.root, item), 31 << 20)
            run.assert_not_called()
        for bad in (None, -1, "31", True):
            with mock.patch("leptron.application.allocated_size", return_value=7) as measured:
                self.assertEqual(application.backup_size(self.root, dict(item, own_bytes=bad)), 7)
                measured.assert_called_once()

    def test_migrate_can_share_downloads_with_a_runtime_that_supports_it(self):
        from leptron import application
        wanted = []
        with mock.patch("leptron.application.session_runtime",
                        lambda capability, wanted_runtime=None: wanted.append(capability) or
                        ("/fake", {"capabilities": [capability]})), \
             mock.patch("leptron.runtime.call", return_value={"status": "ok", "result": {"plan": {}}}) as call:
            code, out, err = self.main("profile", "migrate", "com.example.game", "--link-downloads", "--json")
            self.assertEqual(code, 0, err)
            self.assertEqual(wanted, ["migrate-link-downloads"])
            self.assertIn("--link-downloads", call.call_args.args[1])
            wanted.clear()
            code, out, err = self.main("profile", "migrate", "com.example.game", "--json")
            self.assertEqual(wanted, ["migrate"])
            self.assertNotIn("--link-downloads", call.call_args.args[1])

    def test_backup_table_keeps_deletable_ids_and_json_details(self):
        ids = ["com.example.game/20261219T140000+0000-" + suffix for suffix in ("abc12345", "abc12346")]
        backups = [dict(id=key, path=str(self.root / ".lepton/backups" / key), time="2026-12-19T14:00:00+00:00", reason=reason, runtime={"base_id": "hidden"})
                   for key, reason in zip(ids, ("manual backup", "before migration"))]
        folder = Path(backups[0]["path"])
        folder.mkdir(parents=True)
        (folder / "save").write_bytes(os.urandom(2_000_000))
        with mock.patch("leptron.runtime.call", return_value={"status": "ok", "result": {"backups": backups}}) as call:
            code, out, err = self.main("profile", "backups", "com.example.game")
            self.assertEqual(code, 0, err)
            self.assertEqual(call.call_args.args[1][-2:], ["--package", "com.example.game"])
            self.assertEqual(out.splitlines()[:3], ["Backup ID\tKind\tSize\tCreated (UTC)",
                ids[0] + "\tManual\t2.0 MB\t2026-12-19 14:00", ids[1] + "\tMigration\t?\t2026-12-19 14:00"])
            self.assertNotIn("hidden", out)
            self.assertIn("leptron profile delete-backup BACKUP_ID", out)
            self.assertIn("leptron profile restore BACKUP_ID", out)
            with mock.patch("leptron.cli.sys.stdout") as terminal:
                from leptron import cli
                terminal.isatty.return_value = True
                with mock.patch("shutil.get_terminal_size", return_value=os.terminal_size((70, 24))):
                    narrow = cli.backup_list_text({"backups": [dict(row, size=2000000) for row in backups]})
                self.assertIn("2.0 MB", narrow)
                for key in ids:
                    self.assertIn(key, narrow)
            code, out, err = self.main("profile", "backups", "--json")
            self.assertEqual(json.loads(out)["backups"], backups)
            call.return_value["result"]["backups"] = []
            self.assertEqual(self.main("profile", "backups")[1].strip(), "No App Profile backups.")

    def test_uninstall_without_yes_changes_nothing_and_says_how(self):
        code, out, err = self.main("uninstall", "com.example.game", "--delete-data")
        self.assertEqual(code, 0, err)
        self.assertIn("Also deleted: Steam shortcut data, AppID 2630313801 (from before v0.5.0", out)
        self.assertIn("Run the command again with --yes", out)
        self.assertEqual(self.applied(), [])

    def test_uninstall_delete_data_with_yes_removes_the_other_data_first(self):
        code, out, err = self.main("uninstall", "com.example.game", "--delete-data", "--yes")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.applied(), [["profile-other", "remove"], ["profile-retention", "uninstall-delete"]])

    def test_remove_by_app_previews_then_deletes_only_selected_kind(self):
        for kind, command in (("canonical", ["profile-retention", "remove-canonical"]),
                              ("other", ["profile-other", "remove"])):
            self.fake.calls.clear()
            args = ("profile", "remove", "com.example.game", kind)
            code, out, err = self.main(*args)
            self.assertEqual(code, 0, err)
            self.assertIn("Permanently delete", out)
            self.assertEqual(self.applied(), [])
            code, out, err = self.main(*args, "--yes")
            self.assertEqual(code, 0, err)
            self.assertEqual(self.applied(), [command])

    def test_unverified_canonical_removal_previews_then_deletes(self):
        args = ("profile", "remove", "com.example.game", "canonical", "--unverified")
        code, out, err = self.main(*args)
        self.assertEqual(code, 0, err)
        self.assertIn("No Runtime can confirm who made it", out)
        self.assertEqual(self.applied(), [])
        code, out, err = self.main(*args, "--yes")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.applied(), [["profile-retention", "remove-unverified"]])
        call = self.fake.calls[-1]
        self.assertEqual(call[call.index("--package") + 1], "com.example.game")
        code, _, err = self.main("profile", "remove", "com.example.game", "other", "--unverified")
        self.assertNotEqual(code, 0)
        self.assertIn("only applies to 'canonical'", err)
        code, _, err = self.main("profile", "remove", "../escape", "canonical", "--unverified")
        self.assertNotEqual(code, 0)
        self.assertEqual(len(self.applied()), 1)

    def test_unknown_ownership_refusal_names_the_unverified_removal(self):
        refusal = {"status": "refused", "reason": "profile-ownership-unknown", "source": "runtime",
                   "message": "Confirm the canonical App Profile ownership in Runtime inspection.", "exit_code": 3,
                   "result": {"status": "refused", "reason": "profile-ownership-unknown"}}
        with mock.patch("leptron.runtime.call", return_value=refusal):
            code, out, err = self.main("profile", "remove", "com.example.game", "canonical", "--json")
        self.assertEqual(code, 3)
        reply = json.loads(out)
        self.assertEqual(reply["reason"], "profile-ownership-unknown")
        self.assertIn("leptron profile remove com.example.game canonical --unverified", reply["message"])

    def test_damaged_retained_record_refusal_names_the_unverified_removal(self):
        refusal = {"status": "refused", "reason": "retained-identity", "source": "runtime", "exit_code": 3,
                   "message": "The retained profile record does not match the connected data.",
                   "result": {"status": "refused", "reason": "retained-identity"}}
        with mock.patch("leptron.runtime.call", return_value=refusal):
            code, out, _ = self.main("profile", "remove", "com.example.game", "--json")
        self.assertEqual(code, 3)
        self.assertIn("leptron profile remove com.example.game canonical --unverified", json.loads(out)["message"])

    def test_uninstall_falls_back_when_the_preferred_runtime_is_gone(self):
        from leptron import application, transactions

        def chooser(capability, wanted=None):
            if wanted:
                raise transactions.Refusal("not-found", "No Lepton Runtime called '{}' was found.".format(wanted))
            return "/fake", {"capabilities": [capability]}

        path = self.root / "com.example.game/config.json"
        config = json.loads(path.read_text())
        config["preferred_runtime"] = {"tool_id": "lepton_gone", "path": "/gone"}
        path.write_text(json.dumps(config))
        with mock.patch("leptron.application.session_runtime", chooser):
            code, out, err = self.main("uninstall", "com.example.game", "--keep-data", "--yes")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(self.applied(), [["profile-retention", "uninstall"]])
            code, out, err = self.main("uninstall", "com.example.game", "--keep-data", "--runtime", "named", "--json")
            self.assertEqual(json.loads(out)["reason"], "not-found")

    def test_profile_remove_takes_any_other_data_path(self):
        code, out, err = self.main("profile", "remove", self.old, "--yes")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.applied(), [["profile-other", "remove"]])
        removal = next(call for call in self.fake.calls if "--yes" in call)
        self.assertEqual(removal[removal.index("--profile") + 1], self.old)

    def test_reset_all_without_a_profile_deletes_the_other_data(self):
        code, out, err = self.main("reset", "com.example.game", "--all", "--yes")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.applied(), [["profile-other", "remove"]])


class RuntimeCase(HomeTestCase):
    def setUp(self):
        super().setUp()
        self.root = self.work / "Library"
        self.leptron("library", "create", self.root, check=0)
        self.directory, _ = catalogue_entry(self.root)
        environment = {key: value for key, value in os.environ.items() if not key.startswith("XDG_")}
        environment["HOME"] = str(self.home)
        patcher = mock.patch.dict(os.environ, environment, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def entry(self, version):
        root = str(self.work / ("lepton_x86_64_" + version))
        return {"root": root, "tool_id": "lepton_x86_64_" + version, "version": "v" + version, "place": "standalone",
                "describe": {"tool_id": "lepton_x86_64_" + version}}


class RuntimeChoice(RuntimeCase):
    def test_missing_preference_uses_available_runtime_for_run_only(self):
        from leptron import application, transactions
        only = self.entry("0.5.0-dev.41")
        args = argparse.Namespace(command="run", json=True)
        config = {"preferred_runtime": {"tool_id": "gone"}}
        with mock.patch("leptron.application.usable", return_value=[only]), \
                mock.patch("leptron.application.session_runtime", side_effect=[
                    transactions.Refusal("not-found", "missing"), ("tool", {}), ("explicit", {})]) as select, \
                mock.patch("leptron.application.remember_runtime") as save:
            application.app_runtime(config, None, "launch-checked-revision", args, "com.example.game")
            select.assert_called_with("launch-checked-revision", only["root"])
            save.assert_not_called()
            application.app_runtime(config, "explicit", "launch-checked-revision", args, "com.example.game")
            select.assert_called_with("launch-checked-revision", "explicit")

    def test_every_ready_runtime_can_be_chosen_and_says_why_it_may_stop(self):
        import contextlib
        import io
        from leptron import cli, runtime
        needed = ["launch-checked-revision", "launch-json", "launch-remembers-runtime"]
        rows = []
        for version in ("0.5.0-dev.51", "0.5.0-dev.60"):
            row = self.entry(version)
            row["describe"]["capabilities"] = needed
            row.update(state="ready", duplicate=False, reason=None)
            rows.append(row)
        answers = {rows[0]["root"]: runtime.outcome(rows[0]["root"], "ok", source="runtime", result={}),
                   rows[1]["root"]: runtime.outcome(rows[1]["root"], "refused", "migration-required",
                                                    "Migrate first", source="runtime")}
        found = {"steam": {}, "runtimes": rows, "notes": []}
        out = io.StringIO()
        with mock.patch("leptron.discovery.discover", return_value=found), \
                mock.patch("leptron.runtime.call", side_effect=lambda tool, *rest: answers[tool]), \
                contextlib.redirect_stdout(out):
            cli.cmd_runtime_list(argparse.Namespace(app=self.directory.name, json=True, all=False))
        listed = {row["root"]: row for row in json.loads(out.getvalue())["runtimes"]}
        self.assertTrue(all(len(row["launch_token"]) == 64 for row in listed.values()))
        self.assertEqual(listed[rows[1]["root"]]["app_profile"]["reason"], "migration-required")

    def test_run_waits_for_android_before_saving_a_first_choice(self):
        from leptron import application
        only = self.entry("0.5.0-dev.52")
        only["describe"]["capabilities"] = ["launch-remembers-runtime"]
        with mock.patch("leptron.application.usable", return_value=[only]), \
                mock.patch("leptron.application.session_runtime", return_value=(only["root"], {})), \
                mock.patch("leptron.application.remember_runtime") as save:
            application.app_runtime({}, None, "launch-checked-revision", argparse.Namespace(command="run"),
                                    "com.example.game")
            save.assert_not_called()

    def test_the_only_runtime_is_chosen_and_saved(self):
        from leptron import application
        only = self.entry("0.5.0-dev.41")
        args = argparse.Namespace(json=True)
        import contextlib
        import io
        told = io.StringIO()
        with mock.patch("leptron.application.usable", lambda capability: [only]), \
                mock.patch("leptron.application.session_runtime", lambda capability, wanted=None: (wanted, {})), \
                contextlib.redirect_stderr(told):
            tool, _ = application.app_runtime({}, None, "launch-checked-revision", args, "com.example.game")
        self.assertIn("will use Lepton Runtime 0.5.0-dev.41", told.getvalue())
        self.assertEqual(tool, only["root"])
        saved = json.loads((self.directory / "config.json").read_text())["preferred_runtime"]
        self.assertEqual(saved, {"path": only["root"], "tool_id": only["tool_id"]})

    def test_several_runtimes_without_a_terminal_are_listed(self):
        from leptron import application, transactions
        found = [self.entry("0.5.0-dev.41"), self.entry("0.5.0-dev.42")]
        with mock.patch("leptron.application.usable", lambda capability: found):
            with self.assertRaises(transactions.Refusal) as caught:
                application.app_runtime({}, None, "launch-checked-revision", argparse.Namespace(json=True),
                                        "com.example.game")
        self.assertEqual(caught.exception.reason, "runtime-choice-required")
        self.assertIn("0.5.0-dev.41, 0.5.0-dev.42", str(caught.exception))
        self.assertNotIn("preferred_runtime", json.loads((self.directory / "config.json").read_text()))


class GoogleApps(RuntimeCase):
    """An app keeps the kind of Runtime (with or without Google apps) its
    App Profile was made with; sign-in is a launch of the app's own profile."""

    def runtime_rows(self):
        needed = ["launch-checked-revision", "launch-json", "launch-remembers-runtime", "launch-google-sign-in"]
        rows = []
        for version, gapps in (("0.5.0-dev.60", True), ("0.5.0-dev.61", False)):
            row = self.entry(version)
            row["describe"].update(capabilities=needed, gapps=gapps)
            row.update(state="ready", duplicate=False, reason=None)
            rows.append(row)
        return rows

    def listed(self, made_with):
        import contextlib
        import io
        from leptron import cli, runtime
        rows = self.runtime_rows()
        found = {"steam": {}, "runtimes": rows, "notes": []}
        out = io.StringIO()
        with mock.patch("leptron.discovery.discover", return_value=found), \
                mock.patch("leptron.runtime.call",
                           side_effect=lambda tool, *rest: runtime.outcome(tool, "ok", source="runtime", result={})), \
                mock.patch("leptron.application.profile_kind",
                           return_value=None if made_with is None else {"gapps": made_with}), \
                contextlib.redirect_stdout(out):
            cli.cmd_runtime_list(argparse.Namespace(app=self.directory.name, json=True, all=False))
        data = json.loads(out.getvalue())
        return data, {row["describe"]["gapps"]: row for row in data["runtimes"]}

    def test_a_new_app_may_use_any_runtime(self):
        data, rows = self.listed(None)
        self.assertIsNone(data["application"]["google_apps"])
        self.assertTrue(all(len(row["launch_token"]) == 64 for row in rows.values()))

    def test_the_other_kind_of_runtime_is_listed_but_not_offered(self):
        for made_with in (True, False):
            with self.subTest(made_with=made_with):
                data, rows = self.listed(made_with)
                self.assertIs(data["application"]["google_apps"], made_with)
                self.assertEqual(len(rows[made_with]["launch_token"]), 64)
                other = rows[not made_with]
                self.assertNotIn("launch_token", other)
                self.assertEqual(other["app_profile"]["reason"], "profile-google-apps")
                self.assertIn("delete its App Profile first", other["app_profile"]["message"])
                self.assertIn("leptron profile remove", other["app_profile"]["message"])

    def test_a_first_choice_offers_only_the_same_kind(self):
        from leptron import application
        rows = self.runtime_rows()
        with mock.patch("leptron.application.usable", return_value=rows), \
                mock.patch("leptron.application.profile_kind", return_value={"gapps": False}), \
                mock.patch("leptron.application.session_runtime", lambda capability, wanted=None: (wanted, {})), \
                mock.patch("leptron.ui.say"):
            tool, _ = application.app_runtime({}, None, "launch-checked-revision", argparse.Namespace(json=True),
                                              "com.example.game")
        self.assertEqual(tool, rows[1]["root"])

    def test_conflict_needs_both_sides_known(self):
        from leptron import application, transactions
        config = {"name": "Game"}
        for made_with, gapps in ((None, True), (True, None), (True, True), (False, False)):
            self.assertIsNone(application.kind_conflict(config, "com.example.game", {"gapps": made_with},
                                                        {"gapps": gapps}))
        with self.assertRaises(transactions.Refusal) as caught:
            application.require_same_kind(config, "com.example.game", {"gapps": True}, {"gapps": False})
        self.assertEqual(caught.exception.reason, "profile-google-apps")
        self.assertIn("Game's data was made with a Lepton Runtime with Google apps", str(caught.exception))

    def test_standard_and_tv_data_stay_apart(self):
        from leptron import application
        standard, tv = {"gapps": False, "image_id": "a"}, {"gapps": False, "form_factor": "tv", "image_id": "b"}
        phone = {"gapps": False, "form_factor": "phone", "image_id": "old"}
        self.assertIsNone(application.kind_conflict({}, "com.example.game", phone, standard))
        self.assertIsNone(application.kind_conflict({}, "com.example.game", dict(tv, image_id="old"), tv))
        reason, message = application.kind_conflict({"name": "Game"}, "com.example.game", phone, tv)
        self.assertEqual(reason, "profile-form-factor")
        self.assertIn("Game's data was made with a standard Lepton Runtime", message)
        reason, message = application.kind_conflict({}, "com.example.game", tv, standard)
        self.assertEqual(reason, "profile-form-factor")
        self.assertIn("an Android TV Lepton Runtime", message)
        # The same image is the same kind, whatever an old profile record lacks.
        self.assertIsNone(application.kind_conflict({}, "com.example.game", dict(phone, image_id="b"), tv))

    def test_the_kind_comes_from_the_profile_record(self):
        from leptron import application, library_format as fmt
        package = "com.example.game"
        (self.root / fmt.PROFILES / package).mkdir(parents=True, exist_ok=True)
        for pin, kind in (({"gapps": False}, "phone"), ({"gapps": False, "form_factor": "tv"}, "tv"), (None, None)):
            reply = {"status": "ok", "result": {"metadata": {"runtime": pin}}}
            with mock.patch("leptron.application.session_runtime", return_value=("/rt", {})), \
                    mock.patch("leptron.runtime.call", return_value=reply):
                found = application.profile_kind(self.root, package)
            self.assertEqual((found or {}).get("form_factor"), kind)

    def test_runtime_use_refuses_the_other_kind(self):
        from leptron import application, transactions
        tool = str(self.work / "lepton_x86_64_vanilla")
        args = argparse.Namespace(new_apps=False, app=self.directory.name, default=False, runtime=tool)
        with mock.patch("leptron.application.session_runtime",
                        return_value=(tool, {"tool_id": "vanilla", "gapps": False, "capabilities": []})), \
                mock.patch("leptron.application.profile_kind", return_value={"gapps": True}):
            with self.assertRaises(transactions.Refusal) as caught:
                application.set_runtime(args)
        self.assertEqual(caught.exception.reason, "profile-google-apps")
        self.assertNotIn("preferred_runtime", json.loads((self.directory / "config.json").read_text()))

    def sign_in(self, desc, made_with=None):
        import contextlib
        from leptron import application
        package = "com.example.game"
        config = {"package": package, "revision": "r1", "preferred_runtime": {"tool_id": "t"}}
        chosen = (self.root, "library-id")

        @contextlib.contextmanager
        def locked(*_args, **_kwargs):
            yield self.root

        args = argparse.Namespace(command="run", app=package, runtime="/rt", expect=None, json=False,
                                  google_sign_in=True)
        with mock.patch("leptron.application.app_config", return_value=(chosen, package, config, Path("app.apk"))), \
                mock.patch("leptron.application.app_runtime", return_value=("/rt", desc)), \
                mock.patch("leptron.transactions.locked", locked), \
                mock.patch("leptron.library_format.load_app", return_value=(None, config, Path("app.apk"))), \
                mock.patch("leptron.library_format.load_candidate", return_value=None), \
                mock.patch("leptron.runtime.entry_point", return_value=("/rt/lepton-runtime", None)), \
                mock.patch("leptron.application.profile_kind",
                           return_value=None if made_with is None else {"gapps": made_with}), \
                mock.patch("leptron.application.remember_runtime") as save, \
                mock.patch("subprocess.call", return_value=0) as call:
            code = application.launch(args)
        return code, call, save

    def test_sign_in_launches_the_apps_profile_and_keeps_its_runtime(self):
        desc = {"tool_id": "gapps", "gapps": True, "capabilities": ["launch-google-sign-in"]}
        code, call, save = self.sign_in(desc)
        self.assertEqual(code, 0)
        command = call.call_args[0][0]
        self.assertEqual(command[:4], ["/rt/lepton-runtime", "launch", "--package", "com.example.game"])
        self.assertIn("--google-sign-in", command)
        self.assertEqual(command[-2:], ["--", "app.apk"])
        save.assert_called_once()
        self.assertEqual(save.call_args[0][1]["root"], "/rt")

    def test_sign_in_refusals_start_nothing(self):
        from leptron import transactions
        cases = ((("runtime-without-google-play", {"tool_id": "v", "gapps": False,
                                                    "capabilities": ["launch-google-sign-in"]}, None)),
                 (("runtime-capability", {"tool_id": "old", "gapps": True, "capabilities": []}, None)),
                 (("profile-google-apps", {"tool_id": "g", "gapps": True,
                                           "capabilities": ["launch-google-sign-in"]}, False)))
        for reason, desc, made_with in cases:
            with self.subTest(reason=reason):
                with self.assertRaises(transactions.Refusal) as caught:
                    self.sign_in(desc, made_with)
                self.assertEqual(caught.exception.reason, reason)

    def test_google_device_id_asks_the_runtime(self):
        from leptron import application, runtime
        package = "com.example.game"
        args = argparse.Namespace(profile_command="google-id", app=package, runtime=None, json=True)
        chosen = (self.root, "library-id")
        with mock.patch("leptron.application.app_config", return_value=(chosen, package, {}, None)), \
                mock.patch("leptron.transactions.selection", return_value=(self.root, "library-id", None)), \
                mock.patch("leptron.application.session_runtime", return_value=("/rt", {})) as select, \
                mock.patch("leptron.runtime.call", return_value=runtime.outcome(
                    "/rt", "ok", source="runtime", result={"device_id": "3870000000000000000"})) as call:
            result = application.profiles(args)
        select.assert_called_once_with("google-device-id", None)
        self.assertEqual(call.call_args[0][1], ["google-device-id", "--profile", self.root / "compatdata" / package])
        self.assertEqual(result["device_id"], "3870000000000000000")
