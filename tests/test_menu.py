# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Desktop launchers, original Runtime receipts and uninstall plans."""
import hashlib
import json
from unittest import mock

from library_cases import catalogue_entry
from steam_cases import FakeRuntimeCalls
from steam_home import SteamHome
from leptron import menu, paths


class Menu(SteamHome):
    package = "com.example.game"

    def setUp(self):
        super().setUp()
        self.library = json.loads((self.root / ".lepton-library.json").read_text())["id"]
        self.key = hashlib.sha256((self.library + "\0" + self.package).encode()).hexdigest()
        self.receipt, self.entry, self.icon = menu.files(self.key, False)
        self.render = self.work / "render"
        self.render.mkdir()
        (self.render / "icon.png").write_bytes(b"first")
        patch = mock.patch("leptron.artwork.render", return_value=(self.render, {}))
        patch.start()
        self.addCleanup(patch.stop)

    def invoke(self, *args):
        code, out, err = self.main(*args)
        self.assertEqual(code, 0, err)
        return out

    def legacy(self, package):
        key = hashlib.sha256((self.library + "\0" + package).encode()).hexdigest()
        folder = paths.data_home() / "lepton-menu"
        folder.mkdir(exist_ok=True, parents=True)
        icon = folder / (key + ".png")
        icon.write_bytes(b"original")
        entry = paths.data_home() / "applications" / ("leptron-game-" + key + ".desktop")
        entry.parent.mkdir(exist_ok=True)
        entry.write_text("[Desktop Entry]\nType=Application\nName=Old name\nExec=/usr/bin/env "
                         "lepton-desktop-launch --library-game " + key + "\nIcon=" + str(icon) +
                         "\nTerminal=false\nCategories=Game;\nX-Leptron-Managed=1\n")
        receipt = folder / (key + ".json")
        receipt.write_text(json.dumps(dict(schema_version=1, id=key, package=package, icon=str(icon),
                                           library=dict(id=self.library, path=str(self.root)),
                                           desktop_sha256=hashlib.sha256(entry.read_bytes()).hexdigest(),
                                           icon_sha256=hashlib.sha256(icon.read_bytes()).hexdigest())))
        return receipt, entry, icon

    def test_refresh_and_remove(self):
        self.invoke("menu", "add", "Example Game", "--dry-run")
        self.assertFalse(self.entry.exists())
        self.invoke("menu", "add", "Example Game")
        self.assertIn('Exec="{}" run {}'.format(paths.current_link() / "bin/leptron", self.package),
                      self.entry.read_text())
        self.assertIn("X-Leptron-Managed=1", self.entry.read_text())
        self.assertEqual(self.icon.read_bytes(), b"first")
        (self.render / "icon.png").write_bytes(b"second")
        self.invoke("menu", "add", self.package)
        self.assertEqual(self.icon.read_bytes(), b"second")
        self.assertIn("Example Game", self.invoke("menu", "list", self.package))
        self.invoke("menu", "remove", self.package)
        for path in (self.entry, self.icon, self.receipt):
            self.assertFalse(path.exists())

    def test_quoting(self):
        self.assertEqual(menu.argument('a b%f"$`\\'), r'"a b%%f\\"\\$\\`\\\\"')
        with self.assertRaises(ValueError):
            menu.desktop("Game\nExec=oops", self.package, "applications-games")

    def test_adoption(self):
        original = self.legacy(self.package)
        self.assertIn("legacy", self.invoke("menu", "list"))
        self.assertIn("menu add", self.invoke("info", self.package))
        self.assertIn("--yes", self.invoke("menu", "add", self.package))
        self.assertTrue(all(path.exists() for path in original))
        self.invoke("menu", "add", self.package, "--yes")
        self.assertFalse(any(path.exists() for path in original))
        self.assertIn("Name=Old name", self.entry.read_text())
        self.assertEqual(self.icon.read_bytes(), b"original")
        self.assertNotIn("legacy", self.invoke("info", self.package))

    def test_adopt_all(self):
        catalogue_entry(self.root, "com.example.other", "Other")
        self.legacy(self.package)
        self.legacy("com.example.other")
        self.invoke("menu", "adopt", "--all", "--yes")
        entries = json.loads(self.invoke("menu", "list", "--json"))["entries"]
        self.assertEqual(len(entries), 2)
        self.assertFalse(any(item["legacy"] for item in entries))

    def test_preserves_foreign_changed_and_linked_files(self):
        self.entry.parent.mkdir(parents=True, exist_ok=True)
        self.entry.write_text("mine")
        self.assertNotEqual(self.main("menu", "add", self.package)[0], 0)
        self.assertEqual(self.entry.read_text(), "mine")
        self.entry.unlink()
        self.invoke("menu", "add", self.package)
        self.icon.unlink()
        self.icon.symlink_to(self.render / "icon.png")
        self.assertNotEqual(self.main("menu", "remove", self.package)[0], 0)
        self.assertTrue(self.icon.is_symlink())
        self.icon.unlink()
        self.entry.write_text("edited")
        self.assertNotEqual(self.main("menu", "add", self.package)[0], 0)
        self.assertEqual(self.entry.read_text(), "edited")

    def test_uninstall(self):
        self.invoke("menu", "add", self.package)
        with mock.patch("leptron.runtime.call", FakeRuntimeCalls([])):
            preview = json.loads(self.invoke("uninstall", self.package, "--json"))
            self.assertIn(str(self.entry), "\n".join(preview["summary"]))
            self.assertTrue(self.entry.exists())
            self.invoke("uninstall", self.package, "--yes", "--expect", preview["digest"])
        self.assertFalse(self.entry.exists())
        self.assertFalse(self.icon.exists())

    def test_interrupted_adoption_keeps_original(self):
        original = self.legacy(self.package)
        publish = menu.publish

        def fail_receipt(path, data, previous=None):
            if path == self.receipt:
                raise OSError("no space")
            publish(path, data, previous)

        with mock.patch.object(menu, "publish", fail_receipt):
            self.assertNotEqual(self.main("menu", "add", self.package, "--yes")[0], 0)
        self.assertTrue(all(path.exists() for path in original))
        self.assertFalse(self.entry.exists())
        self.assertFalse(self.icon.exists())

    def test_changed_adoption_plan_and_modified_legacy_entry(self):
        receipt, entry, icon = self.legacy(self.package)
        plan = json.loads(self.invoke("menu", "adopt", "--all", "--dry-run", "--json"))
        entry.write_text(entry.read_text().replace("Old name", "New name"))
        self.assertNotEqual(self.main("menu", "add", self.package, "--yes")[0], 0)
        record = json.loads(receipt.read_text())
        record["desktop_sha256"] = hashlib.sha256(entry.read_bytes()).hexdigest()
        receipt.write_text(json.dumps(record))
        code, _, _ = self.main("menu", "adopt", "--all", "--yes", "--expect", plan["digest"])
        self.assertEqual(code, 3)
        self.assertTrue(entry.exists())
        self.assertFalse(self.entry.exists())

    def test_same_package_in_another_library(self):
        self.invoke("menu", "add", self.package)
        other = self.work / "Other"
        self.invoke("library", "disconnect")
        self.invoke("library", "create", other)
        catalogue_entry(other)
        self.assertEqual(json.loads(self.invoke("menu", "list", "--json"))["entries"], [])
        self.invoke("menu", "add", self.package)
        self.invoke("menu", "remove", self.package)
        self.assertTrue(self.entry.exists())

    def test_uninstall_plan_includes_menu_changes(self):
        with mock.patch("leptron.runtime.call", FakeRuntimeCalls([])):
            plan = json.loads(self.invoke("uninstall", self.package, "--dry-run", "--json"))
            self.invoke("menu", "add", self.package)
            code, _, _ = self.main("uninstall", self.package, "--yes", "--expect", plan["digest"])
        self.assertEqual(code, 3)
        self.assertTrue(self.entry.exists())

    def test_bulk_adoption_checks_all_destinations_before_writing(self):
        other = "com.example.other"
        catalogue_entry(self.root, other, "Other")
        originals = self.legacy(self.package) + self.legacy(other)
        foreign = menu.files(menu.identity(self.library, other), False)[1]
        foreign.write_text("mine")
        self.assertNotEqual(self.main("menu", "adopt", "--all", "--yes")[0], 0)
        self.assertTrue(all(path.exists() for path in originals))
        self.assertFalse(self.entry.exists())
        self.assertEqual(foreign.read_text(), "mine")
