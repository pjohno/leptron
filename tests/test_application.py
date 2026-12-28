# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Exercise independent Library lifecycle commands without a Lepton Runtime."""
import json
import os

from library_cases import catalogue_entry
from support import HomeTestCase

from leptron import discovery


class Application(HomeTestCase):
    def test_library_history_remembers_disconnected_and_replaced_identities(self):
        root = self.work / "Library"
        original = self.work / "Original"
        before = self.leptron_json("library", "create", root, "--json")["library"]["id"]
        self.leptron("library", "disconnect", check=0)
        root.rename(original)
        after = self.leptron_json("library", "create", root, "--json")["library"]["id"]
        history = json.loads((self.home / ".config/leptron/config.json").read_text())["known_libraries"]
        self.assertEqual(history, {before: str(root), after: str(root)})
        self.leptron("library", "use", original, check=0)
        history = json.loads((self.home / ".config/leptron/config.json").read_text())["known_libraries"]
        self.assertEqual(history, {before: str(original), after: str(root)})

    def check_launch_switches(self, directory, package):
        shown = self.leptron_json("config", "show", package, "--json")
        self.assertEqual((shown["video_hwaccel"], shown["gamepad_hotplug"]), (False, False))
        video = self.leptron_json("config", "video", package, "on", "--json")
        self.assertEqual((video["video_hwaccel"], video["gamepad_hotplug"]), (True, False))
        hotplug = self.leptron_json("config", "hotplug", package, "on", "--json")
        self.assertEqual((hotplug["video_hwaccel"], hotplug["gamepad_hotplug"]), (True, True))
        persisted = json.loads((directory / "config.json").read_text())
        self.assertEqual(persisted["launch_settings"], {"video_hwaccel": True, "gamepad_hotplug": True})
        app = self.leptron_json("list", "--json")["apps"][0]
        self.assertEqual((app["video_hwaccel"], app["gamepad_hotplug"]), (True, True))
        code, out, err = self.leptron("config", "show", package, check=0)
        self.assertIn("Hardware video decoding (experimental): on", out)
        self.assertIn("Controller hotplug (experimental): on", out)
        # Unknown switches the Runtime may add later are kept.
        persisted["launch_settings"]["later"] = 1
        (directory / "config.json").write_text(json.dumps(persisted))
        self.leptron_json("config", "video", package, "off", "--json")
        persisted = json.loads((directory / "config.json").read_text())
        self.assertEqual(persisted["launch_settings"], {"video_hwaccel": False, "gamepad_hotplug": True, "later": 1})
        self.leptron_json("config", "hotplug", package, "off", "--json")

    def test_unsaved_switches_show_what_the_runtime_does(self):
        root = self.work / "Library"
        self.leptron("library", "create", root, check=0)
        directory, config = catalogue_entry(root)
        package = config["package"]
        tool = self.work / "tv"
        tool.mkdir()
        hotplug = not discovery.keyboard_readable()
        both = ["video_hwaccel", "gamepad_hotplug"]

        def shown():
            data = self.leptron_json("config", "show", package, "--json")
            listed = self.leptron_json("list", "--json")["apps"][0]
            for key in both + ["default_switches"]:
                self.assertEqual(listed[key], data[key])
            return data["video_hwaccel"], data["gamepad_hotplug"], data["default_switches"]

        self.assertEqual(shown(), (False, False, both))
        config["preferred_runtime"] = {"path": str(tool), "tool_id": "lepton_tv"}
        (directory / "config.json").write_text(json.dumps(config))
        (tool / "BUNDLE.json").write_text("{}")
        self.assertEqual(shown(), (False, False, both))
        (tool / "BUNDLE.json").write_text('{"form_factor": "tv"}')
        self.assertEqual(shown(), (True, hotplug, both))
        out = self.leptron("config", "show", package, check=0)[1]
        self.assertIn("Hardware video decoding (experimental): on, the Runtime's default", out)
        # A saved switch wins, and saving one leaves the other to the Runtime.
        self.leptron("config", "video", package, "off", check=0)
        self.assertEqual(shown(), (False, hotplug, ["gamepad_hotplug"]))
        self.assertEqual(json.loads((directory / "config.json").read_text())["launch_settings"], {"video_hwaccel": False})
        # Damaged values are ignored, as the Runtime does.
        config.update(launch_settings={"video_hwaccel": "off"}, preferred_runtime={"path": 5})
        (directory / "config.json").write_text(json.dumps(config))
        self.assertEqual(shown(), (False, False, both))

    def test_share_is_explicit_and_storage_deduplicates_hardlinks(self):
        root = self.work / "Library"
        share = self.work / "Share"
        share.mkdir()
        self.leptron("library", "create", root, check=0)
        directory, config = catalogue_entry(root)
        package = config["package"]
        self.assertEqual(self.leptron_json("config", "show", package, "--json")["shared_folders"], {})
        self.assertEqual(self.leptron_json("config", "share", "--defaults", "--json")["defaults"][0], "Documents")
        configured = self.leptron_json("config", "share", package, "Example", share, "--json")
        self.assertTrue(configured["shared_folders"]["custom"][0]["read_only"])
        persisted = json.loads((directory / "config.json").read_text())
        self.assertEqual(persisted["future"], config["future"])
        explicit = self.leptron_json("config", "share", package, "Example", share, "--writable", "--json")
        self.assertFalse(explicit["shared_folders"]["custom"][0]["read_only"])
        self.assertEqual(self.leptron_json("profile", "list", "--kept", "--json")["profiles"], [])
        self.assertFalse(self.leptron_json("config", "show", package, "--json")["media_shared"])
        shared = self.leptron_json("config", "media", package, "on", "--json")
        self.assertTrue(shared["media_shared"])
        self.assertEqual(shared["shared_folders"]["defaults"], ["Music", "Pictures", "Videos"])
        self.assertEqual(len(shared["shared_folders"]["custom"]), 1)
        self.assertTrue(self.leptron_json("list", "--json")["apps"][0]["media_shared"])
        # Other standard folders are left as they are.
        persisted = json.loads((directory / "config.json").read_text())
        persisted["shared_folders"]["defaults"] = ["Documents:rw", "Music:rw"]
        (directory / "config.json").write_text(json.dumps(persisted))
        self.assertFalse(self.leptron_json("config", "show", package, "--json")["media_shared"])
        stopped = self.leptron_json("config", "media", package, "off", "--json")
        self.assertFalse(stopped["media_shared"])
        self.assertEqual(stopped["shared_folders"]["defaults"], ["Documents:rw"])
        self.leptron_json("config", "media", package, "on", "--json")
        self.leptron_json("config", "unshare", package, "Example", "--json")
        cleared = self.leptron_json("config", "media", package, "off", "--json")
        self.assertEqual(cleared["shared_folders"], {"custom": [], "defaults": ["Documents:rw"]})
        self.check_launch_switches(directory, package)
        apk = directory / (package + ".apk")
        os.link(apk, directory / "obb" / "other")
        report = self.leptron_json("storage", "--json")
        apk_bytes = next(item["bytes"] for item in report["items"] if item["kind"] == "apk")
        obb_bytes = next(item["bytes"] for item in report["items"] if item["kind"] == "obb")
        self.assertEqual(apk_bytes, apk.stat().st_blocks * 512)
        self.assertEqual(obb_bytes, (directory / "obb").stat().st_blocks * 512)
        self.assertGreater(self.leptron_json("storage", "free", "--json")["filesystem"]["free"], 0)

    def test_profile_details_are_scoped_and_distinguish_missing_evidence(self):
        root = self.work / "Library"
        marker = self.leptron_json("library", "create", root, "--json")["library"]
        _, config = catalogue_entry(root)
        profile = root / "compatdata" / config["package"]
        profile.mkdir(parents=True)
        (profile / "save").write_bytes(b"sample save")
        kept = root / "compatdata/org.example.kept"
        kept.mkdir()
        (kept / ".lepton-retained.json").write_text("{}")
        unsafe = root / "compatdata/org.example.link"
        unsafe.symlink_to(profile)
        result = self.leptron_json("profile", "list", "--details", "--json")
        self.assertEqual(result["library"], {"path": str(root), "id": marker["id"]})
        rows = {r["package"]: r for r in result["profiles"]}
        self.assertEqual(rows[kept.name]["kind"], "retained")
        self.assertIsNone(rows[unsafe.name]["size"])
        self.assertGreater(rows[config["package"]]["size"], 0)
        self.assertEqual(rows[profile.name]["identity"], [profile.stat().st_dev, profile.stat().st_ino])
        self.assertIsNone(result["backups"])
        # Data older launches left elsewhere is searched for only on request.
        self.assertIs(result["other_searched"], False)
        self.assertIs(self.leptron_json("profile", "list", "--json")["other_searched"], False)

    def test_checked_run_needs_explicit_runtime_and_matching_selection(self):
        from leptron import application
        root = self.work / "Library"
        self.leptron("library", "create", root, check=0)
        _, config = catalogue_entry(root)
        result = self.leptron_json("run", config["package"], "--expect", "0" * 64, "--json", check=3)
        self.assertEqual(result["reason"], "runtime-choice-required")
        chosen = (root, "fixture", (1, 2))
        desc = dict(tool_id="one", version="1", image_id="image")
        token = application.launch_token(chosen, config, None, "runtime", desc)
        for revised, candidate, runtime in (
                (dict(config, revision="other"), None, desc),
                (config, dict(config=config, rejected=None), desc),
                (config, None, dict(desc, image_id="changed"))):
            self.assertNotEqual(token, application.launch_token(chosen, revised, candidate, "runtime", runtime))

    def test_checked_stop_requires_unique_current_manageable_library_session(self):
        from argparse import Namespace
        from unittest.mock import patch
        from leptron import application, transactions
        root = self.work / "Library"
        chosen = root, "one", (1, 2)
        package = "org.example.game"
        row = dict(id="a"*64, state="running", manageable=True, data=str(root/"compatdata"/package))
        active = application.library_sessions(chosen, [row])
        token = active[0]["stop_token"]
        self.assertTrue(token)
        self.assertFalse(application.library_sessions(chosen, [dict(row, data=str(root/package))]))
        self.assertFalse(application.library_sessions(chosen, [dict(row, state="exited")]))
        for unsafe in ([row, row], [dict(row, manageable=False)], [dict(row, state="paused")]):
            self.assertIsNone(application.library_sessions(chosen, unsafe)[0]["stop_token"])
        args = Namespace(command="stop", app=package, expect=token)
        with patch.object(application, "session_runtime", return_value=("runtime", {})), \
                patch.object(transactions, "selection", return_value=chosen), \
                patch.object(transactions, "ensure_selected"), patch.object(application.runtime, "call") as call:
            call.return_value = dict(status="ok", result=dict(sessions=[dict(row, id="b"*64)]))
            with self.assertRaises(transactions.Refusal):
                application.sessions(args)
            call.assert_called_once_with("runtime", ["sessions"], 30)
            call.return_value = dict(status="ok", result=dict(sessions=[row]))
            self.assertEqual(application.sessions(args)["stopped"], [row["id"]])
            call.assert_called_with("runtime", ["stop", row["id"]], 120)

    def test_a_runtime_that_never_blocks_removal_is_the_preferred_remover(self):
        from leptron import application
        old = dict(capabilities=["runtime-remove-other", "runtime-remove-switches",
                                 "runtime-remove-leaves-references"], interface=dict(major=1, minor=11),
                   version="v0.5.0-dev.70")
        new = dict(capabilities=old["capabilities"] + [application.NEVER_BLOCKED],
                   interface=dict(major=1, minor=12), version="v0.5.0-dev.71")
        self.assertGreater(application.removal_rank(new)[:4], application.removal_rank(old)[:4])
