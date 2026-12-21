# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Leptron Launcher's notices and corresponding-source manifest stay consistent.

The full check (sources.py notices --check) needs the pinned source archives;
these checks need no network and guard the committed files against drift.
"""
import hashlib
import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path

from support import ROOT
from leptron import self_releases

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
        expected |= set(self.sources.change_notices(self.manifest))
        self.assertEqual({path.name for path in (APPIMAGE / "notices").iterdir()}, expected)

    def test_change_notices_match_the_committed_files(self):
        # Generated only from sources.json: checkable without the source archives.
        notices = self.sources.change_notices(self.manifest)
        self.assertEqual(set(notices), {"libfuse-3.15.0-CHANGES.txt"})
        for name, content in notices.items():
            self.assertEqual((APPIMAGE / "notices" / name).read_bytes(), content)
        (entry,) = self.manifest["modifications"]
        self.assertEqual(entry["leptron_changes"], "none")
        self.assertEqual(entry["patch"], "patches/libfuse/mount.c.diff")
        self.assertEqual(hashlib.sha256((APPIMAGE / "notices/type2-runtime-libfuse-mount.c.diff").read_bytes())
                         .hexdigest(), entry["patch_sha256"])
        for item in entry["history"]:
            self.assertRegex(item["commit"], r"^[0-9a-f]{40}$")
            self.assertRegex(item["author_date"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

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

    def test_notices_name_the_source_archive_in_the_same_release(self):
        text = self.build.notices_text("1.2.3")
        self.assertIn("`leptron-1.2.3-sources.tar.xz`", text)
        self.assertIn(f"https://github.com/{self_releases.REPOSITORY}/releases/tag/v1.2.3", text)
        self.assertNotIn("@SOURCES@", text)
        self.assertNotIn("leptron-sources/", text)
        development = self.build.notices_text(None)
        self.assertNotIn("@SOURCES@", development)
        self.assertIn("must\nnot be redistributed", development)

    def test_one_name_for_the_source_archive(self):
        # The image's notices, the source bundle and the release contract agree.
        for version in ("1.2.3", "0.2.0-rc.1"):
            name = self_releases.sources_name(version)
            self.assertEqual(self.build.SOURCES_ASSET.format(version=version), name)
            self.assertEqual(self.sources.bundle_name(version), name)
            self.assertEqual(self_releases.asset_names(version)["sources"], name)

    def test_ci_log_check_confirms_or_rejects_the_runtime_packages(self):
        build = self.manifest["runtime_build"]
        self.assertTrue(build["ci_job"].startswith("https://github.com/AppImage/type2-runtime/actions/runs/"))
        lines = [f"2026-10-19T00:00:00.0000000Z ({i}/9) Installing {name} ({version}{'-r0' if '-r' not in version else ''})"
                 for i, (name, version) in enumerate(build["packages"].items(), 1)]
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "job.log"
            log.write_text("\n".join(lines) + "\n")
            digest, problems = self.sources.check_ci_log(log)
            self.assertEqual(problems, [])
            self.assertEqual(digest, hashlib.sha256(log.read_bytes()).hexdigest())
            log.write_text("\n".join(lines[1:]).replace("1.5.6-r2", "1.5.6-r3") + "\n")
            _, problems = self.sources.check_ci_log(log)
            self.assertEqual(len(problems), 2, problems)
