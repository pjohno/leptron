# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""A home with a Library app, a Steam folder and two Lepton Runtimes, for the
Steam shortcut and artwork tests."""
import contextlib
import io
import json
import os
from unittest import mock

from library_cases import catalogue_entry
from steam_cases import CONFIG_VDF
from support import HomeTestCase


def runtime_entry(version, gapps=False):
    tool_id = "lepton_x86_64_" + version.replace(".", "_").replace("-", "_")
    return {"root": "/runtimes/" + tool_id, "tool_id": tool_id, "version": "v" + version, "place": "steam",
            "state": "ready", "reason": None,
            "describe": {"tool_id": tool_id, "version": "v" + version, "steam_registered": True, "gapps": gapps,
                         "capabilities": ["launch", "launch-checked-revision", "library-profile",
                                          "profile-retention", "profile-other"]}}


class SteamHome(HomeTestCase):
    payload = b"current APK"

    def setUp(self):
        super().setUp()
        self.root = self.work / "Library"
        self.leptron("library", "create", self.root, check=0)
        self.directory, _ = catalogue_entry(self.root, payload=self.payload)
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
