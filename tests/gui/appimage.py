# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Drive an unmodified GUI externally with Linux accessibility and a trusted test bundle."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, GLib


def wait(check, description, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        while GLib.MainContext.default().iteration(False):
            pass
        try:
            result = check()
            if result:
                return result
        except GLib.Error:
            pass  # The old accessibility tree disappears at exec.
        time.sleep(.03)
    raise AssertionError("Timed out waiting for " + description)


def children(node):
    for i in range(node.get_child_count()):
        item = node.get_child_at_index(i)
        if item:
            yield item


def tree(node):
    yield node
    for child in children(node):
        yield from tree(child)


def memory(pid):
    lines = Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines()
    return {k[:-1]: int(v) for k, v, *_ in map(str.split, lines) if k in ("Rss:", "Pss:")}


class Driver:
    def __init__(self, pid, env):
        self.env = env
        self.pid = pid

    def root(self):
        return next((item for item in children(Atspi.get_desktop(0))
                     if item.get_process_id() == self.pid and item.get_child_count()), None)

    def find(self, name, enabled=False):
        root = self.root()
        if root:
            root.clear_cache()
            for item in tree(root):
                if ((not enabled and item.get_name().startswith(name)) or
                        (enabled and item.get_name() == name and item.get_n_actions() > 0)):
                    return item

    def button(self, text):
        return wait(lambda: self.find(text, True), text)

    def click(self, text):
        item = self.button(text)
        if not item.do_action(0):
            raise AssertionError("Cannot click " + text)

    def ready(self, version):
        self.click("Leptron")
        wait(lambda: self.find(f"CLI {version} · Managed"), version)
        self.button("Refresh")

    def confirm(self, action):
        wait(lambda: self.find(action + " the Leptron CLI"), "confirmation")
        self.click(action)

    def check_child(self):
        children = Path(f"/proc/{self.pid}/task/{self.pid}/children")
        for child in children.read_text().split():
            path = Path("/proc") / child
            try:
                cmd = (path / "cmdline").read_bytes().split(b"\0")
                if b"--expect" not in cmd or b"-I" not in cmd:
                    continue
                raw = (path / "environ").read_bytes()
            except (ProcessLookupError, FileNotFoundError):
                continue
            if not raw:
                continue
            env = dict(item.split("=", 1) for item in os.fsdecode(raw).split("\0") if "=" in item)
            cli = Path(self.env["HOME"]) / ".local/bin/leptron"
            assert os.fsencode(cli.resolve()) in cmd, cmd
            assert os.path.samefile(cmd[0], "/usr/bin/python3")
            for key in ("PATH", "HOME", "DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR",
                        "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE", "DBUS_SESSION_BUS_ADDRESS"):
                assert self.env.get(key) == env.get(key), key
            for key in ("APPIMAGE", "APPDIR", "PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV",
                        "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "LD_LIBRARY_PATH"):
                assert key not in env, key
            assert b"/.mount_" not in raw
            return True
        return False

    def change(self, action, target):
        self.click(action)
        self.confirm(action)
        wait(lambda: self.find("Applying the confirmed"), "execution")
        wait(self.check_child, "confirmed CLI subprocess", 3)
        assert not self.find("Check for updates", True)
        # Invoke the window's close slot through the otherwise hidden Close button
        # while the signed installer runs. Normal close must be ignored.
        close = self.find("Close", True)
        assert close and close.do_action(0)
        wait(lambda: self.find("Restart Leptron Launcher to use"), "activation", 60)
        assert not self.find("Refresh", True)
        self.click("Restart Leptron Launcher")
        self.ready(target)
        print("restart", target, flush=True)


def run(fixture, args):
    env = {k: v for k, v in os.environ.items() if k in (
        "DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "QT_QPA_PLATFORM",
        "LANG", "DBUS_SESSION_BUS_ADDRESS", "XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP")}
    env.update(fixture.env, QT_LINUX_ACCESSIBILITY_ALWAYS_ON="1")
    env.pop("TMPDIR")  # AppImage owns its mount outside the installer staging check.
    args.command[0] = str(Path(args.command[0]).absolute())
    start = time.monotonic()
    with subprocess.Popen(args.command, env=env) as process:
        try:
            gui = Driver(process.pid, env)
            wait(gui.root, "GUI accessibility registration")
            registered = time.monotonic()
            gui.ready("1.0.0")
            ready = time.monotonic()
            time.sleep(1)
            maps = Path(f"/proc/{process.pid}/maps").read_text()
            if not args.source:
                assert "/bindings/PySide6/Qt/lib/libQt6Widgets" in maps
                assert "/bindings/shiboken6/" in maps
                assert "/platformthemes/libqxdgdesktopportal.so" in maps
                assert "/venv/" not in maps
            frame = next(n for n in tree(gui.root()) if n.get_role() == Atspi.Role.FRAME)
            size = frame.get_size()
            print(json.dumps(dict(registered=round(registered-start, 3), ready=round(ready-start, 3),
                                  kib=memory(process.pid), width=size.x, height=size.y,
                                  wayland="libqwayland.so" in maps, mounted="/.mount_" in maps)), flush=True)
            assert gui.find("No installed runtimes") or gui.find("No runtimes reported")
            if not args.measure:
                gui.click("Check for updates")
                gui.button("Update")
                gui.change("Update", "1.1.0")
                gui.change("Roll back", "1.0.0")
                assert fixture.run_cli("status")["active_version"] == "1.0.0"
            gui.click("Close")
            assert process.wait(timeout=10) == 0
        finally:
            if process.poll() is None:
                root = gui.root()
                if root:
                    print([x.get_name() for x in tree(root) if x.get_name()], file=sys.stderr)
                process.terminate()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure", action="store_true")
    parser.add_argument("--source", action="store_true")
    parser.add_argument("bundle", type=Path)
    parser.add_argument("command", nargs="+")
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location("fixture", args.bundle / "qualify.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.BUNDLE = args.bundle.resolve()
    Atspi.init()

    class AppImage(module.SelfLifecycle):
        def test_gui(self):
            run(self, args)

    suite = unittest.TestSuite([AppImage("test_gui")])
    sys.exit(not unittest.TextTestRunner().run(suite).wasSuccessful())


if __name__ == "__main__":
    main()
