# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""The built installer in a fresh home: install, upgrade, rollback,
uninstall and purge, the command link rules, and interrupted installs.

Every test builds nothing itself: the class builds the distribution once,
in three versions, and each test gets its own empty HOME.
"""
import contextlib
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

from support import HomeTestCase, ROOT, inventory

import leptron
from leptron import cli, paths, releases, self_releases, self_update

V1 = (ROOT / "VERSION").read_text().strip()
# Test builds newer than any real VERSION: V1 (the tree's VERSION) < V2 < V3 < STABLE.
V2 = "9.0.0-test.2"
V3 = "9.0.0-test.3"
STABLE = "9.0.0"


def load_installer():
    spec = importlib.util.spec_from_file_location("leptron_installer_under_test", str(ROOT / "lib/leptron/installer.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build(tree, out, version=None):
    command = [sys.executable, "-I", "-B", str(Path(tree) / "scripts/build-dist.py"), "--out", str(out)]
    if version:
        command += ["--version", version]
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL)


class Installer(HomeTestCase):
    @classmethod
    def setUpClass(cls):
        cls.dist = Path(tempfile.mkdtemp(prefix="dist-"))
        build(ROOT, cls.dist)
        build(ROOT, cls.dist, V2)
        build(ROOT, cls.dist, V3)
        # A different build of V1: same version, other contents.
        tree = cls.dist / "tree"
        shutil.copytree(str(ROOT), str(tree), ignore=shutil.ignore_patterns("__pycache__", "dist"))
        with open(str(tree / "README.md"), "a") as handle:
            handle.write("\nRebuilt.\n")
        cls.rebuilt = cls.dist / "rebuilt"
        build(tree, cls.rebuilt)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(str(cls.dist), ignore_errors=True)

    def setUp(self):
        super().setUp()
        self.env["PATH"] = os.environ.get("PATH", "/usr/bin:/bin")
        self.data = self.home / ".local/share/leptron"
        self.command = self.home / ".local/bin/leptron"

    def reset_home(self):
        for parent, dirs, files in os.walk(str(self.home)):
            for name in dirs:
                path = os.path.join(parent, name)
                if not os.path.islink(path):
                    os.chmod(path, 0o700)
        shutil.rmtree(str(self.home))
        self.home.mkdir()

    def installer(self, version=V1, dist=None):
        return (dist or self.dist) / "leptron-{}.install.sh".format(version)

    def run_installer(self, *args, version=V1, dist=None, env=None, script=None, stdin=None):
        result = subprocess.run(["sh", str(script or self.installer(version, dist))] + [str(a) for a in args],
                                env=env or self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                universal_newlines=True, timeout=120,
                                stdin=stdin if stdin is not None else subprocess.DEVNULL)
        return result.returncode, result.stdout + result.stderr

    def install(self, *args, version=V1, check=0, **kwargs):
        code, out = self.run_installer(*args, version=version, **kwargs)
        if check is not None:
            self.assertEqual(code, check, out)
        return out

    def installed_version(self):
        code, out, err = self.leptron("--version", program=self.command, check=0)
        return out.split()[1]

    def current(self):
        return os.readlink(str(self.data / "current"))

    def make_lepton_tool_link(self):
        tool = self.home / ".local/share/lepton/compatibilitytools.d/lepton_x86_64_t"
        (tool / "compat_tool/tools").mkdir(parents=True)
        (tool / "lepton-runtime").write_text("#!/bin/sh\n")
        target = tool / "compat_tool/tools/leptron"
        target.write_text("#!/bin/sh\necho monolithic\n")
        target.chmod(0o755)
        self.command.parent.mkdir(parents=True, exist_ok=True)
        self.command.symlink_to(target)
        return target


class FreshInstall(Installer):
    def test_install_writes_only_its_own_paths_and_runs(self):
        before = inventory(self.home)
        out = self.install()
        self.assertIn("is installed in", out)
        after = inventory(self.home)
        added = set(after) - set(before)
        allowed_dirs = {".local", ".local/share", ".local/bin", ".local/share/bash-completion",
                        ".local/share/bash-completion/completions", ".local/share/zsh",
                        ".local/share/zsh/site-functions", ".config", ".config/fish", ".config/fish/completions"}
        completions = {".local/share/bash-completion/completions/leptron", ".local/share/zsh/site-functions/_leptron",
                       ".config/fish/completions/leptron.fish"}
        for path in added:
            self.assertTrue(path.startswith(".local/share/leptron") or path in allowed_dirs | completions
                            | {".local/bin/leptron"}, path)
        self.assertTrue(completions <= added)
        for path in completions:
            text = (self.home / path).read_text()
            self.assertIn("LEPTRON_COMPLETION=1", text)
            self.assertIn("leptron __complete", text)
        self.assertEqual(self.installed_version(), V1)
        self.assertEqual(self.current(), "versions/" + V1)
        self.assertEqual(os.readlink(str(self.command)), "../share/leptron/current/bin/leptron")

    def test_installed_program_is_read_only_and_recorded(self):
        self.install()
        program = self.data / "versions" / V1
        with self.assertRaises(PermissionError):
            (program / "new-file").write_text("x")
        with self.assertRaises(PermissionError):
            (program / "VERSION").write_text("x")
        record = json.loads((program / "INSTALL-RECORD.json").read_text())
        self.assertEqual(record["version"], V1)
        digest = (self.dist / "leptron-{}.tar.gz.sha256".format(V1)).read_text().split()[0]
        self.assertEqual(record["archive_sha256"], digest)
        self.assertTrue((program / "install.sh").is_file())
        status = self.leptron_json("status", "--json", program=self.command)
        self.assertEqual(status["program"]["mode"], "installed")
        self.assertTrue(status["program"]["active"])
        self.assertEqual(status["command"]["state"], "leptron")

    def test_runs_without_the_distribution_or_source(self):
        dist = self.work / "dist-copy"
        dist.mkdir()
        for name in ("leptron-{}.tar.gz", "leptron-{}.tar.gz.sha256", "leptron-{}.install.sh"):
            shutil.copy2(str(self.dist / name.format(V1)), str(dist / name.format(V1)))
        self.install(dist=dist)
        shutil.rmtree(str(dist))
        self.assertEqual(self.installed_version(), V1)
        for parent, dirs, files in os.walk(str(self.data)):
            for name in files:
                with open(os.path.join(parent, name), "rb") as handle:
                    self.assertNotIn(str(ROOT).encode(), handle.read(), name)
        status = self.leptron_json("status", "--json", program=self.command)
        self.assertEqual(status["program"]["program"], str((self.data / "versions" / V1).resolve()))

    def test_second_install_of_the_same_build_changes_nothing(self):
        self.install()
        before = inventory(self.home)
        self.assertIn("already installed", self.install())
        after = inventory(self.home)
        self.assertEqual({k: v for k, v in after.items() if not k.endswith(".install.lock")},
                         {k: v for k, v in before.items() if not k.endswith(".install.lock")})

    def test_xdg_data_home_is_respected(self):
        data = self.work / "xdg-data"
        env = dict(self.env, XDG_DATA_HOME=str(data))
        self.install(env=env)
        self.assertTrue((data / "leptron/versions" / V1).is_dir())
        self.assertFalse((self.home / ".local/share/leptron").exists())
        code, out, err = self.leptron("--version", program=self.command, env=env, check=0)
        self.assertIn(V1, out)

    def test_installer_and_paths_module_agree(self):
        installer = load_installer()
        env = {"HOME": str(self.home), "XDG_DATA_HOME": "/x/data", "XDG_RUNTIME_DIR": "/run/x"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(installer.data_dir(), str(paths.data_dir()))
            self.assertEqual(installer.command_path(), str(paths.command_path()))
            self.assertEqual([(r, p) for r, p in installer.own_folders()],
                             [(r, str(p)) for r, p in paths.folders()])


class Upgrade(Installer):
    def test_local_development_self_rollback(self):
        self.install()
        self.install(version=V2)
        preview = self.leptron_json("self", "rollback", "--dry-run", "--json", program=self.command)
        self.assertEqual(preview["plan"]["authentication"], "local-development")
        reply = self.leptron_json("self", "rollback", "--yes", "--expect", preview["digest"],
                                  "--json", program=self.command)
        self.assertEqual(reply["installer_exit"], 0)
        self.assertEqual(self.installed_version(), V1)

    def test_upgrade_rollback_and_prune(self):
        self.install()
        out = self.install(version=V2)
        self.assertIn("The previous version, {}, is kept".format(V1), out)
        self.assertEqual(self.installed_version(), V2)
        self.assertEqual(os.readlink(str(self.data / "previous")), "versions/" + V1)
        self.install("--rollback", version=V2)
        self.assertEqual(self.installed_version(), V1)
        self.assertEqual(os.readlink(str(self.data / "previous")), "versions/" + V2)
        self.install("--rollback", version=V2)
        self.assertEqual(self.installed_version(), V2)
        self.install(version=V3)
        self.assertEqual(sorted(os.listdir(str(self.data / "versions"))), sorted([V1, V2, V3]))
        self.assertIn("Removed: " + V1, self.install("--prune", version=V3))
        self.assertEqual(sorted(os.listdir(str(self.data / "versions"))), sorted([V2, V3]))
        self.assertEqual(self.installed_version(), V3)

    def test_rollback_without_previous_is_refused(self):
        self.install()
        out = self.install("--rollback", check=3)
        self.assertIn("no previous version", out)

    def test_a_different_build_of_the_same_version_needs_reinstall(self):
        self.install()
        before = inventory(self.home)
        code, out = self.run_installer(dist=self.rebuilt)
        self.assertEqual(code, 3, out)
        self.assertIn("--reinstall", out)
        self.assertEqual(inventory(self.home), before)
        self.install("--reinstall", dist=self.rebuilt)
        self.assertIn("Rebuilt.", (self.data / "versions" / V1 / "README.md").read_text())
        self.assertEqual(self.installed_version(), V1)
        self.assertEqual(sorted(os.listdir(str(self.data / "versions"))), [V1])

    def test_interrupted_upgrade_leaves_a_working_version_and_completes_on_rerun(self):
        for stage in ("after-extract", "after-move", "after-swap", "after-link"):
            with self.subTest(stage=stage):
                self.reset_home()
                self.install()
                env = dict(self.env, LEPTRON_TEST_FAIL_AT=stage)
                code, out = self.run_installer(version=V2, env=env)
                self.assertEqual(code, 70, out)
                self.assertIn(self.installed_version(), (V1, V2))
                self.install(version=V2)
                self.assertEqual(self.installed_version(), V2)
                leftovers = [n for n in os.listdir(str(self.data / "versions")) if n.startswith(".")]
                self.assertEqual(leftovers, [])

    def test_concurrent_installation_is_refused_as_busy(self):
        self.install()
        with open(str(self.data / ".install.lock"), "a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            code, out = self.run_installer(version=V2)
        self.assertEqual(code, 4, out)
        self.assertIn("Another Leptron installation", out)
        self.assertEqual(self.installed_version(), V1)


class Archive(Installer):
    def copy_dist(self):
        dist = self.work / "dist"
        shutil.copytree(str(self.dist), str(dist), ignore=shutil.ignore_patterns("tree", "rebuilt"))
        return dist

    def test_tampered_archive_is_refused_before_any_change(self):
        dist = self.copy_dist()
        archive = dist / "leptron-{}.tar.gz".format(V1)
        data = bytearray(archive.read_bytes())
        data[len(data) // 2] ^= 0xFF
        archive.write_bytes(bytes(data))
        code, out = self.run_installer(dist=dist)
        self.assertEqual(code, 3, out)
        self.assertIn("not the archive this installer was built for", out)
        self.assertEqual(os.listdir(str(self.home)), [])

    def test_sidecar_must_match_and_archive_must_exist(self):
        dist = self.copy_dist()
        sidecar = dist / "leptron-{}.tar.gz.sha256".format(V1)
        sidecar.write_text("0" * 64 + "  leptron.tar.gz\n")
        self.assertEqual(self.run_installer(dist=dist)[0], 3)
        sidecar.unlink()
        (dist / "leptron-{}.tar.gz".format(V1)).unlink()
        code, out = self.run_installer(dist=dist)
        self.assertEqual(code, 3)
        self.assertIn("Archive not found", out)
        self.assertEqual(os.listdir(str(self.home)), [])

    def test_unsafe_members_are_refused(self):
        installer = load_installer()
        top = "leptron-" + V1
        cases = {
            "escape": lambda a: a.addfile(tarfile.TarInfo(top + "/../evil"), io.BytesIO(b"")),
            "absolute": lambda a: a.addfile(tarfile.TarInfo("/etc/evil"), io.BytesIO(b"")),
            "other-top": lambda a: a.addfile(tarfile.TarInfo("other/file"), io.BytesIO(b"")),
            "symlink": lambda a: a.addfile(self.link_info(top + "/bin/leptron", "/bin/sh")),
            "device": lambda a: a.addfile(self.device_info(top + "/dev")),
        }
        for name, add in cases.items():
            with self.subTest(name=name):
                path = self.work / (name + ".tar.gz")
                with tarfile.open(str(path), "w:gz") as archive:
                    add(archive)
                with self.assertRaises(installer.Refused):
                    installer.extract(str(path), str(self.work / ("x-" + name)), V1)
                self.assertFalse((self.work / "evil").exists())

    @staticmethod
    def link_info(name, target):
        info = tarfile.TarInfo(name)
        info.type = tarfile.SYMTYPE
        info.linkname = target
        return info

    @staticmethod
    def device_info(name):
        info = tarfile.TarInfo(name)
        info.type = tarfile.CHRTYPE
        return info

    def test_manifest_must_match_exactly(self):
        installer = load_installer()
        folder = self.work / "program"
        folder.mkdir()
        (folder / "a").write_text("a")
        import hashlib
        digest = hashlib.sha256(b"a").hexdigest()
        (folder / "MANIFEST.sha256").write_text("{}  a\n".format(digest))
        installer.verify_manifest(str(folder))
        (folder / "extra").write_text("x")
        with self.assertRaises(installer.Refused):
            installer.verify_manifest(str(folder))
        (folder / "extra").unlink()
        (folder / "a").write_text("b")
        with self.assertRaises(installer.Refused):
            installer.verify_manifest(str(folder))


class CommandLink(Installer):
    def test_lepton_tool_command_is_kept_by_default(self):
        target = self.make_lepton_tool_link()
        out = self.install()
        self.assertIn("left as it is: it is a Lepton Runtime's own leptron command", out)
        self.assertIn("--take-over-command", out)
        self.assertEqual(os.readlink(str(self.command)), str(target))
        self.assertEqual(self.current(), "versions/" + V1)
        code, out, err = self.leptron("status", "--json", program=self.data / "current/bin/leptron", check=0)
        self.assertEqual(json.loads(out)["command"]["state"], "lepton-runtime")

    def test_take_over_records_and_uninstall_restores(self):
        target = self.make_lepton_tool_link()
        out = self.install("--take-over-command")
        self.assertIn("uninstalling Leptron restores it", out)
        self.assertEqual(self.installed_version(), V1)
        record = json.loads((self.data / "command.json").read_text())
        self.assertEqual(record["replaced_target"], str(target))
        self.assertEqual(record["replaced_state"], "lepton-runtime")
        # An upgrade keeps the original record.
        self.install(version=V2)
        out = self.install("--uninstall", version=V2)
        self.assertIn("points to {} again".format(target), out)
        self.assertEqual(os.readlink(str(self.command)), str(target))
        self.assertTrue(target.is_file())

    def test_dangling_link_needs_take_over(self):
        self.command.parent.mkdir(parents=True)
        self.command.symlink_to(self.home / "removed/leptron")
        out = self.install()
        self.assertIn("it is a broken link", out)
        self.assertEqual(os.readlink(str(self.command)), str(self.home / "removed/leptron"))
        self.install("--take-over-command")
        self.assertEqual(self.installed_version(), V1)
        self.install("--uninstall")
        self.assertEqual(os.readlink(str(self.command)), str(self.home / "removed/leptron"))

    def test_another_programs_command_is_never_replaced(self):
        self.command.parent.mkdir(parents=True)
        for kind in ("file", "link"):
            with self.subTest(kind=kind):
                if os.path.lexists(str(self.command)):
                    self.command.unlink()
                other = self.home / "other-leptron"
                other.write_text("#!/bin/sh\n")
                if kind == "file":
                    shutil.copy(str(other), str(self.command))
                else:
                    self.command.symlink_to(other)
                before = inventory(self.home)
                code, out = self.run_installer("--take-over-command")
                self.assertEqual(code, 3, out)
                self.assertIn("never replaces it", out)
                self.assertEqual(inventory(self.home), before)
                out = self.install()
                self.assertIn("it belongs to another program", out)
                self.assertEqual(inventory(self.home)[".local/bin/leptron"], before[".local/bin/leptron"])
                self.install("--uninstall")
                self.assertEqual(inventory(self.home)[".local/bin/leptron"], before[".local/bin/leptron"])

    def test_unwritable_command_folder_installs_without_the_command(self):
        self.command.parent.mkdir(parents=True)
        self.command.parent.chmod(0o555)
        self.addCleanup(self.command.parent.chmod, 0o755)
        out = self.install()
        self.assertIn("its folder is not writable", out)
        self.assertFalse(os.path.lexists(str(self.command)))
        code, out, err = self.leptron("--version", program=self.data / "current/bin/leptron", check=0)
        self.assertIn(V1, out)


class Uninstall(Installer):
    def test_uninstall_returns_home_to_its_previous_state(self):
        for folder in (".local/bin", ".local/share"):
            (self.home / folder).mkdir(parents=True, exist_ok=True)
        before = inventory(self.home)
        self.install()
        self.install(version=V2)
        # The installed copy of the installer works without the distribution.
        script = self.data / "versions" / V2 / "install.sh"
        code, out = self.run_installer("--uninstall", script=script)
        self.assertEqual(code, 0, out)
        self.assertEqual(inventory(self.home), before)

    def test_completion_files_of_others_are_kept(self):
        bash = self.home / ".local/share/bash-completion/completions/leptron"
        fish = self.home / ".config/fish/completions/leptron.fish"
        bash.parent.mkdir(parents=True)
        bash.write_text("# someone else's\n")
        fish.parent.mkdir(parents=True)
        fish.write_text("# LEPTRON_COMPLETION=1\n# the Lepton Runtime's older copy\n")
        out = self.install()
        self.assertIn("{} was left as it is".format(bash), out)
        self.assertEqual(bash.read_text(), "# someone else's\n")
        self.assertIn("leptron __complete", fish.read_text())
        self.install("--uninstall")
        self.assertEqual(bash.read_text(), "# someone else's\n")
        self.assertFalse(fish.exists())
        self.assertTrue(fish.parent.is_dir())
        self.assertFalse((self.home / ".local/share/zsh").exists())

    def test_uninstall_keeps_settings_without_purge(self):
        self.install()
        settings = self.home / ".config/leptron/settings.json"
        settings.parent.mkdir(parents=True)
        settings.write_text("{}")
        self.install("--uninstall")
        self.assertTrue(settings.is_file())
        self.assertFalse(os.path.lexists(str(self.command)))
        self.assertFalse((self.data / "versions").exists())

    def test_uninstall_when_nothing_is_installed(self):
        self.assertIn("uninstalled", self.install("--uninstall"))

    def test_usage(self):
        for args in (["--bogus"], ["--yes"], ["--purge"], ["--uninstall", "--yes"], ["--rollback", "--prune"],
                     ["--rollback", "archive.tar.gz"], ["a", "b"]):
            with self.subTest(args=args):
                self.assertEqual(self.run_installer(*args)[0], 2)
        self.assertIn(V1, self.install("--version"))
        self.assertIn("--take-over-command", self.install("--help"))

    def test_root_is_refused(self):
        installer = load_installer()
        with mock.patch.object(installer.os, "geteuid", return_value=0), \
                mock.patch.dict(os.environ, {"HOME": str(self.home)}):
            self.assertEqual(installer.main(["install.sh", "--uninstall"]), 3)


class Purge(Installer):
    def populate(self):
        """Leptron's own folders, and the things purge must never touch."""
        for folder in (".config/leptron", ".local/state/leptron/logs", ".cache/leptron/downloads"):
            (self.home / folder).mkdir(parents=True)
            (self.home / folder / "file").write_text("leptron's")
        (self.data / "records").mkdir(parents=True)
        library = self.home / "Android_Library"
        (library / "compatdata/com.example/baked").mkdir(parents=True)
        (library / ".lepton-library.json").write_text("{}")
        tool = self.home / ".local/share/lepton/compatibilitytools.d/lepton_x86_64_t"
        tool.mkdir(parents=True)
        (tool / "lepton-runtime").write_text("")
        profile = self.home / ".local/share/lepton-compat-data/com.example/baked"
        profile.mkdir(parents=True)
        (profile / "profile.json").write_text("{}")
        (self.home / ".config/other.conf").write_text("other")
        (self.home / ".steam").mkdir()

    def others(self):
        # Leptron's own folders, and the completion folders its installer made.
        return {k: v for k, v in inventory(self.home).items()
                if not any(k == p or k.startswith(p + "/") for p in
                           (".config/leptron", ".local/share/leptron", ".local/state/leptron", ".cache/leptron",
                            ".local/bin/leptron", ".config/fish", ".local/share/bash-completion", ".local/share/zsh"))}

    def test_purge_needs_confirmation(self):
        self.install()
        self.populate()
        before = inventory(self.home)
        code, out = self.run_installer("--uninstall", "--purge")
        self.assertEqual(code, 3, out)
        self.assertIn("typed confirmation", out)
        self.assertEqual(inventory(self.home), before)

    def test_purge_removes_only_leptrons_folders(self):
        self.install()
        self.populate()
        others = self.others()
        out = self.install("--uninstall", "--purge", "--yes")
        self.assertIn("Removed:", out)
        for folder in (".config/leptron", ".local/share/leptron", ".local/state/leptron", ".cache/leptron"):
            self.assertFalse(os.path.lexists(str(self.home / folder)), folder)
        self.assertFalse(os.path.lexists(str(self.command)))
        self.assertEqual(self.others(), others)

    def test_purge_refuses_folders_holding_libraries_tools_or_profiles(self):
        self.install()
        for marker in ("Library/.lepton-library.json", "tool/lepton-runtime", "p/baked/profile.json",
                       "x/compatdata/a", "t/toolmanifest.vdf"):
            with self.subTest(marker=marker):
                shutil.rmtree(str(self.home / ".config/leptron"), ignore_errors=True)
                path = self.home / ".config/leptron" / marker
                path.parent.mkdir(parents=True)
                path.write_text("")
                before = inventory(self.home)
                code, out = self.run_installer("--uninstall", "--purge", "--yes")
                self.assertEqual(code, 3, out)
                self.assertIn("Nothing was removed", out)
                self.assertEqual(inventory(self.home), before)
                self.assertEqual(self.installed_version(), V1)

    def test_purge_refuses_a_library_inside_the_data_folder(self):
        self.install()
        (self.data / "Android_Library").mkdir()
        (self.data / "Android_Library/.lepton-library.json").write_text("{}")
        before = inventory(self.home)
        code, out = self.run_installer("--uninstall", "--purge", "--yes")
        self.assertEqual(code, 3, out)
        self.assertEqual(inventory(self.home), before)

    def test_purge_removes_downloaded_bundles_in_its_cache(self):
        self.install()
        downloads = self.home / ".cache/leptron/downloads/0.5.1"
        downloads.mkdir(parents=True)
        (downloads / "lepton-x86_64-v0.5.1.tar.gz").write_text("archive")
        (downloads / "lepton-x86_64-v0.5.1.install.sh").write_text("#!/bin/sh\n")
        self.install("--uninstall", "--purge", "--yes")
        self.assertFalse(os.path.lexists(str(self.home / ".cache/leptron")))

    def test_purge_refuses_a_folder_overlapping_leptons_own(self):
        # XDG_CACHE_HOME inside Lepton's data folder puts Leptron's cache
        # within the standalone Runtimes' folder: refuse, remove nothing.
        self.install()
        lepton = self.home / ".local/share/lepton"
        (lepton / "leptron").mkdir(parents=True)
        (lepton / "leptron/file").write_text("x")
        env = dict(self.env, XDG_CACHE_HOME=str(lepton))
        before = inventory(self.home)
        code, out = self.run_installer("--uninstall", "--purge", "--yes", env=env)
        self.assertEqual(code, 3, out)
        self.assertIn("overlaps Lepton's own folder", out)
        self.assertEqual(inventory(self.home), before)

    def test_purge_refuses_a_linked_folder_and_keeps_its_target(self):
        self.install()
        elsewhere = self.home / "my-cache"
        elsewhere.mkdir()
        (elsewhere / "precious").write_text("keep")
        (self.home / ".cache").mkdir()
        (self.home / ".cache/leptron").symlink_to(elsewhere)
        code, out = self.run_installer("--uninstall", "--purge", "--yes")
        self.assertEqual(code, 3, out)
        self.assertIn("is a link", out)
        self.assertEqual((elsewhere / "precious").read_text(), "keep")
        self.assertEqual(self.installed_version(), V1)

    def test_confirmation_word(self):
        installer = load_installer()
        with mock.patch.object(installer.sys, "stdin") as stdin, mock.patch.object(installer.sys, "stdout"):
            stdin.isatty.return_value = True
            stdin.readline.return_value = "purge\n"
            self.assertTrue(installer.confirm("?", "purge", False))
            stdin.readline.return_value = "yes\n"
            self.assertFalse(installer.confirm("?", "purge", False))

    def test_installed_inspection_uses_static_reader_without_build_tools(self):
        self.install()
        import zipfile

        commands = self.work / "commands"
        commands.mkdir()
        (commands / "python3").symlink_to(sys.executable)
        env = dict(self.env, PATH=str(commands))
        fixtures = ROOT / "tests/fixtures/labels"
        def inspect(path, *options, check=0):
            return self.leptron_json("inspect", path, *options, "--json", program=self.command, env=env, check=check)
        base = inspect(fixtures / "base.apk")["data"]
        self.assertEqual((base["package"], base["name"], base["name_source"]),
                         ("org.lepton.label_fixture", "Example Library", "base"))
        self.assertEqual((base["launcher_label"], base["version_name"], base["version_name_source"]),
                         ("Example Launcher", "Release 42", "base"))
        literal = inspect(fixtures / "literal.apk")["data"]
        self.assertEqual((literal["name"], literal["name_source"], literal["launcher_label"],
                          literal["launcher_label_source"]),
                         ("Literal application", "literal", "Alias override", "literal"))
        self.assertEqual(literal["package"], base["package"])
        for suffix in ("apkm", "xapk", "zip"):
            archive = self.work / f"package.{suffix}"
            with zipfile.ZipFile(archive, "w") as stream:
                stream.write(fixtures / "base.apk", "base.apk")
                stream.write(fixtures / "fr.apk", "fr.apk")
                if suffix != "apkm":
                    stream.writestr("Android/obb/org.lepton.label_fixture/main.42.org.lepton.label_fixture.obb", b"obb")
            self.assertEqual(inspect(archive)["data"]["name"], "Example Library")
            localized = inspect(archive, "--locale", "fr-CA")["data"]
            self.assertEqual(localized["package"], base["package"])
            self.assertEqual((localized["name"], localized["name_source"], localized["launcher_label"]),
                             ("Bibliothèque exemple", "split:fr.apk", "Lanceur exemple"))
            self.assertEqual(inspect(archive, "--locale", "de-DE")["data"]["name"], "Example Library")
            self.assertEqual(localized["splits"], {"fr.apk": "config.fr"})
            self.assertEqual(len(localized["obbs"]), int(suffix != "apkm"))
            self.assertEqual(localized["format"], ".apkm" if suffix == "apkm" else ".xapk")
        empty = self.work / "download.zip"
        with zipfile.ZipFile(empty, "w") as stream:
            stream.writestr("readme.txt", "no app here")
        refused = inspect(empty, check=3)
        self.assertEqual(refused["reason"], "invalid-package")
        self.assertIn("no Android app", refused["message"])
        other = self.work / "package.rar"
        other.write_bytes(b"x")
        self.assertIn("ZIP", inspect(other, check=3)["message"])

        malformed = self.work / "malformed.apk"
        malformed.write_text("not a ZIP")
        self.assertEqual(inspect(malformed, check=3)["reason"], "invalid-package")
        corrupt = self.work / "corrupt-table.apk"
        with zipfile.ZipFile(fixtures / "base.apk") as source, zipfile.ZipFile(corrupt, "w") as out:
            out.writestr("AndroidManifest.xml", source.read("AndroidManifest.xml"))
            out.writestr("resources.arsc", b"broken table")
        fallback = inspect(corrupt)["data"]
        self.assertEqual((fallback["name"], fallback["name_source"]), (base["package"], "package"))
        self.assertTrue(fallback["resources_incomplete"])
        self.assertEqual(inspect(fixtures / "base.apk", "--locale", "invalid_locale", check=3)["reason"],
                         "invalid-package")
        for names in (("../evil.apk",), ("base.apk", "BASE.APK"), ("nested/base.apk",)):
            archive = self.work / "unsafe.apkm"
            with zipfile.ZipFile(archive, "w") as stream:
                for name in names:
                    stream.write(fixtures / "base.apk", name)
            self.assertEqual(inspect(archive, check=3)["reason"], "invalid-package")
        self.assertFalse((self.work / "evil.apk").exists())

    def transaction_cli(self):
        self.install()
        commands = self.work / "isolated-commands"
        commands.mkdir()
        (commands / "python3").symlink_to(sys.executable)
        env = dict(self.env, PATH=str(commands))

        def call(*args, check=0):
            return self.leptron_json(*args, "--json", program=self.command, env=env, check=check)

        root = self.home / "Android_Library"
        call("library", "create", root)
        return call, root

    def test_installed_library_transactions_and_preservation(self):
        call, root = self.transaction_cli()
        package = "org.lepton.label_fixture"
        fixtures = ROOT / "tests/fixtures/labels"
        base, changed = fixtures / "base.apk", fixtures / "literal.apk"
        before = inventory(root)
        plan = call("install", base, "--name", package, "--dry-run")
        self.assertEqual(plan["library"], {"id": call("list")["library"]["id"], "path": str(root)})
        self.assertEqual(plan["signature_verification"], "unverified")
        self.assertEqual(inventory(root), before)
        self.assertEqual(call("install", base, "--yes", check=3)["reason"], "unverified-signature")
        result = call("install", base, "--accept-unverified", "--name", package, "--expect", plan["plan"])
        self.assertEqual(result["library"], plan["library"])
        self.assertEqual(result["state"], "stored")
        app = root / package
        apk_path = app / (package + ".apk")
        self.assertEqual(apk_path.read_bytes(), base.read_bytes())
        preview = call("update", changed, "--dry-run")
        self.assertEqual(preview["current_revision"], result["revision"])
        self.assertEqual(preview["library"], plan["library"])
        self.assertTrue(preview["same_version_replacement"])
        args = ("update", changed, "--replace-same-version", "--accept-unverified", "--yes")
        # Decision 2e.7 D1: --yes alone confirms; without it a script is refused.
        self.assertEqual(call(*args[:-1], check=3)["reason"], "confirmation-required")
        self.assertEqual(call(*args, "--expect", preview["plan"])["state"], "staged")
        self.assertEqual(apk_path.read_bytes(), base.read_bytes())
        cancellation = call("update", package, "--cancel", "--dry-run")
        call("update", package, "--cancel", "--yes", "--expect", cancellation["plan"])
        self.assertFalse((app / ".candidate").exists())
        preview = call("update", changed, "--dry-run")
        call(*args, "--expect", preview["plan"])
        (app / ".candidate").rename(app / ".update")
        damaged = call("info", package)["app"]
        self.assertEqual(damaged["state"], "repair-required")
        repair = call("library", "repair", package, "--dry-run")
        self.assertEqual(repair["state"], "would-repair")
        call("library", "repair", package, "--yes", "--expect", repair["plan"])
        self.assertEqual(apk_path.read_bytes(), changed.read_bytes())
        self.assertEqual(call("info", package)["app"]["display_metadata"]["name"]["source"], "user")
        restore = call("update", package, "--restore-apk", "--dry-run")
        call("update", package, "--restore-apk", "--yes", "--expect", restore["plan"])
        self.assertEqual(apk_path.read_bytes(), base.read_bytes())
        data = root / "compatdata" / package / "baked"
        data.mkdir(parents=True)
        (data / "user-data").write_bytes(b"keep")
        restore = call("update", package, "--restore-apk", "--dry-run")
        self.assertEqual(call("update", package, "--restore-apk", "--yes", "--expect", restore["plan"],
                              check=3)["reason"], "runtime-safety-deferred")
        self.assertEqual(call("reinstall", package)["state"], "reinstall-scheduled")
        self.assertEqual(call("reinstall", package)["state"], "unchanged")
        self.assertEqual((data / "user-data").read_bytes(), b"keep")

    def test_installed_xapk_import_and_bulk_metadata_adoption(self):
        import zipfile

        call, root = self.transaction_cli()
        package = "org.lepton.label_fixture"
        fixtures = ROOT / "tests/fixtures/labels"
        # Download sites often serve XAPKs as .zip: same reading, same result.
        file = self.work / "fixture.zip"
        asset = f"main.42.{package}.obb"
        with zipfile.ZipFile(file, "w") as stream:
            stream.write(fixtures / "base.apk", package + ".apk")
            stream.write(fixtures / "fr.apk", "config.fr.apk")
            stream.writestr(f"Android/obb/{package}/{asset}", b"asset")
        call("install", file, "--accept-unverified")
        app = root / package
        wrapper = app / (package + ".apkm")
        original = wrapper.read_bytes()
        with zipfile.ZipFile(wrapper) as stream:
            self.assertEqual(stream.read("base.apk"), (fixtures / "base.apk").read_bytes())
            self.assertEqual(stream.read("split_config.fr.apk"), (fixtures / "fr.apk").read_bytes())
        config_path = app / "config.json"
        settings = json.loads(config_path.read_text())
        settings.pop("display_metadata")
        settings.update(name=package, version_name="", unknown={"keep": True})
        config_path.write_text(json.dumps(settings))
        preview = call("library", "refresh-metadata", "--all", "--dry-run", "--locale", "fr-CA")
        self.assertEqual(set(preview["apps"][0]["changes"]), {"version_name"})
        self.assertEqual(preview["apps"][0]["ambiguous_name"]["to"], "Bibliothèque exemple")
        options = ("library", "refresh-metadata", "--all", "--adopt-unresolved", "--locale", "fr-CA")
        preview = call(*options, "--dry-run")
        self.assertEqual(set(preview["apps"][0]["changes"]), {"name", "version_name"})
        self.assertEqual(call(*options, check=3)["reason"], "confirmation-required")
        self.assertEqual(call(*options, "--yes", "--expect", preview["plan"])["apps"][0]["state"], "refreshed")
        self.assertEqual(call(*options, "--dry-run")["apps"][0]["state"], "unchanged")
        result = call("info", package)["app"]
        self.assertEqual(result["name"], "Bibliothèque exemple")
        self.assertEqual(result["stored"]["revision"], settings["revision"])
        self.assertEqual(json.loads(config_path.read_text())["unknown"], {"keep": True})
        self.assertEqual(wrapper.read_bytes(), original)
        self.assertEqual((app / "obb" / asset).read_bytes(), b"asset")

    def test_xapk_with_a_corrupt_obb_cannot_publish(self):
        import zipfile

        call, root = self.transaction_cli()
        package = "org.lepton.label_fixture"
        file = self.work / "bad-obb.xapk"
        contents = b"private fixture OBB bytes"
        with zipfile.ZipFile(file, "w") as stream:
            stream.write(ROOT / "tests/fixtures/labels/base.apk", package + ".apk")
            stream.writestr(f"main.42.{package}.obb", contents)
        file.write_bytes(file.read_bytes().replace(contents, b"x" * len(contents)))
        before = inventory(root)
        refused = call("install", file, "--accept-unverified", check=3)
        self.assertIn("unreadable APK or OBB data", refused["message"])
        self.assertEqual(inventory(root), before)


class Transactions(Installer):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        tree = cls.dist / "tree"
        cls.broken = cls.dist / "broken"
        launcher = tree / "bin/leptron"
        original = launcher.read_bytes()
        launcher.write_text("#!/bin/sh\nexit 1\n")
        build(tree, cls.broken, V2)
        launcher.write_bytes(original)

    def test_failed_probe_restores_both_links_and_command(self):
        self.install()
        self.install(version=V3)
        before = inventory(self.home)
        result = json.loads(self.install("--json", version=V2, dist=self.broken, check=3))
        self.assertEqual(result["status"], "refused")
        self.assertFalse(result["recovery_required"])
        self.assertEqual(inventory(self.home), before)
        self.assertEqual(self.installed_version(), V3)

    def test_recovery_before_and_after_commit(self):
        for point in ("after-prepare", "after-move", "after-previous", "after-swap",
                      "after-validation", "after-commit", "after-link", "after-completions"):
            with self.subTest(point=point):
                self.reset_home()
                self.install()
                self.install(version=V2)
                env = dict(self.env, LEPTRON_TEST_FAIL_AT=point)
                self.install(version=V3, env=env, check=70)
                result = json.loads(self.install("--recover", "--json"))
                committed = point in ("after-commit", "after-link", "after-completions")
                self.assertEqual(result["state"], "completed" if committed else "restored")
                self.assertEqual(result["previous_version"], V2 if committed else V1)
                self.assertEqual(self.installed_version(), V3 if committed else V2)
                self.assertFalse(result["recovery_required"])
                self.assertEqual(json.loads(self.install("--recover", "--json"))["state"], "idle")

    def test_interrupted_reinstall_preserves_original(self):
        self.install()
        before = inventory(self.home)
        self.install("--reinstall", dist=self.rebuilt, env=dict(self.env, LEPTRON_TEST_FAIL_AT="after-swap"), check=70)
        self.install("--recover")
        self.assertEqual(inventory(self.home), before)

    def test_interrupted_rollback_and_broken_active_cli(self):
        for point in ("after-previous", "after-swap", "after-commit"):
            with self.subTest(point=point):
                self.reset_home()
                self.install()
                self.install(version=V2)
                self.install("--rollback", env=dict(self.env, LEPTRON_TEST_FAIL_AT=point), check=70)
                self.install("--prune", check=3)
                self.install("--rollback", check=3)
                self.install("--recover", script=self.data / "current/install.sh")
                self.assertEqual(self.installed_version(), V1 if point == "after-commit" else V2)
        active = self.data / "current/bin/leptron"
        active.chmod(0o700)
        active.write_text("#!/bin/sh\nexit 1\n")
        result = json.loads(self.install("--rollback", "--json", script=self.data / "current/install.sh"))
        self.assertEqual(result["state"], "rolled-back")
        self.assertEqual(self.installed_version(), V2)
        self.install("--rollback", check=3)
        self.assertEqual(self.installed_version(), V2)

    def test_recovery_preserves_changed_command_owner(self):
        self.install(env=dict(self.env, LEPTRON_TEST_FAIL_AT="after-commit"), check=70)
        self.command.parent.mkdir(parents=True, exist_ok=True)
        self.command.write_text("new owner")
        self.install("--recover")
        self.assertEqual(self.command.read_text(), "new owner")
        self.install("--rollback", check=3)

    def test_unknown_links_and_invalid_journal_fail_closed(self):
        self.install()
        (self.data / "previous").symlink_to("../something-else")
        self.install("--rollback", check=3)
        self.install(version=V2, check=3)
        (self.data / "install-transaction.json").write_text("{}")
        self.install("--recover", check=3)
        self.assertEqual(self.installed_version(), V1)


@unittest.skipUnless(shutil.which("ssh-keygen"), "needs OpenSSH")
class TrustedInstaller(Installer):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.signed = cls.dist / "signed"
        tree = cls.dist / "tree"
        cls.keys = [cls.dist / name for name in ("first", "second")]
        for key in cls.keys:
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
        cls.public = [key.with_suffix(".pub").read_text().split()[1] for key in cls.keys]
        (tree / "keys/leptron_allowed_signers").write_text(
            "".join(f"leptron-release ssh-ed25519 {k}\n" for k in cls.public))
        for version in (V1, V2, V3, STABLE):
            key = cls.keys[0] if version == V3 else cls.keys[1]
            subprocess.run([sys.executable, "-I", "-B", str(tree / "scripts/build-dist.py"),
                            "--version", version, "--out", str(cls.signed), "--signing-key", str(key)],
                           check=True, stdout=subprocess.DEVNULL)
        # What a release publishes: the same CLI files plus a (synthetic) Launcher and source archive.
        cls.published = cls.dist / "published"
        cls.published.mkdir()
        for version in (V1, V2, V3, STABLE):
            cls.extend(cls.published, version)

    @classmethod
    def extend(cls, folder, version, lines=None):
        """Copy a signed CLI build and add the Launcher and source lines (or lines), re-signed."""
        names = self_releases.asset_names(version)
        for kind in ("archive", "installer"):
            shutil.copy(cls.signed / names[kind], folder / names[kind])
        if lines is None:
            lines = ""
            for kind in ("launcher", "sources"):
                (folder / names[kind]).write_bytes(f"synthetic {kind} {version}".encode())
                lines += "{}  {}\n".format(hashlib.sha256((folder / names[kind]).read_bytes()).hexdigest(),
                                           names[kind])
        data = (cls.signed / names["manifest"]).read_bytes() + lines.encode()
        (folder / names["manifest"]).write_bytes(data)
        key = cls.keys[0] if version == V3 else cls.keys[1]
        (folder / names["signature"]).write_bytes(subprocess.check_output(
            ["ssh-keygen", "-Y", "sign", "-q", "-n", "leptron-release", "-f", str(key)], input=data))
        return folder

    def setUp(self):
        super().setUp()
        self.anchor = self.data / "release-trust/anchor.json"
        self.history = self.home / ".local/state/leptron/release-trust/history.json"

    def enrol(self, **kwargs):
        self.install("--bootstrap-trust", dist=self.signed, **kwargs)

    def test_development_to_trusted_is_explicit(self):
        self.install()
        self.assertFalse(self.anchor.exists())
        self.install("--bootstrap-trust", version=V2, check=3)
        self.install("--bootstrap-trust", version=V2, dist=self.signed)
        self.assertEqual(self.installed_version(), V2)
        self.install("--rollback", check=3)
        self.install("--bootstrap-trust", dist=self.signed, version=V3, check=3)
        self.install("--reinstall", version=V3, check=3)
        self.assertEqual(self.installed_version(), V2)

    def test_bootstrap_interruption(self):
        for point in ("after-validation", "after-commit", "after-trust-marker",
                      "after-trust-history", "after-trust-anchor"):
            with self.subTest(point=point):
                self.reset_home()
                self.enrol(env=dict(self.env, LEPTRON_TEST_FAIL_AT=point), check=70)
                result = json.loads(self.install("--recover", "--json"))
                if point == "after-validation":
                    self.assertEqual(result["state"], "restored")
                    self.assertFalse(self.anchor.exists())
                    continue
                self.assertEqual(result["state"], "completed")
                self.assertEqual(self.installed_version(), V1)
                self.assertEqual(json.loads(self.anchor.read_text())["generation"], 1)
                self.assertEqual(len(json.loads(self.history.read_text())), 1)

    def test_established_trust_loss_is_not_new_installation(self):
        self.enrol()
        self.install(dist=self.signed, version=V2)
        for path in (self.anchor, self.history):
            original = path.read_bytes()
            for bad in (b"{}", None):
                if bad is None:
                    path.unlink()
                else:
                    path.write_bytes(bad)
                for args in (("--recover",), ("--rollback",), ("--bootstrap-trust",), ()):
                    self.assertNotEqual(self.run_installer(*args, dist=self.signed)[0], 0)
                self.assertEqual(self.installed_version(), V2)
                path.write_bytes(original)
                path.chmod(0o600)
        self.anchor.unlink()
        self.history.unlink()
        self.assertNotEqual(self.run_installer("--bootstrap-trust", dist=self.signed)[0], 0)
        self.assertFalse(self.anchor.exists())

    def test_signed_policy_interruption_and_rollback(self):
        from leptron import self_trust as trust
        self.enrol()
        self.install(dist=self.signed, version=V2)
        with mock.patch.dict(os.environ, self.env, clear=True):
            current = trust.load()
            change = trust.encode(dict(format=1, generation=2, parent=trust.digest(trust.encode(current)),
                                       keys=[self.public[1]], revoked=[self.public[0]]))
            signature = subprocess.check_output(["ssh-keygen", "-q", "-Y", "sign", "-n", trust.POLICY_NAMESPACE,
                                                 "-f", str(self.keys[0])], input=change)
            write = trust._write

            def stop(path, data):
                if path == self.anchor:
                    raise OSError("interrupted")
                write(path, data)

            with mock.patch.object(trust, "_write", side_effect=stop), self.assertRaises(trust.ReleaseError):
                trust.advance(change, signature)
            self.install("--rollback", check=3)
            result = json.loads(self.install("--recover", "--json", script=self.data / "current/install.sh"))
            self.assertEqual(result["state"], "trust-completed")
            self.install("--rollback")
            self.assertEqual(self.installed_version(), V1)
            self.assertEqual(trust.load()["revoked"], [self.public[0]])
            self.install(dist=self.signed, version=V3, check=3)
            self.assertEqual(self.installed_version(), V1)

    def test_unsupported_target_and_repeated_trusted_install(self):
        self.enrol()
        self.install(dist=self.signed, version=V2)
        before = inventory(self.home)
        result = json.loads(self.install("--json", dist=self.signed, version=V2))
        self.assertEqual(result["trust"], "established")
        self.assertEqual(result["previous_version"], V1)
        self.assertEqual(inventory(self.home), before)
        record = self.data / "previous/INSTALL-RECORD.json"
        record.chmod(0o600)
        record.write_text(json.dumps(dict(json.loads(record.read_text()), trust_format=0)))
        result = json.loads(self.install("--rollback", "--json", script=self.data / "previous/install.sh", check=3))
        self.assertEqual(result["active_version"], V2)
        self.assertIn("cannot enforce", result["message"])

    def test_rotation_cannot_race_a_pending_installation(self):
        from leptron import self_trust as trust
        self.enrol()
        env = dict(self.env, LEPTRON_TEST_FAIL_AT="after-swap")
        self.install(dist=self.signed, version=V2, env=env, check=70)
        with mock.patch.dict(os.environ, self.env, clear=True):
            with self.assertRaisesRegex(trust.ReleaseError, "recovery"):
                trust.advance(b"", b"")
        broken = self.data / "current/bin/leptron"
        broken.chmod(0o700)
        broken.write_text("#!/bin/sh\nexit 1\n")
        result = json.loads(self.install("--recover", "--json", script=self.data / "previous/install.sh"))
        self.assertEqual(result["state"], "restored")
        self.assertEqual(self.installed_version(), V1)

    def with_lines(self, version, lines):
        folder = self.work / f"extended-{version}-{hashlib.sha256(lines.encode()).hexdigest()[:8]}"
        folder.mkdir(exist_ok=True)
        names = self_releases.asset_names(version)
        for kind in ("launcher", "sources"):
            if "  " + names[kind] + "\n" in lines:
                shutil.copy(self.published / names[kind], folder / names[kind])
        return self.extend(folder, version, lines)

    def line(self, version, kind):
        name = self_releases.asset_names(version)[kind]
        return "{}  {}\n".format(hashlib.sha256((self.published / name).read_bytes()).hexdigest(), name)

    def test_signed_launcher_and_sources_are_recorded_and_rechecked(self):
        self.enrol()
        self.install(dist=self.published, version=V2)
        record = json.loads((self.data / "versions" / V2 / "INSTALL-RECORD.json").read_text())
        names = self_releases.asset_names(V2)
        for kind in ("launcher", "sources"):
            self.assertEqual(record[kind + "_sha256"], hashlib.sha256(
                (self.published / names[kind]).read_bytes()).hexdigest())
        # Rollback in both directions re-verifies each retained signature, the four-line one included.
        self.install("--rollback", script=self.data / "current/install.sh")
        self.assertEqual(self.installed_version(), V1)
        self.install("--rollback", script=self.data / "current/install.sh")
        self.assertEqual(self.installed_version(), V2)
        # A changed record no longer matches its signature, so rollback refuses it.
        self.install("--rollback", script=self.data / "current/install.sh")
        path = self.data / "versions" / V2 / "INSTALL-RECORD.json"
        path.parent.chmod(0o700)
        path.chmod(0o600)
        path.write_text(json.dumps(dict(record, sources_sha256="0" * 64)))
        self.install("--rollback", script=self.data / "current/install.sh", check=3)
        self.assertEqual(self.installed_version(), V1)

    def test_internal_builds_with_fewer_lines_still_install(self):
        # Internal development builds: CLI only, or with the Launcher but no source archive.
        self.enrol()
        self.install(dist=self.with_lines(V2, self.line(V2, "launcher")), version=V2)
        record = json.loads((self.data / "versions" / V2 / "INSTALL-RECORD.json").read_text())
        self.assertIsNotNone(record["launcher_sha256"])
        self.assertIsNone(record["sources_sha256"])
        self.install("--rollback", script=self.data / "current/install.sh")
        self.install("--rollback", script=self.data / "current/install.sh")
        self.assertEqual(self.installed_version(), V2)

    def test_only_canonical_additions_are_accepted(self):
        self.enrol()
        launcher, sources = self.line(V2, "launcher"), self.line(V2, "sources")
        zero = "0" * 64
        for lines in (sources, sources + launcher, launcher + sources + sources, launcher + launcher,
                      "{}  Leptron-Launcher-{}-x86_64.AppImage\n".format(zero, V3) + sources,
                      launcher + "{}  leptron-{}-sources.tar.xz\n".format(zero, V3),
                      launcher + "{}  leptron-{}-sources.tar.gz\n".format(zero, V2),
                      launcher + "{}  other-file\n".format(zero),
                      launcher + sources.rstrip("\n")):
            with self.subTest(lines=lines):
                self.install(dist=self.with_lines(V2, lines), version=V2, check=3)
                self.assertEqual(self.installed_version(), V1)

    def test_self_update_lists_launcher_and_sources_but_never_downloads_them(self):
        self.enrol()
        feed = self.feed(STABLE)
        preview = self.change(feed, "update", "--dry-run")
        listed = [a for a in preview["plan"]["selection"]["assets"]]
        names = self_releases.asset_names(STABLE)
        self.assertIn(names["launcher"], listed)
        self.assertIn(names["sources"], listed)
        result = self.change(feed, "update", "--yes", "--expect", preview["digest"])
        self.assertEqual(result["installer"]["state"], "installed")
        self.assertEqual(self.installed_version(), STABLE)
        downloaded = [c.args[0].split("/")[-1] for c in feed._open.call_args_list]
        self.assertEqual(set(downloaded), {names[k] for k in ("manifest", "signature", "archive", "installer")})
        record = json.loads((self.data / "versions" / STABLE / "INSTALL-RECORD.json").read_text())
        self.assertEqual(record["sources_sha256"], hashlib.sha256((self.published / names["sources"]).read_bytes()).hexdigest())
        # Rollback after self-update re-verifies the four-line signature.
        preview = self.leptron_json("self", "rollback", "--dry-run", "--json", program=self.command)
        reply = self.leptron_json("self", "rollback", "--yes", "--expect", preview["digest"], "--json",
                                  program=self.command)
        self.assertEqual(reply["state"], "rolled-back")
        self.assertEqual(self.installed_version(), V1)

    def test_self_update_refuses_internal_builds(self):
        # A validly signed CLI-only or Launcher-only build is not a release.
        self.enrol()
        for dist in (self.signed, self.with_lines(STABLE, self.line(STABLE, "launcher"))):
            result = self.change(self.feed(STABLE, dist=dist), "update", "--dry-run", code=1)
            self.assertEqual(result["reason"], "malformed-response")
        # Even with all six assets, the signed checksums must list all four payloads.
        folder = self.with_lines(STABLE, self.line(STABLE, "launcher"))
        shutil.copy(self.published / self_releases.sources_name(STABLE), folder)
        result = self.change(self.feed(STABLE, dist=folder), "update", "--dry-run", code=3)
        self.assertEqual(result["reason"], "manifest")
        self.assertEqual(self.installed_version(), V1)

    def feed(self, *versions, dist=None):
        """Serve exact locally built signed files through the normal transport seam."""
        dist = dist or self.published
        items = []
        for index, version in enumerate(versions, 1):
            url = f"https://github.com/pjohno/leptron/releases/download/v{version}/"
            assets = [{"name": name, "id": i, "state": "uploaded", "size": (dist / name).stat().st_size,
                       "browser_download_url": url + name}
                      for i, name in enumerate(self_releases.asset_names(version).values(), 1)
                      if (dist / name).exists()]
            items.append(dict(id=index, tag_name="v" + version, published_at="2026-12-19T12:00:00Z",
                              draft=False, prerelease="-" in version, assets=assets))
        transport = mock.Mock(spec_set=["get_json", "_open"])
        transport.get_json.return_value = items, None
        transport._open.side_effect = lambda url, accept: (dist / url.split("/")[-1]).open("rb")
        return transport

    def change(self, transport, *args, code=0):
        program = (self.data / "current").resolve()
        output = io.StringIO()
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(leptron, "PROGRAM", program), \
                mock.patch.object(leptron, "__version__", (program / "VERSION").read_text().strip()), \
                mock.patch.object(releases, "Transport", return_value=transport), contextlib.redirect_stdout(output):
            actual = cli.main(["self", *args, "--json"])
        self.assertEqual(actual, code, output.getvalue())
        return json.loads(output.getvalue())

    def test_self_update_preview_and_checked_apply(self):
        self.enrol()
        feed = self.feed(V2, V3, STABLE)
        before = inventory(self.home)
        result = self.change(feed, "update", "--dry-run")
        self.assertEqual(result["plan"]["target"], STABLE)
        self.assertEqual(result["plan"]["authentication"], "verified")
        self.assertEqual(before, inventory(self.home))
        self.env.update(LEPTRON_TEST_FAIL_AT="after-swap", BASH_ENV="/invalid", PYTHONPATH="/invalid")
        result = self.change(feed, "update", "--yes", "--expect", result["digest"])
        self.assertEqual(result["installer"]["state"], "installed")
        self.assertEqual(self.installed_version(), STABLE)
        self.assertEqual(result["previous_version"], V1)
        self.assertFalse(result["recovery_required"])
        self.assertEqual(self.change(feed, "update", V2, "--prereleases", "--dry-run", code=3)["reason"], "not-newer")
        self.assertEqual(self.change(feed, "update", "--dry-run", code=3)["reason"], "not-newer")

    def test_self_update_explicit_prerelease_and_consent(self):
        self.enrol()
        feed = self.feed(V2, V3)
        self.assertEqual(self.change(feed, "update", "--dry-run", code=3)["reason"], "no-stable-releases")
        self.assertEqual(self.change(feed, "update", V2, "--dry-run", code=3)["reason"], "prerelease")
        request = ["update", V2, "--prereleases"]
        digest = self.change(feed, *request, "--dry-run")["digest"]
        for flags in ([], ["--yes"], ["--expect", digest], ["--yes", "--expect", "0" * 64]):
            self.change(feed, *request, *flags, code=3)
        self.change(feed, "update", "--prereleases", "--yes", "--expect", digest, code=3)
        self.assertEqual(self.installed_version(), V1)
        self.change(feed, *request, "--yes", "--expect", digest)
        self.assertEqual(self.installed_version(), V2)

    def test_self_update_release_change_and_tampering(self):
        self.enrol()
        feed = self.feed(V2)
        request = ["update", "--prereleases"]
        preview = self.change(feed, *request, "--dry-run")
        with mock.patch.object(self_update, "handoff") as handoff:
            feed.get_json.side_effect = [feed.get_json.return_value, self.feed(V2, V3).get_json.return_value]
            result = self.change(feed, *request, "--yes", "--expect", preview["digest"], code=3)
            self.assertEqual(result["reason"], "plan-changed")
            feed = self.feed(V2)
            feed.get_json.return_value[0][0]["assets"][0]["id"] = 42
            self.change(feed, *request, "--yes", "--expect", preview["digest"], code=3)
            original = feed._open.side_effect

            def tamper(url, accept):
                with original(url, accept) as src:
                    data = src.read()
                return io.BytesIO(b"!" + data[1:] if url.endswith(".install.sh") else data)

            feed._open.side_effect = tamper
            result = self.change(feed, *request, "--yes", "--expect", preview["digest"], code=3)
            self.assertEqual(result["reason"], "checksum")
            handoff.assert_not_called()

    def test_self_update_under_lock_stale_and_pending(self):
        self.enrol()
        feed = self.feed(STABLE)
        digest = self.change(feed, "update", "--dry-run")["digest"]
        real = self_update.handoff
        staging = []

        def race(script, archive, plan, expected):
            staging.append(script.parent)
            self.install(dist=self.signed, version=V2)
            return real(script, archive, plan, expected)

        with mock.patch.object(self_update, "handoff", side_effect=race):
            result = self.change(feed, "update", "--yes", "--expect", digest, code=3)
        self.assertEqual(result["installer"]["reason"], "plan-changed")
        self.assertEqual(self.installed_version(), V2)
        self.assertFalse(staging[0].exists())
        digest = self.change(feed, "update", "--dry-run")["digest"]

        def interrupt(script, archive, plan, expected):
            self.install(dist=self.signed, version=V3, check=70, env=dict(self.env, LEPTRON_TEST_FAIL_AT="after-move"))
            return real(script, archive, plan, expected)

        with mock.patch.object(self_update, "handoff", side_effect=interrupt):
            result = self.change(feed, "update", "--yes", "--expect", digest, code=3)
        self.assertTrue(result["installer"]["recovery_required"])
        self.assertTrue((self.data / "install-transaction.json").exists())
        self.assertEqual(self.installed_version(), V2)

    def test_self_update_busy_and_unknown_outcome(self):
        self.enrol()
        feed = self.feed(STABLE)
        digest = self.change(feed, "update", "--dry-run")["digest"]
        with (self.data / ".install.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            reply = self.change(feed, "update", "--yes", "--expect", digest, code=3)
            self.assertEqual(reply["installer"]["status"], "busy")
        original = subprocess.run
        attempts = []

        def fail(command, **kwargs):
            if command[0] != "/bin/sh":
                return original(command, **kwargs)
            attempts.append(command)
            return subprocess.CompletedProcess(command, 0, b"{}", b"")

        with mock.patch.object(subprocess, "run", side_effect=fail):
            result = self.change(feed, "update", "--yes", "--expect", digest, code=1)
        self.assertEqual(result["reason"], "outcome-unknown")
        self.assertEqual(len(attempts), 1)
        self.assertFalse(Path(attempts[0][1]).exists())

    def test_self_rollback_is_local_and_checked(self):
        self.enrol()
        self.install(dist=self.signed, version=V2)
        before = inventory(self.home)
        preview = self.leptron_json("self", "rollback", "--dry-run", "--json", program=self.command)
        self.assertEqual(preview["plan"]["target"], V1)
        self.assertEqual(inventory(self.home), before)
        args = ("self", "rollback", "--yes", "--expect", preview["digest"], "--json")
        reply = self.leptron_json(*args, program=self.command)
        self.assertEqual(reply["state"], "rolled-back")
        self.assertEqual(self.installed_version(), V1)
        self.leptron_json(*args, program=self.command, check=3)
        self.assertEqual(self.installed_version(), V1)

    def test_self_update_unenrolled_or_foreign_command(self):
        self.install()
        feed = self.feed(STABLE)
        self.assertEqual(self.change(feed, "update", "--dry-run", code=3)["reason"], "trust-required")
        self.command.unlink()
        self.command.write_text("foreign")
        self.assertEqual(self.change(feed, "update", "--dry-run", code=3)["reason"], "command-owner")
        feed.get_json.assert_not_called()

    def test_self_update_trust_rotation_at_handoff(self):
        from leptron import self_trust as trust
        self.enrol()
        feed = self.feed(STABLE)
        digest = self.change(feed, "update", "--dry-run")["digest"]
        real = self_update.handoff

        def rotate(script, archive, plan, expected):
            # Both current and candidate remain signed by the second key. The plan still expires.
            current = trust.load()
            change = trust.encode(dict(format=1, generation=2, parent=trust.digest(trust.encode(current)),
                                       keys=[self.public[1]], revoked=[self.public[0]]))
            signature = subprocess.check_output(["ssh-keygen", "-q", "-Y", "sign", "-n", trust.POLICY_NAMESPACE,
                                                 "-f", str(self.keys[1])], input=change)
            trust.advance(change, signature)
            return real(script, archive, plan, expected)

        with mock.patch.object(self_update, "handoff", side_effect=rotate):
            result = self.change(feed, "update", "--yes", "--expect", digest, code=3)
        self.assertEqual(result["installer"]["reason"], "plan-changed")
        self.assertEqual(self.installed_version(), V1)

    def test_self_rollback_target_changed_under_lock(self):
        self.enrol()
        self.install(dist=self.signed, version=V2)
        self.install(dist=self.signed, version=V3)
        feed = self.feed()
        result = self.change(feed, "rollback", "--dry-run")
        real = self_update.handoff

        def change_previous(script, archive, plan, expected):
            previous = self.data / "previous"
            previous.unlink()
            previous.symlink_to("versions/" + V1)
            return real(script, archive, plan, expected)

        with mock.patch.object(self_update, "handoff", side_effect=change_previous):
            reply = self.change(feed, "rollback", "--yes", "--expect", result["digest"], code=3)
        self.assertEqual(reply["installer"]["reason"], "plan-changed")
        self.assertEqual(self.installed_version(), V3)
        feed.get_json.assert_not_called()
        feed._open.assert_not_called()

    def test_self_update_owner_changes_at_handoff(self):
        self.enrol()
        feed = self.feed(STABLE)
        digest = self.change(feed, "update", "--dry-run")["digest"]
        real = self_update.handoff

        def replace(script, archive, plan, expected):
            self.command.unlink()
            self.command.write_text("other")
            return real(script, archive, plan, expected)

        with mock.patch.object(self_update, "handoff", side_effect=replace):
            result = self.change(feed, "update", "--yes", "--expect", digest, code=3)
        self.assertEqual(result["installer"]["reason"], "command-owner")
        self.assertEqual(self.command.read_text(), "other")
        self.assertEqual(self.current(), "versions/" + V1)

    def test_self_update_installer_failure_preserves_recovery(self):
        self.enrol()
        feed = self.feed(STABLE)
        digest = self.change(feed, "update", "--dry-run")["digest"]
        original = subprocess.run

        def fail(command, **kwargs):
            if command[0] != "/bin/sh":
                return original(command, **kwargs)
            reply = dict(product="leptron", operation="install", status="error", reason="error",
                         recovery_required=True, message="Cannot finish transaction.", transaction="fixture")
            return subprocess.CompletedProcess(command, 1, json.dumps(reply).encode(), b"")

        with mock.patch.object(subprocess, "run", side_effect=fail):
            result = self.change(feed, "update", "--yes", "--expect", digest, code=1)
        self.assertTrue(result["recovery_required"])
        self.assertEqual(result["installer"]["transaction"], "fixture")

    def test_self_update_command_cancellation_and_timeout(self):
        self.enrol()
        feed = self.feed(STABLE)
        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch.object(leptron, "PROGRAM", (self.data / "current").resolve()), \
                mock.patch.object(releases, "Transport", return_value=feed), \
                mock.patch.object(cli.ui, "interactive", return_value=True), \
                mock.patch.object(cli.ui, "ask", return_value=False), \
                mock.patch.object(self_update, "handoff") as handoff, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["self", "update"]), 3)
            handoff.assert_not_called()
        digest = self.change(feed, "update", "--dry-run")["digest"]
        original = subprocess.run
        attempts = []

        def timeout(command, **kwargs):
            if command[0] != "/bin/sh":
                return original(command, **kwargs)
            attempts.append(command)
            raise subprocess.TimeoutExpired(command, 300)

        with mock.patch.object(subprocess, "run", side_effect=timeout):
            reply = self.change(feed, "update", "--yes", "--expect", digest, code=1)
        self.assertEqual(reply["state"], "unknown")
        self.assertEqual(len(attempts), 1)
        self.assertFalse(Path(attempts[0][1]).exists())
