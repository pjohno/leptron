# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Plan and confirm a single handoff to Leptron's local installation authority."""
import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile

import leptron
from leptron import installer, releases, self_auth, self_releases, ui
from leptron.releases import ReleaseError


def select(args, transport):
    wanted = releases.parse_version(args.requested_version) if args.requested_version else None
    if args.requested_version is not None and not wanted:
        raise ReleaseError("version", "Expected an exact Leptron version.")
    if wanted and wanted.is_prerelease and not args.prereleases:
        raise ReleaseError("prerelease", "Use --prereleases to select a prerelease.")
    items = self_releases.discover_items(transport)
    eligible = [v for v in items if args.prereleases or not v.is_prerelease]
    if wanted and wanted not in eligible:
        raise ReleaseError("not-found", "The requested release is unavailable.")
    if not eligible:
        raise ReleaseError("no-stable-releases" if items else "no-releases", "No eligible Leptron release.")
    chosen = wanted or max(eligible)
    if chosen <= releases.Version("v" + leptron.__version__):
        raise ReleaseError("not-newer", "No newer release selected. Use self rollback for a local rollback.")
    item = items[chosen]
    assets = {a["name"]: {"id": a.get("id"), "size": a["size"]} for a in item["assets"]}
    ids = [a["id"] for a in assets.values()]
    if (any(type(i) is not int or i <= 0 for i in [item.get("id"), *ids]) or len(set(ids)) != len(ids)):
        raise self_releases.malformed("Missing or duplicate GitHub release or asset identifiers.")
    return item, {"repository": self_releases.REPOSITORY, "tag": chosen.tag, "id": item["id"],
                  "published_at": item["published_at"], "assets": assets, "prereleases": args.prereleases,
                  "requested": wanted.tag if wanted else None}


def preflight(layout, operation):
    if not self_releases.inventory()["managed"]:
        raise ReleaseError("unmanaged-installation", "Run the active, installed Leptron CLI.")
    state, _ = installer.installation_state(layout, operation)
    if state["current"] != leptron.__version__:
        raise ReleaseError("plan-changed", "The active installation changed.")
    return state


def review(layout, staged, selection):
    if staged is None:
        return installer.review(layout, "rollback", None, None)
    plan = installer.review(layout, "update", staged.version, selection,
                            staged.sums[staged.archive.name], staged.installer_sha256, staged.launcher_sha256,
                            staged.sources_sha256)
    if (plan["installation"]["policy_sha256"] != staged.policy_digest
            or plan["manifest_sha256"] != staged.manifest_digest):
        raise ReleaseError("plan-changed", "The trust policy or signed release changed during review.")
    return plan


def unknown(detail):
    return 1, {"status": "error", "source": "leptron", "reason": "outcome-unknown",
               "state": "unknown", "recovery_required": None,
               "message": f"{detail} Check self status and run the local installer with --recover before retrying."}


def handoff(script, archive, plan, digest):
    # No user shell, environment startup files, test hooks or bundled Python/Qt paths.
    env = {key: os.environ[key] for key in ("HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CONFIG_HOME")
           if key in os.environ}
    env["PATH"] = os.defpath
    args = ["/bin/sh", os.path.abspath(script), "--json", "--checked",
            os.path.abspath(archive) if archive else "--rollback"]
    request = json.dumps({"digest": digest, "selection": plan["selection"]}).encode("ascii")
    try:
        child = subprocess.run(args, input=request, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               cwd="/", env=env, timeout=300)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        return unknown("The installer was interrupted.")
    except OSError as exc:
        return unknown(f"Installer communication failed ({exc}).")
    try:
        reply = json.loads(child.stdout)
    except (ValueError, RecursionError):
        return unknown("No valid installer response.")
    expected = {0: "ok", 1: "error", 2: "usage", 3: "refused", 4: "busy"}
    operation = "install" if archive else "rollback"
    if (child.returncode not in expected or not isinstance(reply, dict) or reply.get("product") != "leptron"
            or reply.get("status") != expected[child.returncode] or reply.get("operation") != operation
            or not isinstance(reply.get("message"), str)):
        return unknown("Unexpected installer response.")
    if child.returncode == 0 and (reply.get("digest") != digest or reply.get("recovery_required") is not False
                                  or reply.get("active_version") != plan["target"]
                                  or reply.get("previous_version") != plan["installation"]["current"]
                                  or reply.get("state") != ("installed" if archive else "rolled-back")):
        return unknown("The installer did not confirm the reviewed activation.")
    result = dict(reply, source="leptron", installer=reply, installer_exit=child.returncode, operation=plan["operation"])
    if reply.get("state") == "cancelled" and reply.get("recovery") == "restored":
        result.update(status="error", reason="activation-failed")
        return 1, result
    return (3 if child.returncode == 4 else child.returncode), result


def run(args, transport=None):
    # Unwind subprocess.run (kill and reap) before ExitStack removes its inputs.
    previous = signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        return _run(args, transport)
    except KeyboardInterrupt:
        return unknown("Self-management was interrupted.")
    finally:
        signal.signal(signal.SIGTERM, previous)


def _run(args, transport):
    if args.yes != (args.expect is not None) or (args.expect is not None and
                                                not re.fullmatch("[a-f0-9]{64}", args.expect)):
        raise ReleaseError("confirmation-required", "Checked execution requires --yes --expect DIGEST.")
    if not args.dry_run and not args.yes and not ui.interactive(args):
        raise ReleaseError("confirmation-required", "Preview with --dry-run, then use --yes --expect DIGEST.")
    layout = installer.Layout()
    original = preflight(layout, args.self_command)
    with contextlib.ExitStack() as stack:
        selection = staged = None
        if args.self_command == "update":
            transport = transport or releases.Transport(strict_pages=True)
            item, selection = select(args, transport)
            staged = stack.enter_context(self_auth.stage(item, transport))
        plan = review(layout, staged, selection)
        if plan["installation"] != original:
            raise ReleaseError("plan-changed", "The installation changed during review.")
        digest = installer.confirmation_digest(plan)
        summary = (f"Leptron {args.self_command}: {original['current']} -> {plan['target']}\n"
                   f"Destination: {plan['destination']}\nAuthentication: {plan['authentication']}\nPlan: {digest}")
        if args.dry_run:
            return 0, {"status": "ok", "state": "planned", "source": "leptron", "digest": digest,
                       "plan": plan, "message": summary}
        if args.yes:
            if digest != args.expect:
                raise ReleaseError("plan-changed", "The reviewed plan changed. Request a fresh preview.")
        else:
            ui.say(summary)
            if not ui.ask("Continue?"):
                raise ReleaseError("cancelled", "Nothing was changed.")

        if staged:
            _, latest = select(args, transport)
            if latest != selection:
                raise ReleaseError("plan-changed", "The selected GitHub release changed.")
            script, archive = staged.installer, staged.archive
        else:
            # A stable private copy survives a concurrent switch or pruning of the source version.
            tmp = stack.enter_context(tempfile.TemporaryDirectory(prefix="leptron-rollback-"))
            script, archive = Path(tmp) / "install.sh", None
            shutil.copyfile(leptron.PROGRAM / "install.sh", script)
            if releases.sha256_file(script) != original["installer_sha256"]:
                raise ReleaseError("plan-changed", "The installed rollback script changed.")
        if review(layout, staged, selection) != plan:
            raise ReleaseError("plan-changed", "The local installation changed before handoff.")
        if staged:
            staged.recheck()
        return handoff(script, archive, plan, digest)
