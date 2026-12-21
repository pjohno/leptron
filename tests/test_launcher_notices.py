# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Leptron Launcher's notices and corresponding-source manifest stay consistent.

The full check (sources.py notices --check) needs the pinned source archives;
these checks need no network and guard the committed files against drift.
"""
import importlib.util
import json
import re
import unittest

from support import ROOT

APPIMAGE = ROOT / "gui/appimage"


def load(name):
    spec = importlib.util.spec_from_file_location("appimage_" + name, APPIMAGE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LauncherNotices(unittest.TestCase):
    def setUp(self):
        self.sources = load("sources")
        self.build = load("build")
        self.manifest = json.loads((APPIMAGE / "sources.json").read_text())

    def test_committed_notices_are_exactly_the_generated_set(self):
        expected = {name for name, _, _ in self.sources.COPIES}
        expected |= {"qt-6.11.3-third-party.txt", "cpython-3.13.18-incorporated-software.txt"}
        self.assertEqual({path.name for path in (APPIMAGE / "notices").iterdir()}, expected)

    def test_every_notice_comes_from_a_pinned_source(self):
        pinned = {entry["file"] for entry in self.manifest["archives"]}
        for _, source, _ in self.sources.COPIES:
            self.assertIn(source, pinned)
        for module in self.sources.QT_ATTRIBUTIONS:
            self.assertIn(f"{module}-everywhere-src-6.11.3.tar.xz", pinned)
        for entry in self.manifest["archives"] + self.manifest["alpine_aports"]:
            self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(entry["url"].startswith("https://"), entry["url"])

    def test_lgpl_sources_are_in_the_bundle(self):
        lgpl = {entry["name"] for entry in self.manifest["archives"] if entry["role"] == "lgpl"}
        self.assertEqual(lgpl, {"Qt Base", "Qt SVG", "Qt Wayland", "PySide6 and Shiboken6", "libfuse",
                                "AppImage type2-runtime"})

    def test_shipped_notices_name_only_files_that_exist(self):
        text = (APPIMAGE / "NOTICES.md").read_text()
        notices = {path.name for path in (APPIMAGE / "notices").iterdir()}
        for name in re.findall(r"`licenses/([^`*]+)`", text):
            self.assertIn(name, notices)
        for name in notices:
            self.assertIn(name, text + "".join(n for n, _, _ in self.sources.COPIES if n.endswith(".diff")),
                          "NOTICES.md does not mention " + name)

    def test_notices_name_the_source_bundle_of_the_version(self):
        text = self.build.notices_text("1.2.3")
        self.assertIn("Leptron-Launcher-1.2.3-sources.tar", text)
        self.assertIn("https://github.com/pjohno/leptron-sources/releases/tag/v1.2.3", text)
        self.assertNotIn("@SOURCES@", text)
        self.assertNotIn("@SOURCES@", self.build.notices_text(None))
        # Never pjohno/leptron itself: self-update checks every asset there.
        self.assertNotIn("pjohno/leptron/", text)
