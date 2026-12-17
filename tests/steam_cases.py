# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Steam folder layouts, shared by Leptron's tests and the conformance test
that runs the same layouts against Lepton's own resolver.

build(name, home, outside) lays out case NAME under HOME (OUTSIDE is a
folder outside the home) and returns the expected state: found, absent,
flatpak or refused.
"""
import os
from pathlib import Path


def steam(folder):
    folder = Path(folder)
    (folder / "compatibilitytools.d").mkdir(parents=True)
    (folder / "steam.sh").write_text("")
    return folder


def build(name, home, outside):
    home, outside = Path(home), Path(outside)
    share = home / ".local/share/Steam"
    root = home / ".steam/root"
    if name == "root-link":
        steam(share)
        root.parent.mkdir(parents=True)
        root.symlink_to(share)
        return "found"
    if name == "share-only":
        steam(share)
        return "found"
    if name == "root-only":
        steam(root)
        return "found"
    if name == "two-roots":
        steam(share)
        steam(root)
        return "refused"
    if name == "flatpak-only":
        (home / ".var/app/com.valvesoftware.Steam").mkdir(parents=True)
        return "flatpak"
    if name == "none":
        return "absent"
    if name == "broken-link":
        root.parent.mkdir(parents=True)
        root.symlink_to(home / "removed-steam")
        return "absent"
    if name == "world-writable":
        steam(share)
        os.chmod(str(share), 0o777)
        return "refused"
    if name == "link-outside-not-steam":
        (outside / "not-steam").mkdir(parents=True)
        root.parent.mkdir(parents=True)
        root.symlink_to(outside / "not-steam")
        return "refused"
    if name == "link-outside-steam":
        steam(outside / "steam")
        root.parent.mkdir(parents=True)
        root.symlink_to(outside / "steam")
        return "found"
    raise ValueError(name)


CASES = ("root-link", "share-only", "root-only", "two-roots", "flatpak-only", "none", "broken-link",
         "world-writable", "link-outside-not-steam", "link-outside-steam")

# A closed Steam's config.vdf with no compatibility tool mappings yet.
CONFIG_VDF = '''"InstallConfigStore"
{
\t"Software"
\t{
\t\t"Valve"
\t\t{
\t\t\t"Steam"
\t\t\t{
\t\t\t\t"AutoUpdateWindowEnabled"\t\t"0"
\t\t\t}
\t\t}
\t}
}
'''


class FakeRuntimeCalls:
    """runtime.call for profile-other and profile-retention, recording calls."""

    def __init__(self, other):
        self.other = other
        self.calls = []

    def __call__(self, tool, args, timeout):
        args = [str(arg) for arg in args]
        self.calls.append(args)
        yes = "--yes" in args
        expect = args[args.index("--expect") + 1] if "--expect" in args else None
        if args[:2] == ["profile-other", "list"]:
            return {"status": "ok", "result": {"profiles": self.other}}
        if args[:2] == ["profile-other", "remove"]:
            path = args[args.index("--profile") + 1]
            digest = "other-" + path
            if not yes:
                return {"status": "ok", "result": {"state": "planned", "digest": digest}}
            assert expect == digest, (expect, digest)
            return {"status": "ok", "result": {"state": "removed"}}
        if args[0] == "profile-retention":
            if not yes:
                return {"status": "ok", "result": {"state": "planned", "digest": "main",
                                                   "plan": {"digest": "main", "other_profiles": []}}}
            assert expect == "main", expect
            return {"status": "ok", "result": {"state": "applied"}}
        raise AssertionError(args)
