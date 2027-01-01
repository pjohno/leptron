# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Library application settings and the versioned Runtime bridge."""

import contextlib
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

from leptron import catalogue, discovery, library_format as fmt, menu, runtime, settings, transactions, ui


class RuntimeFailure(Exception):
    def __init__(self, outcome):
        super().__init__(outcome.get("message"))
        self.outcome = outcome


def require_ok(result):
    if result["status"] not in ("ok", "new"):
        raise RuntimeFailure(result)
    return result["result"]


def session_runtime(capability, wanted=None):
    found = discovery.discover()
    if wanted and discovery.looks_like_path(wanted):
        tool = str(Path(wanted).expanduser().resolve())
        entries = [entry for entry in found["runtimes"] if entry["root"] == tool]
    else:
        if wanted:
            entry, problem = discovery.choose(wanted, found)
            if problem:
                raise transactions.Refusal(problem["reason"], problem["message"])
            entries = [entry]
        else:
            entries = [entry for entry in found["runtimes"] if entry["state"] == "ready" and
                       capability in (entry.get("describe") or {}).get("capabilities", [])]
        if not entries:
            raise transactions.Refusal("runtime-unavailable", "Install or select a compatible Lepton Runtime.")
        tool = entries[0]["root"]
    # Discovery's description is checked against the Runtime's files, so a
    # ready entry needs no second describe; anything else is asked directly.
    ready = [entry for entry in entries if entry["state"] == "ready" and entry.get("describe")]
    if ready:
        desc = runtime.outcome(tool, "ok", source="runtime", exit_code=0, result=ready[0]["describe"])
    else:
        desc = runtime.describe(tool)
    require_ok(desc)
    problem = runtime.require(desc, capability)
    if problem:
        raise RuntimeFailure(problem)
    return tool, desc["result"]


def app_config(app):
    chosen = transactions.selection()
    selection, package = transactions.resolve(app)
    if (selection["path"], selection["id"]) != (str(chosen[0]), chosen[1]):
        raise transactions.Refusal("library-changed", "The selected Library changed. Try again.")
    with transactions.locked(chosen, package) as root:
        _, config, apk = fmt.load_app(root, package)
    return chosen, package, config, apk


def preference(config):
    return config.get("preferred_runtime", config.get("standalone_tool"))


short_name = discovery.short_name


def usable(capability):
    found = discovery.discover()
    return [entry for entry in found["runtimes"] if entry["state"] == "ready" and entry["reason"] != "previous-copy"
            and capability in (entry.get("describe") or {}).get("capabilities", [])]


def app_runtime(config, wanted, capability, args=None, package=None):
    """The Runtime for an app: WANTED, its preferred one, or (with ARGS, for
    a launch) the only usable one or the person's choice, which is saved as
    the app's preferred Runtime (decision D2)."""
    missing = None
    if not wanted:
        saved = preference(config)
        if isinstance(saved, dict):
            wanted = saved.get("tool_id") or saved.get("path")
            if wanted and args is not None and package and getattr(args, "command", None) == "run":
                if discovery.looks_like_path(wanted):
                    if Path(wanted).expanduser().exists():
                        return session_runtime(capability, wanted)
                else:
                    try:
                        return session_runtime(capability, wanted)
                    except transactions.Refusal as exc:
                        if exc.reason != "not-found":
                            raise
                missing, wanted = wanted, None
    if not wanted and args is not None and package:
        entries = usable(capability)
        made_with = profile_kind(transactions.selection()[0], package)
        entries = [entry for entry in entries
                   if not kind_conflict(config, package, made_with, entry.get("describe"))]
        chosen = None
        if len(entries) == 1:
            chosen = entries[0]
        elif len(entries) > 1 and ui.interactive(args):
            prompt = (f'Runtime "{missing}" is missing. Which one should run {package}?' if missing else
                      "{} has no Lepton Runtime yet. Which one should it use?".format(config.get("name") or package))
            index = ui.choose(prompt,
                              ["{} ({})".format(short_name(e), discovery.PLACE_TEXT[e["place"]]) for e in entries])
            chosen = entries[index] if index is not None else None
        if missing and not entries:
            raise transactions.Refusal("runtime-unavailable", f'Install "{missing}" to recover data or install a '
                                       f'compatible Runtime and reset with leptron profile remove {package} canonical.')
        if chosen is not None and getattr(args, "command", None) == "run":
            # New launchers save only after Android starts the app. Older ones
            # still need Leptron to remember a first choice.
            records_launch = "launch-remembers-runtime" in (chosen.get("describe") or {}).get("capabilities", [])
            if missing:
                ui.say(f'Runtime "{missing}" is missing. Trying {short_name(chosen)}.')
            if missing or records_launch:
                return session_runtime(capability, chosen["root"])
        if chosen is not None:
            remember_runtime(package, chosen)
            ui.say("{} will use Lepton Runtime {}. Change it with 'leptron runtime use R --app {}'.".format(
                config.get("name") or package, short_name(chosen), package))
            wanted = chosen["root"]
        elif entries:
            raise transactions.Refusal("runtime-choice-required", "Choose a Lepton Runtime for this app: {}. For "
                                       "example 'leptron runtime use {} --app {}'.".format(
                                           ", ".join(short_name(e) for e in entries), short_name(entries[0]), package),
                                       candidates=[short_name(e) for e in entries])
    if not wanted:
        raise transactions.Refusal("runtime-choice-required", "Install a Lepton Runtime first: see 'leptron runtime "
                                   "available' and 'leptron runtime install VERSION'.")
    return session_runtime(capability, wanted)


def profile_kind(root, package, tool=None, desc=None):
    """The kind of Runtime the app's App Profile was made with: {gapps: bool
    or None, form_factor, image_id}, or None when there is no pinned profile
    or no Runtime can say. A Runtime's own launch check still guards an
    unknown case."""
    profile = Path(root) / fmt.PROFILES / package
    if not fmt.exists(profile):
        return None
    try:
        if tool is None or "profile-status" not in (desc or {}).get("capabilities", []):
            tool, _ = session_runtime("profile-status")
    except (transactions.Refusal, RuntimeFailure):
        return None
    checked = runtime.call(tool, ["profile", "status", "--profile", profile, "--library", root], 90)
    if checked.get("status") != "ok":
        return None
    metadata = (checked.get("result") or {}).get("metadata") or {}
    pin = metadata.get("runtime") if isinstance(metadata, dict) else None
    if not isinstance(pin, dict) or not pin:
        return None
    # Profiles from before Android TV Runtimes do not say: they are standard.
    return {"gapps": pin["gapps"] if isinstance(pin.get("gapps"), bool) else None,
            "form_factor": "tv" if pin.get("form_factor") == "tv" else "phone", "image_id": pin.get("image_id")}


def kind_conflict(config, package, made_with, desc):
    """(reason, message) when DESC's Runtime is of another kind than the App
    Profile's, else None: standard or Android TV, with or without Google
    apps. An app keeps the kind of Runtime its data was made with; deleting
    its App Profile frees the choice again."""
    if not made_with or not desc or made_with.get("image_id") and made_with["image_id"] == desc.get("image_id"):
        return None
    name = config.get("name") or package
    delete = f"delete its App Profile first to switch: leptron profile remove {package} canonical."
    wanted = made_with.get("form_factor")
    if wanted and wanted != discovery.form_factor(desc):
        kind = "an Android TV" if wanted == "tv" else "a standard"
        return "profile-form-factor", (f"{name}'s data was made with {kind} Lepton Runtime. Choose {kind} Runtime, "
                                       f"or {delete}")
    before, has = made_with.get("gapps"), desc.get("gapps")
    if isinstance(before, bool) and isinstance(has, bool) and before != has:
        kind = "with" if before else "without"
        return "profile-google-apps", (f"{name}'s data was made with a Lepton Runtime {kind} Google apps (GApps). "
                                       f"Choose a Runtime {kind} Google apps, or {delete}")
    return None


def require_same_kind(config, package, made_with, desc):
    conflict = kind_conflict(config, package, made_with, desc)
    if conflict:
        raise transactions.Refusal(*conflict)


def remember_runtime(package, entry):
    chosen = transactions.selection()
    assignment = {"path": entry["root"], "tool_id": (entry.get("describe") or {}).get("tool_id") or entry["tool_id"]}
    with transactions.locked(chosen, package, write=True) as root:
        directory, config, _ = fmt.load_app(root, package, verify=True)
        transactions.ensure_selected(chosen)
        fmt.atomic_json(directory / "config.json", dict(config, preferred_runtime=assignment, standalone_tool=assignment))


def set_runtime(args):
    if args.new_apps:
        raise transactions.Refusal("invalid-options", "Choose either --app or --new-apps.")
    chosen, package, config, _ = app_config(args.app)
    assignment = desc = None
    if not args.default:
        if not args.runtime:
            raise transactions.Refusal("runtime-choice-required", "Give a Runtime or use --default to clear the preference.")
        tool, desc = session_runtime("library-profile", args.runtime)
        require_same_kind(config, package, profile_kind(chosen[0], package, tool, desc), desc)
        assignment = {"path": tool, "tool_id": desc["tool_id"]}
    elif args.runtime:
        raise transactions.Refusal("runtime-choice-required", "Use either a Runtime or --default.")
    with transactions.locked(chosen, package, write=True) as root:
        directory, config, _ = fmt.load_app(root, package, verify=True)
        transactions.ensure_selected(chosen)
        legacy = config.get("standalone_tool")
        if assignment and isinstance(legacy, dict):
            legacy = {key: value for key, value in legacy.items() if key != "runtime_fingerprint"}
            legacy.update(assignment)
        else:
            legacy = assignment
        fmt.atomic_json(directory / "config.json", dict(config, preferred_runtime=assignment, standalone_tool=legacy))
    result = {"package": package, "name": config.get("name") or package, "preferred_runtime": assignment,
              "version": (desc or {}).get("version"), "runtime_name": short_name(desc) if desc else None}
    stale = [row for row in (shortcuts_of_app(chosen, package) or []) if assignment and row["tool"] != desc["tool_id"]]
    result["stale_shortcuts"] = len(stale)
    version = result["runtime_name"]
    if stale and ui.interactive(args) and ui.ask("Also point its {} Steam shortcut{} at Lepton Runtime {}?".format(
            len(stale), "" if len(stale) == 1 else "s", version)):
        from argparse import Namespace
        try:
            done = steam_update(Namespace(app=package, google_play=False, runtime=args.runtime, dry_run=False,
                                          json=False))
            result["shortcuts_updated"] = len(done["shortcuts"])
        except transactions.Refusal as exc:
            result["shortcuts_message"] = str(exc)
    return result


def launch_token(chosen, config, candidate, tool, desc):
    """Bind a compatible selection to the exact Library app and Runtime."""
    pending = (candidate["config"]["revision"], bool(candidate["rejected"])) if candidate else None
    return transactions.plan_digest([chosen, config["package"], config["revision"], pending, str(tool),
                                     desc.get("tool_id"), desc.get("version"), desc.get("image_id")])


def launch(args, apply=False):
    if apply and (args.dry_run or args.yes or args.expect or args.accept_unverified or args.obb
                  or args.replace_same_version):
        raise transactions.Refusal("invalid-options", "Preview and verify the APK during staging, before using --now.")
    sign_in = getattr(args, "google_sign_in", False)
    if apply and sign_in:
        raise transactions.Refusal("invalid-options", "Sign in to Google with 'leptron run APP --google-sign-in'.")
    app = args.file if apply else args.app
    chosen, package, config, file = app_config(app)
    expected = getattr(args, "expect", None)
    if expected is not None and not args.runtime:
        raise transactions.Refusal("runtime-choice-required", "Choose the reviewed Runtime.")
    tool, desc = app_runtime(config, getattr(args, "runtime", None), "launch-checked-revision", args, package)
    if preference(config) is None:
        _, config, file = app_config(app)[1:]
    if not apply and getattr(args, "json", False) and "launch-json" not in desc["capabilities"]:
        raise transactions.Refusal("runtime-capability", "Use plain output or choose a Runtime with structured launches.")
    if sign_in:
        if desc.get("gapps") is not True:
            raise transactions.Refusal("runtime-without-google-play", "Google sign-in needs a Lepton Runtime with "
                                       "Google apps (GApps). Choose one with --runtime.")
        if "launch-google-sign-in" not in desc["capabilities"]:
            raise transactions.Refusal("runtime-capability", "This Lepton Runtime is too old for Google sign-in "
                                       "from Leptron. Install a newer Runtime with Google apps.")
    if not apply:
        require_same_kind(config, package, profile_kind(chosen[0], package, tool, desc), desc)
    with transactions.locked(chosen, package) as root:
        _, current, checked = fmt.load_app(root, package, verify=True)
        if current != config or file != checked:
            raise transactions.Refusal("app-changed", "The Library app changed while choosing its Runtime. Try again.")
        candidate = fmt.load_candidate(checked.parent, current, verify=True)
    if expected is not None:
        if expected != launch_token(chosen, current, candidate, tool, desc):
            raise transactions.Refusal("plan-changed", "The application or Runtime changed. Refresh before playing.")
        # The Runtime's own launch checks the App Profile and offers any
        # migration it needs, as it does for Steam.
        transactions.ensure_selected(chosen)
    entry, problem = runtime.entry_point(tool)
    if problem:
        raise RuntimeFailure(problem)
    command = [entry, "launch", "--package", package, "--expect-library", chosen[1],
               "--expect-revision", current["revision"], "--expect-candidate",
               candidate["config"]["revision"] if candidate and not candidate["rejected"] else ""]
    if args.json and "launch-json" in desc["capabilities"]:
        command.append("--json")
    if apply:
        command.append("--apply-only")
    if sign_in:
        command.append("--google-sign-in")
        # The app's data now belongs to this Runtime, as after a first
        # launch (a sign-in never reaches the app's own start).
        remember_runtime(package, {"root": str(tool), "describe": desc, "tool_id": desc["tool_id"]})
    if args.json and "--json" not in command:
        raise transactions.Refusal("runtime-capability", "Use plain output or choose a Runtime with structured launches.")
    return subprocess.call(command + ["--", str(file)])


def library_sessions(chosen, rows):
    """Only exact canonical profile paths identify a Library launch, including Steam."""
    base = chosen[0] / fmt.PROFILES
    active = {}
    for row in rows:
        path = row.get("data")
        if not isinstance(path, str) or row.get("state") not in ("running", "paused", "stopping"):
            continue
        package = Path(path).name
        if fmt.PACKAGE.fullmatch(package) and str(base / package) == path:
            active.setdefault(package, []).append(row)
    result = []
    for package, group in active.items():
        row = group[0]
        token = None
        identifier = row.get("id")
        if (len(group) == 1 and row["state"] == "running" and row.get("manageable") is True
                and isinstance(identifier, str) and fmt.DIGEST.fullmatch(identifier)):
            token = transactions.plan_digest([chosen, package, identifier])
        result.append(dict(row, package=package, stop_token=token))
    return result


def sessions(args):
    tool, _ = session_runtime("sessions", getattr(args, "runtime", None))
    rows = require_ok(runtime.call(tool, ["sessions"], 30))["sessions"]
    if getattr(args, "library", False) or getattr(args, "expect", None) is not None:
        chosen = transactions.selection()
        active = library_sessions(chosen, rows)
        if args.command == "session":
            return {"sessions": active, "library": {"id": chosen[1], "path": str(chosen[0])}}
        selected = next((row for row in active if row["package"] == args.app), None)
        if not selected or not selected["stop_token"] or selected["stop_token"] != args.expect:
            raise transactions.Refusal("session-changed", "The session changed or cannot be stopped safely.")
        transactions.ensure_selected(chosen)
        require_ok(runtime.call(tool, ["stop", selected["id"]], 120))
        return {"stopped": [selected["id"]]}
    if args.command == "stop":
        matches = [row for row in rows if row.get("manageable") is True and row.get("state") == "running"]
        if not args.all:
            chosen, package, _, _ = app_config(args.app)
            profile = str(chosen[0] / fmt.PROFILES / package)
            matches = [row for row in matches if row.get("data") == profile]
            transactions.ensure_selected(chosen)
        for row in matches:
            require_ok(runtime.call(tool, ["stop", row["id"]], 120))
        return {"stopped": [row["id"] for row in matches]}
    if args.session_command == "info":
        matches = [row for row in rows if args.session in (row.get("id"), row.get("name"))]
        if len(matches) != 1:
            raise transactions.Refusal("session-not-found", "Use an exact session name or ID shown by 'leptron session list'.")
        return {"session": matches[0]}
    return {"sessions": rows}


def sharing(args):
    action = args.config_command
    if action == "share" and args.defaults:
        if args.app or args.name or args.path or args.writable:
            raise transactions.Refusal("invalid-options", "Use --defaults on its own to list suggested folders.")
        return {"defaults": list(fmt.DEFAULTS)}
    if not args.app or action == "share" and (not args.name or not args.path):
        raise transactions.Refusal("invalid-options", "Specify the app, and a name and path for a new share.")
    chosen, package, _, _ = app_config(args.app)
    with transactions.locked(chosen, package, write=action != "show") as root:
        directory, config, _ = fmt.load_app(root, package)
        value = fmt.share_config(config)
        if action in ("video", "hotplug"):
            key = "video_hwaccel" if action == "video" else "gamepad_hotplug"
            saved = config.get("launch_settings")
            saved = dict(saved) if isinstance(saved, dict) else {}
            saved[key] = args.state == "on"
            if saved != config.get("launch_settings"):
                transactions.ensure_selected(chosen)
                fmt.atomic_json(directory / "config.json", dict(config, launch_settings=saved))
                config = dict(config, launch_settings=saved)
        elif action == "media":
            kept = [item for item in value.get("defaults") or [] if item.partition(":")[0] not in fmt.MEDIA]
            defaults = kept + (list(fmt.MEDIA) if args.state == "on" else [])
            value = {key: item for key, item in value.items() if key != "defaults"}
            if defaults:
                value["defaults"] = defaults
            if value != config.get("shared_folders", {}):
                transactions.ensure_selected(chosen)
                fmt.atomic_json(directory / "config.json", dict(config, shared_folders=value))
        elif action != "show":
            original = value.get("custom", [])
            custom = [item for item in original if item["name"].casefold() != args.name.casefold()]
            if action == "share":
                source = Path(args.path).expanduser().absolute()
                fmt.real_dir(source)
                record = {"name": args.name, "path": str(source), "read_only": not args.writable}
                if not fmt.custom_share(record) or args.name in (".", "..") or "\\" in args.name:
                    raise transactions.Refusal("invalid-share", "Choose a simple folder name and an absolute path.")
                if library_overlap(source, root):
                    raise transactions.Refusal("invalid-share", "Shared folders must be separate from this Library.")
                custom.append(record)
            value = dict(value, custom=custom)
            if value != config.get("shared_folders", {}):
                transactions.ensure_selected(chosen)
                fmt.atomic_json(directory / "config.json", dict(config, shared_folders=value))
    saved = preference(config)
    defaults = discovery.launch_defaults(saved.get("path") if isinstance(saved, dict) else None)
    return dict({"package": package, "shared_folders": value, "media_shared": fmt.media_shared(value),
                 "preferred_runtime": saved}, **fmt.switches(config, defaults))


def library_overlap(first, second):
    return first == second or first in second.parents or second in first.parents


def backup_size(root, item):
    """Bytes one Library backup uses: what deleting it frees. A Runtime that
    hard-links backups (#79) reports it (own_bytes); otherwise the allocated
    bytes. None if the count is incomplete."""
    path = Path(item.get("path") or "")
    base = root / ".lepton/backups"
    try:
        if (path.parent.parent != base or path.resolve(strict=True) != path
                or str(path.relative_to(base)) != item.get("id") or not path.is_dir()):
            return None
    except (OSError, RuntimeError, ValueError):
        return None
    own = item.get("own_bytes")
    if type(own) is int and own >= 0:
        return own
    return allocated_size(path)


def allocated_size(path):
    # Android files owned by subordinate IDs may need Podman's user namespace.
    for prefix in ([], ["podman", "unshare"]):
        try:
            result = subprocess.run(prefix + ["du", "-sx", "-B1", "--", str(path)],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, timeout=60)
            if result.returncode == 0:
                return int(result.stdout.split()[0])
        except (OSError, subprocess.TimeoutExpired, ValueError, IndexError):
            return None
    return None


def profile_details(args, result):
    """Optional inventory for the selected Library, including orphaned backups."""
    chosen = transactions.selection()
    root = chosen[0]
    if result["library"] != {"path": str(root), "id": chosen[1]}:
        raise transactions.Refusal("library-changed", "Refresh the selected Library.")
    if getattr(args, "other", False) and not args.kept:
        result = with_other_data(args, result)
    else:
        result["other_searched"] = False
    base = root / fmt.PROFILES
    for row in result["profiles"]:
        if row["kind"] not in ("canonical", "retained"):
            if row.get("size_complete") is not True:
                row["size"] = None
            continue
        path = base / row["package"]
        row["size"] = None
        try:
            if (row["state"] == "present" and path.resolve() == path and path.is_dir()
                    and str(path) == row["profile"]):
                info = path.stat()
                row["identity"] = [info.st_dev, info.st_ino]
                row["size"] = allocated_size(path)
        except (OSError, RuntimeError):
            row["state"] = "unavailable"
    try:
        tool, _ = session_runtime("migrate", args.runtime)
        records = require_ok(runtime.call(tool, ["migrate", "backups", "--library", root], 90))["backups"]
        result["backups"] = [dict(id=item["id"], package=item["package"], path=item["path"],
                                  time=item.get("time"), reason=item.get("reason"), size=backup_size(root, item),
                                  damaged=item.get("damaged") is True,
                                  linked=[path for path in item.get("linked") or [] if isinstance(path, str)]
                                  if isinstance(item.get("linked"), list) else [])
                             for item in records if fmt.PACKAGE.fullmatch(item["package"])]
    except (transactions.Refusal, RuntimeFailure):
        result["backups"] = None
    transactions.ensure_selected(chosen)
    return result


def profiles(args):
    action = args.profile_command
    if action == "list":
        report = catalogue.read()
        root = Path(report["library"]["path"])
        result = []
        for item in report["apps"]:
            canonical = root / fmt.PROFILES / item["package"]
            recorded = item["android_installation"]["records"]
            if fmt.exists(canonical):
                kept = fmt.exists(canonical / ".lepton-retained.json")
                result.append({"package": item["package"], "profile": str(canonical), "kind": "retained" if kept else "canonical",
                               "state": "present" if not canonical.is_symlink() else "unsafe"})
            result.extend(dict(row, package=item["package"], kind="recorded")
                          for row in recorded if row["profile"] != str(canonical))
        # Retained canonical directories can outlive their app entry.
        base = root / fmt.PROFILES
        if base.is_dir() and not base.is_symlink():
            present = {item["package"] for item in report["apps"]}
            for item in sorted(base.iterdir()):
                if item.name not in present and fmt.PACKAGE.fullmatch(item.name):
                    kept = fmt.exists(item / ".lepton-retained.json")
                    result.append({"package": item.name, "profile": str(item), "kind": "retained" if kept else "unassociated",
                                   "state": "unsafe" if item.is_symlink() else "present"})
        kept_state = "local-marker-only"
        if args.kept or args.runtime:
            try:
                tool, _ = session_runtime("profile-retention", args.runtime)
                checked = require_ok(runtime.call(tool, ["profile-retention", "list", "--library", root,
                                                         "--library-id", report["library"]["id"]], 90))["profiles"]
            except (transactions.Refusal, RuntimeFailure):
                if args.runtime:
                    raise
            else:
                kept_state = "checked"
                paths = {item["profile"] for item in checked}
                result = [item for item in result if item["profile"] not in paths] + [
                    item for item in checked if item["state"] != "active"]
        if args.kept:
            result = [item for item in result if item["kind"] == "retained"]
        inventory = {"profiles": result, "retention_evidence": kept_state}
        if getattr(args, "details", False):
            inventory["library"] = {key: report["library"][key] for key in ("path", "id")}
            return profile_details(args, inventory)
        return inventory

    wanted = getattr(args, "runtime", None)
    library_root, identity, _ = transactions.selection()
    common = ["--library", library_root]
    if action in {"backups", "restore", "delete-backup"}:
        capability = "profile-backup" if action != "backups" else "migrate"
        tool, _ = session_runtime(capability, wanted)
        if action == "delete-backup":
            command = ["profile", "delete-backup", "--backup-id", args.backup, *common]
        elif action == "restore":
            command = ["profile", "restore-backup", "--backup-id", args.backup, *common]
        else:
            command = ["migrate", "backups", *common]
            if args.app is not None:
                _, package = transactions.resolve(args.app)
                command.extend(["--package", package])
    else:
        raw = getattr(args, "app", None)
        if action in {"info", "inspect", "reconstruct"} and discovery.looks_like_path(raw):
            profile = Path(raw).expanduser().absolute()
            package = getattr(args, "package", None)
        else:
            chosen, package, _, _ = app_config(raw)
            profile = chosen[0] / fmt.PROFILES / package
        capability = {"info": "profile-status", "google-id": "google-device-id", "inspect": "profile-inspect",
                      "reconstruct": "profile-reconstruct", "copy": "profile-copy-checked", "backup": "profile-backup",
                      "migrate": "migrate-link-downloads" if getattr(args, "link_downloads", False) else "migrate",
                      "repair": "recover-base", "reset": "reset"}[action]
        tool, _ = session_runtime(capability, wanted)
        if action == "google-id":
            command = ["google-device-id", "--profile", profile]
        elif action in {"info", "inspect", "reconstruct"}:
            command = ["profile", "status" if action == "info" else action, "--profile", profile, *common]
            if action != "info":
                if package:
                    command.extend(["--package", package])
                for item in args.source_runtime:
                    command.extend(["--source-runtime", item])
                if action == "reconstruct":
                    if args.backup:
                        command.extend(["--backup", args.backup])
                    if args.accept_asserted:
                        command.append("--accept-asserted")
                    if args.undo:
                        command.append("--undo")
        elif action == "copy":
            command = ["profile", "copy", "--checked", "--package", package, "--from", args.source, *common]
            if args.replace:
                command.append("--replace-existing")
        elif action == "backup":
            command = ["profile", "backup", "--package", package, *common]
        elif action == "migrate":
            command = ["migrate", "apply" if args.yes and args.expect else "plan", "--package", package, *common]
            if args.accept_unverified:
                command.append("--accept-unverified")
            if args.link_downloads:
                command.append("--link-downloads")
        else:
            command = ["reset" if action == "reset" else "recover-base", "--profile", profile, *common]
    if getattr(args, "yes", False) and not (action == "migrate" and not args.expect):
        command.append("--yes")
    if action == "reset" and args.yes and not args.expect:
        raise transactions.Refusal("confirmation-required", "Preview this reset and confirm the returned digest.")
    if getattr(args, "expect", None) and action in {"copy", "reset", "backup", "restore", "delete-backup", "migrate"}:
        command.extend(["--expect", args.expect])
    result = require_ok(runtime.call(tool, command, 1800))
    if action == "backups" and not args.json:
        result = dict(result, backups=[dict(item, size=backup_size(library_root, item))
                                       for item in result.get("backups", [])])
    return result


def maintain(args, action):
    chosen, package, config, _ = app_config(args.app) if action != "repair" else (
        transactions.selection(), transactions.resolve(args.app)[1], {}, None)
    root = chosen[0]
    profile = root / fmt.PROFILES / package
    if not fmt.exists(profile):
        return transactions.act_on_app(args, action)
    wanted = getattr(args, "runtime", None)
    try:
        tool, _ = (app_runtime(config, wanted, "library-maintenance") if preference(config) or wanted
                   else session_runtime("library-maintenance"))
    except transactions.Refusal as exc:
        if exc.reason == "runtime-unavailable" and not wanted and not preference(config):
            return transactions.act_on_app(args, action)
        raise
    command = ["library-maintenance", action, "--library", root, "--library-id", chosen[1], "--package", package]
    if args.yes and not args.dry_run:
        command.append("--yes")
    if args.expect and not args.dry_run:
        command.extend(["--expect", args.expect])
    result = require_ok(runtime.call(tool, command, 1800))
    return dict(result, package=package, plan=result.get("digest") or args.expect or "")


def dependencies(tool, desc, extra=()):
    if "runtime-dependencies" not in (desc or {}).get("capabilities", []):
        return {"state": "unknown", "reason": "runtime-capability"}
    from leptron import library
    command = ["runtime-dependencies", *extra]
    for identity, path in sorted(library.known(settings.load()).items()):
        command.extend(["--library-ref", path, identity])
    return require_ok(runtime.call(tool, command, 1800))


# Interface 1.12: only something running from a Runtime stops its removal;
# every other finding is a warning (decision 193).
NEVER_BLOCKED = "runtime-remove-never-blocked-by-checks"


def removal_rank(desc):
    """Newer removal rules first: 1.12 never lets a check stop removal,
    1.11 leaves apps and shortcuts to the person, 1.10 reports what uses the
    Runtime; then the newest interface and version."""
    desc = desc or {}
    capabilities = set(desc.get("capabilities") or [])
    interface = desc.get("interface")
    minor = interface.get("minor") if isinstance(interface, dict) else None
    return (NEVER_BLOCKED in capabilities,
            "runtime-remove-leaves-references" in capabilities, "runtime-remove-switches" in capabilities,
            minor if isinstance(minor, int) else -1, discovery.semantic(desc.get("version")))


def remover_for(tool, found, wanted=("runtime-remove-other",), required=True):
    """(root, description) of an installed Runtime that can remove the older
    Runtime TOOL for it (runtime-remove-other, interface 1.8), with every
    capability in WANTED; None when none has them and REQUIRED is False."""
    # The newest capable Runtime: it has the current removal rules.
    for entry in sorted(found["runtimes"], key=lambda e: removal_rank(e.get("describe")), reverse=True):
        desc = entry.get("describe") or {}
        if (entry["root"] != tool and entry["state"] == "ready" and not entry["duplicate"]
                and {"runtime-remove-other", *wanted} <= set(desc.get("capabilities", []))
                and not discovery.trust_problem(Path(entry["root"]))):
            return entry["root"], desc
    if not required:
        return None
    raise transactions.Refusal("runtime-capability", "This Runtime is too old to remove itself safely. Install a "
                               "newer Lepton Runtime (interface 1.8 or later), which can remove it; until then it "
                               "stays installed.")


# The Runtime reports these two blockers with the items behind them; Leptron
# resolves them itself by switching (or clearing) every listed item first.
APP_PREFERENCES = "Some Library applications still prefer this Runtime."
STEAM_SELECTIONS = "Steam still starts some shortcuts with this Runtime."


def removal_switches(tool, desc, found, wanted):
    """What Leptron changes before Runtime TOOL is removed: each Library app
    that prefers it, each Steam shortcut it starts and the choice for new
    apps move to another installed Runtime (WANTED, else the newest of the
    same kind, with or without Google apps). An app whose data needs the
    other kind keeps no preference instead and is asked next time. Nothing
    moves between standard and Android TV unless WANTED says so."""
    others = [entry for entry in found["runtimes"]
              if entry["state"] == "ready" and entry["reason"] != "previous-copy" and not entry["duplicate"]
              and entry["root"] != tool and entry.get("describe")]
    if wanted:
        entry, problem = discovery.choose(wanted, found)
        if problem:
            raise transactions.Refusal(problem["reason"], problem["message"])
        if not entry or entry not in others:
            raise transactions.Refusal("runtime-choice-required", "Switch to another installed, ready Runtime.")
        others = [entry] + [item for item in others if item is not entry]
    else:
        others = [e for e in others if discovery.form_factor(e["describe"]) == discovery.form_factor(desc)]
        others = ([e for e in others if e["describe"].get("gapps") == desc.get("gapps")]
                  + [e for e in others if e["describe"].get("gapps") != desc.get("gapps")])
    general = others[0] if others else None

    def label(entry):
        return short_name(dict(entry["describe"], path=entry["root"])) if entry else None

    def same(value):
        return isinstance(value, dict) and (value.get("tool_id") == desc["tool_id"] or (
            isinstance(value.get("path"), str) and os.path.realpath(value["path"]) == tool))

    apps, targets = [], {}
    try:
        chosen = transactions.selection()
    except transactions.Refusal:
        chosen = None
    if chosen:
        for directory in fmt.app_entries(chosen[0]):
            package = directory.name
            try:
                _, config, _ = fmt.load_app(chosen[0], package)
            except (ValueError, OSError):
                continue
            if not same(preference(config)):
                continue
            made_with = profile_kind(chosen[0], package)
            target = next((e for e in others if not kind_conflict(config, package, made_with, e["describe"])),
                          None)
            targets[package] = target
            apps.append({"package": package, "name": config.get("name") or package,
                         "to": target["root"] if target else None, "to_version": label(target)})
    shortcuts = []
    try:
        steam_root, rows, _ = shortcut_rows(None)
    except transactions.Refusal:
        steam_root, rows = None, []
    for row in rows:
        if row["tool"] != desc["tool_id"]:
            continue
        target = targets.get(row["package"], general) if row["kind"] == "library" else general
        if target is not None and not target["describe"].get("steam_registered"):
            target = next((e for e in others if e["describe"].get("steam_registered")), None)
        shortcuts.append({"appid": row["appid"], "name": row["name"], "account": row["account"],
                          "to_tool": target["describe"]["tool_id"] if target else None, "to_version": label(target)})
    default = settings.load().get("new_apps_runtime")
    if default is not None and (not isinstance(default, dict) or not default.get("tool_id")
                                or not isinstance(default.get("path"), str)):
        raise transactions.Refusal("runtime-preferred", "Check the saved Runtime selection for new apps first.")
    new_apps = None
    if default and same(default):
        new_apps = {"to": general["root"] if general else None, "to_version": label(general)}
    return {"apps": apps, "shortcuts": shortcuts, "new_apps": new_apps,
            "library": [str(chosen[0]), chosen[1]] if chosen else None,
            "steam": str(steam_root) if steam_root else None}


def covered(plan, switches):
    """The Runtime's blockers that Leptron's switches do not resolve."""
    apps = {item["package"] for item in switches["apps"]}
    library = (switches["library"] or [None])[0]
    moved = {item["appid"] & 0xFFFFFFFF for item in switches["shortcuts"] if item["to_tool"]}
    remaining = []
    for blocker in plan["blockers"]:
        if blocker == APP_PREFERENCES and all(row.get("library") == library and row.get("package") in apps
                                              for row in plan.get("assignments") or []):
            continue
        if blocker == STEAM_SELECTIONS and all(int(row.get("appid", -1)) & 0xFFFFFFFF in moved
                                               for row in plan.get("steam_selections") or []):
            continue
        remaining.append(blocker)
    for item in switches["shortcuts"]:
        if not item["to_tool"]:
            remaining.append(f"Steam shortcut {item['name']} uses this Runtime and no other Runtime registered "
                             "with Steam can take it. Install one into Steam, or remove the shortcut.")
    return remaining


def apply_switches(switches, settings_data, args):
    from leptron import steam_shortcuts as shortcuts
    groups = {}
    for item in switches["shortcuts"]:
        groups.setdefault(item["to_tool"], []).append(item["appid"])
    if groups:
        steam_closed(args)
        try:
            for tool_id, appids in sorted(groups.items()):
                shortcuts.write(shortcuts.plan_update(switches["steam"], appids, tool_id))
        except (shortcuts.SteamError, ValueError, UnicodeError) as exc:
            raise steam_refusal(exc) from None
    if switches["apps"]:
        chosen = transactions.selection()
        if [str(chosen[0]), chosen[1]] != switches["library"]:
            raise transactions.Refusal("library-changed", "The selected Library changed. Review removal again.")
        found = {entry["root"]: entry for entry in discovery.discover()["runtimes"]}
        for item in switches["apps"]:
            entry = found.get(item["to"]) if item["to"] else None
            assignment = {"path": entry["root"], "tool_id": entry["describe"]["tool_id"]} if entry else None
            with transactions.locked(chosen, item["package"], write=True) as root:
                directory, config, _ = fmt.load_app(root, item["package"], verify=True)
                transactions.ensure_selected(chosen)
                fmt.atomic_json(directory / "config.json",
                                dict(config, preferred_runtime=assignment, standalone_tool=assignment))
    if switches["new_apps"]:
        entry = next((e for e in discovery.discover()["runtimes"] if e["root"] == switches["new_apps"]["to"]), None)
        settings_data["new_apps_runtime"] = None if entry is None else {
            "tool_id": entry["describe"]["tool_id"], "version": entry["describe"].get("version"), "path": entry["root"]}
        # Committed now, like the apps and shortcuts, even if removal then fails.
        settings.save(settings_data)


def removal_summary(row, plan):
    switches = plan["switches"]
    lines = ["Remove Lepton Runtime {} ({}).".format(short_name(row.get("describe") or row),
                                                     ui.size(plan.get("allocated_bytes")))]
    moved = {}
    for item in switches["apps"]:
        moved.setdefault(item["to_version"], []).append(item["name"])
    for version, names in sorted(moved.items(), key=lambda pair: str(pair[0])):
        if version:
            lines.append("Apps that will use Runtime {} instead: {}.".format(version, ", ".join(names)))
        else:
            lines.append("Apps that will have no preferred Runtime (their data needs the other kind, with or "
                         "without Google apps; Leptron asks when they start): {}.".format(", ".join(names)))
    shortcuts = {}
    for item in switches["shortcuts"]:
        if item["to_tool"]:
            shortcuts.setdefault(item["to_version"], []).append(item["name"])
    for version, names in sorted(shortcuts.items()):
        lines.append("Steam shortcuts that will start with Runtime {}: {} (Steam must be closed).".format(
            version, ", ".join(names)))
    if switches["new_apps"]:
        version = switches["new_apps"]["to_version"]
        lines.append("New apps will use Runtime {}.".format(version) if version else
                     "Leptron will ask which Runtime each new app uses.")
    if plan.get("preserve_bases"):
        lines.append("First, the Android base these profiles need is copied into them: {}.".format(
            ", ".join(plan["preserve_bases"])))
    for warning in plan.get("warnings") or []:
        lines.append("Note: " + warning)
    lines.append("App data outside the Runtime's folder is kept.")
    for blocker in plan["blockers"]:
        lines.append("Cannot remove: " + blocker)
    return lines


# An older Runtime (Lepton v0.4.x, no management interface) is removed by
# its own removal tool, the one its installer and "Manage Installs" use.
# Leptron only previews, confirms and runs it; it never edits the Runtime.
OLDER_REMOVER = "compat_tool/tools/lepton-manage-installs"
OLDER_TIMEOUT = 900


def older_remover(root):
    """The Runtime's own removal tool, if it and every folder down to it
    (no links) are the person's alone; Leptron runs nothing else."""
    tool = Path(root) / OLDER_REMOVER
    paths = [Path(root), tool.parent.parent, tool.parent, tool]
    try:
        infos = [path.lstat() for path in paths]
    except OSError:
        infos = None
    if (not infos or not all(stat.S_ISDIR(info.st_mode) for info in infos[:-1])
            or not stat.S_ISREG(infos[-1].st_mode)
            or any(info.st_uid != os.getuid() or info.st_mode & 0o022 for info in infos)):
        raise transactions.Refusal("older-remover", "This older Lepton Runtime has no removal tool Leptron can "
                                   "use. Remove its folder yourself: {}".format(root))
    return tool


def run_older_remover(tool, root, execute):
    """(exit code, stdout lines, stderr lines) of the Runtime's own
    'lepton-manage-installs --remove ROOT [--execute]'. -E -s keep the
    person's Python settings out; the tool imports its own folder's modules."""
    command = [sys.executable, "-E", "-s", str(tool), "--remove", root] + (["--execute"] if execute else [])
    try:
        done = subprocess.run(command, cwd="/", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True, timeout=OLDER_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise RuntimeFailure(runtime.outcome(root, "error", "outcome-unknown", "The older Runtime's removal tool "
                             "did not finish in time. Check the installation before retrying.")) from None
    except OSError as exc:
        raise transactions.Refusal("older-remover", "The older Runtime's removal tool could not be started: "
                                   "{}".format(exc)) from None
    lines = lambda text: [line.strip() for line in (text or "").splitlines() if line.strip()]
    return done.returncode, lines(done.stdout), lines(done.stderr)


def older_plan(row):
    root = row["root"]
    tool = older_remover(root)
    code, out, err = run_older_remover(tool, root, False)
    # "Would remove: NAME - DIR" (+ " (note)"): exactly this Runtime's folder.
    planned = [line for line in out if line.startswith("Would remove: ")
               and (line.endswith(" - " + root) or (" - " + root + " (") in line)]
    blockers = []
    if code or len(planned) != 1:
        blockers.append((err or out or ["It did not say what it would remove."])[-1].replace("ERROR: ", ""))
    notes = [line.replace("WARNING: ", "") for line in out if not line.startswith(("Would remove: ", "Nothing was"))]
    plan = {"runtime": root, "tool_id": row["tool_id"], "version": row["version"],
            "registration": row.get("registration"), "blockers": blockers, "warnings": notes,
            "older": True, "remover": str(tool), "removes": planned}
    summary = ["Remove older Lepton Runtime {}.".format(str(row.get("version") or row["tool_id"]).lstrip("v")),
               "Its own removal tool removes it, as its Manage Installs does: " +
               (planned[0][len("Would remove: "):] if planned else root)]
    summary += ["Note: " + note for note in notes]
    return plan, summary


def leptron_command_state():
    from leptron import installer
    return installer.command_state(installer.Layout())[0]


def put_back_command():
    """Link ~/.local/bin/leptron to the installed CLI again if its place is empty.

    Returns (state, path): restored, present (something is there; it is left as
    it is) or not-installed (no managed CLI to link). Raises OSError or
    installer.Refused if the link cannot be made."""
    from leptron import installer
    layout = installer.Layout()
    if installer.command_state(layout)[0] != "absent":
        return "present", layout.command
    if not os.path.isfile(os.path.join(layout.current, "bin", "leptron")):
        return "not-installed", layout.command
    installer.link_command(layout, "absent", None)
    return "restored", layout.command


def restore_leptron_command(before):
    """Put ~/.local/bin/leptron back if an older Runtime's removal tool took it.

    Lepton v0.4.3 and earlier remove every command they think follows their
    default install when the last one goes, Leptron's own link included. If the
    command was there before and its place is now empty, link Leptron's installed
    CLI again. Anything else now at that path is left as it is."""
    from leptron import installer
    if before == "absent":
        return []
    try:
        state, path = put_back_command()
    except (OSError, installer.Refused) as error:
        return ["The older Runtime's removal tool removed the leptron command, and it could not be put back "
                "({}). Run 'leptron self restore-command', or start Leptron from the Launcher.".format(error)]
    if state != "restored":
        return []
    return ["The older Runtime's removal tool removed the leptron command; Leptron put it back: {}".format(path)]


def remove_older_runtime(args, row):
    plan, summary = older_plan(row)
    digest = transactions.plan_digest(plan)
    apply = args.yes and not args.dry_run
    if not apply:
        return dict(status="ok", state="planned", plan=plan, digest=digest, summary=summary)
    if args.expect != digest:
        raise transactions.Refusal("changed", "The removal plan changed. Review it again.")
    if plan["blockers"]:
        raise transactions.Refusal("runtime-dependencies", "Cannot remove this Runtime. " + plan["blockers"][0])
    command_before = leptron_command_state()
    code, out, err = run_older_remover(Path(plan["remover"]), plan["runtime"], True)
    restored = restore_leptron_command(command_before)
    if code or os.path.lexists(plan["runtime"]):
        raise RuntimeFailure(runtime.outcome(plan["runtime"], "error", "outcome-unknown",
                             ((err or out or [""])[-1].replace("ERROR: ", "") + " Check the installation before "
                              "retrying.").strip()))
    return dict(status="ok", state="removed", path=plan["runtime"], digest=digest, command=restored,
                summary=["Removed older Lepton Runtime {}.".format(
                    str(row.get("version") or row["tool_id"]).lstrip("v"))] + [line for line in out + err
                                                                               if not line.startswith("Removed: ")]
                + restored)


def remove_runtime(args):
    # Removing several at once needs a joint dependency calculation. A
    # per-installation preview can safely authorise one removal at a time.
    if len(args.runtimes) != 1:
        raise transactions.Refusal("remove-individually", "Preview and remove each Runtime individually.")
    wanted = args.runtimes[0]
    found = discovery.discover()
    if discovery.looks_like_path(wanted):
        row = next((item for item in found["runtimes"] if item["root"] == wanted), None)
    else:
        row, problem = discovery.choose(wanted, found)
        if problem:
            raise transactions.Refusal(problem["reason"], problem["message"])
    if (row and row["state"] == "older" and not row["duplicate"] and row["root"]
            and row["place"] in ("standalone", "steam", "external")):
        return remove_older_runtime(args, row)
    if (not row or row["state"] != "ready" or row["duplicate"]
            or row["place"] not in ("standalone", "steam") or row["root"] != row["path"]):
        raise transactions.Refusal("runtime-removal-scope",
                                   "Choose a unique, trusted standalone or Steam installation with a current interface.")
    tool = row["root"]
    apply = args.yes and not args.dry_run
    with settings.edit() if apply else contextlib.nullcontext() as settings_data:
        if discovery.trust_problem(Path(tool)):
            raise transactions.Refusal("untrusted", "The Runtime folder is no longer trusted.")
        desc = require_ok(runtime.describe(tool))
        # A Runtime from before checked removal (interface 1.8) is removed by
        # a newer installed Runtime, with the same checks (decision 228).
        helper, helper_desc, target = tool, desc, []
        if not {"runtime-dependencies", "runtime-remove-registered"} <= set(desc["capabilities"]):
            helper, helper_desc = remover_for(tool, found)
            target = ["--target", tool]
        # A newer installed Runtime has the current removal rules (1.10:
        # reports what uses it; 1.11: leaves apps and shortcuts to the person).
        better = remover_for(tool, found, required=False)
        if better and removal_rank(better[1])[:4] > removal_rank(helper_desc)[:4]:
            (helper, helper_desc), target = better, ["--target", tool]
        if any(not desc.get(k) or desc[k] != row["describe"].get(k)
               for k in ("root", "tool_id", "version", "image_id", "base_id")) or desc["root"] != tool:
            raise transactions.Refusal("changed", "The selected Runtime changed. Refresh the list.")

        def preview():
            result = dependencies(helper, helper_desc, ["--remove"] + target)
            if (result.get("state") != "planned" or not isinstance(result.get("plan"), dict)
                    or result["plan"].get("runtime") != tool or not isinstance(result["plan"].get("blockers"), list)
                    or result["plan"].get("tool_id") != desc["tool_id"]
                    or result["plan"].get("version") != desc["version"]
                    or result["plan"].get("registration") != row["registration"]
                    or not isinstance(result.get("digest"), str) or not fmt.DIGEST.fullmatch(result["digest"])):
                raise transactions.Refusal("invalid-plan", "The Runtime did not return a checked removal plan.")
            return result

        result = preview()
        switch_to = getattr(args, "switch_to", None)
        switches = removal_switches(tool, desc, found, switch_to)
        if not switch_to and "runtime-remove-leaves-references" in helper_desc["capabilities"]:
            # The person may remove a Runtime and choose another for its apps
            # and shortcuts later: only --switch-to moves them now.
            switches = dict(switches, apps=[], shortcuts=[])
        plan = dict(result["plan"], blockers=covered(result["plan"], switches), switches=switches)
        digest = transactions.plan_digest([result["digest"], switches])
        if not apply:
            return dict(result, plan=plan, digest=digest, runtime_digest=result["digest"],
                        summary=removal_summary(row, plan))
        if not args.expect:
            raise transactions.Refusal("confirmation-required", "Confirm the reviewed Runtime removal plan.")
        if args.expect != digest:
            raise transactions.Refusal("changed", "The removal plan changed. Review it again.")
        if plan["blockers"]:
            raise transactions.Refusal("runtime-dependencies", "Cannot remove this Runtime. " + plan["blockers"][0])
        if NEVER_BLOCKED not in helper_desc["capabilities"]:
            require_ok(runtime.verify(tool))
        # 1.12: a changed or damaged Runtime can be removed; the plan warns.
        apply_switches(switches, settings_data, args)
        # The Runtime checks everything again, now with nothing pointing at it.
        fresh = preview()
        if fresh["plan"]["blockers"]:
            raise transactions.Refusal("runtime-dependencies", "The apps and shortcuts were switched, but the Runtime "
                                       "still cannot be removed: " + fresh["plan"]["blockers"][0])
        try:
            done = dependencies(helper, helper_desc, ["--remove", "--yes", "--expect", fresh["digest"]] + target)
        except RuntimeFailure as exc:
            if exc.outcome["status"] != "error":
                raise
            done = {}
        if (done.get("state") != "removed" or done.get("path") != tool
                or done.get("digest") != fresh["digest"] or os.path.lexists(tool)
                or row["registration"] and os.path.lexists(row["registration"])):
            raise RuntimeFailure(runtime.outcome(tool, "error", "outcome-unknown",
                                 "Removal could not be confirmed. Check the installation and registration before retrying."))
        return dict(done, digest=args.expect, switches=switches)


def free_previous(args):
    requested = Path(args.previous).expanduser().absolute()
    found = discovery.discover()
    if not any(row["root"] == str(requested) and row["reason"] == "previous-copy" and row["place"] == "standalone"
               for row in found["runtimes"]):
        raise transactions.Refusal("unknown-runtime", "Name one standalone previous copy from the storage report.")
    tool, desc = session_runtime("runtime-previous-removal", args.runtime)
    command = ["--remove", "--previous", str(requested)]
    if args.yes and not args.dry_run:
        command.append("--yes")
    if args.expect and not args.dry_run:
        command.extend(["--expect", args.expect])
    with settings.edit():
        return dependencies(tool, desc, command)


def free_base(args):
    if not fmt.DIGEST.fullmatch(args.base):
        raise transactions.Refusal("invalid-base", "Use the full Android Base ID.")
    chosen = transactions.selection()
    tool, _ = session_runtime("base-remove-checked", args.runtime)
    command = ["base", "remove", chosen[0] / ".lepton/bases", args.base, "--checked", "--library-id", chosen[1]]
    if args.yes and not args.dry_run:
        command.append("--yes")
    if args.expect and not args.dry_run:
        command.extend(["--expect", args.expect])
    transactions.ensure_selected(chosen)
    return require_ok(runtime.call(tool, command, 1800))


def retention(args):
    chosen = transactions.selection()
    if args.command == "uninstall":
        _, package, config, _ = app_config(args.app)
        action = "uninstall-delete" if args.delete_data else "uninstall"
    else:
        raw = args.backup if args.profile_command == "restore" else args.app
        package = Path(raw).name
        if raw not in (package, str(chosen[0] / fmt.PROFILES / package)) or not fmt.PACKAGE.fullmatch(package):
            raise transactions.Refusal("invalid-profile", "Use the package ID or exact canonical App Profile path.")
        action = args.profile_command
        config = {}
        if action == "restore":
            _, resolved, config, _ = app_config(args.target_app)
            if resolved != package:
                raise transactions.Refusal("profile-ownership-unknown", "Choose the app this retained profile belongs to.")
    wanted = args.runtime
    try:
        tool, _ = (app_runtime(config, wanted, "profile-retention") if preference(config) or wanted
                   else session_runtime("profile-retention"))
    except (transactions.Refusal, RuntimeFailure):
        # A saved preference may name a Runtime that is gone or too old. Any
        # Runtime with retention support checks the same Library data.
        if wanted or not preference(config):
            raise
        tool, _ = session_runtime("profile-retention")
    transactions.ensure_selected(chosen)
    command = ["profile-retention", action, "--library", chosen[0], "--library-id", chosen[1], "--package", package]
    if args.yes and not getattr(args, "dry_run", False):
        command.append("--yes")
    if args.expect and not getattr(args, "dry_run", False):
        command.extend(["--expect", args.expect])
    return require_ok(runtime.call(tool, command, 1800))


def batch_cleanup(args, action):
    from argparse import Namespace
    chosen = transactions.selection()
    with transactions.locked(chosen, None) as root:
        if action == "uninstall":
            packages = [item.name for item in fmt.app_entries(root)]
        else:
            base = root / fmt.PROFILES
            if fmt.exists(base):
                fmt.real_dir(base)
            packages = sorted(item.name for item in base.iterdir()
                              if fmt.PACKAGE.fullmatch(item.name) and fmt.exists(item / ".lepton-retained.json")
                              and not fmt.exists(root / item.name)) if fmt.exists(base) else []
    planned = []
    for package in packages:
        options = Namespace(command="uninstall" if action == "uninstall" else "profile", profile_command=action,
                            app=package, delete_data=False, runtime=args.runtime, yes=False, expect=None)
        planned.append((options, retention(options)))
    plan = {"library": str(root), "action": action, "entries": [item for _, item in planned]}
    result = {**plan, "plan": transactions.plan_digest([chosen, plan])}
    if not planned or not args.yes or args.dry_run:
        return result
    if args.expect != result["plan"]:
        raise transactions.Refusal("plan-changed", "Review the current cleanup preview before confirming.", **result)
    applied = []
    for options, preview in planned:
        options.yes, options.expect = True, preview["digest"]
        try:
            transactions.ensure_selected(chosen)
            applied.append(retention(options))
        except (RuntimeFailure, ValueError, OSError) as exc:
            raise transactions.Refusal("cleanup-incomplete", f"Cleanup stopped at {options.app}: {exc}",
                                       completed=applied, **result) from exc
    return dict(result, completed=applied)


def remove_library(args):
    from leptron import library
    chosen = transactions.selection()
    with transactions.locked(chosen, None, write=True, allow_missing=True) as root:
        only = root / fmt.MARKER
        remaining = sorted(item.name for item in root.iterdir() if item != only)
        result = {"library": str(root), "remaining": remaining,
                  "plan": transactions.plan_digest([chosen, remaining, fmt.sha256(only)])}
        if args.dry_run or not args.yes:
            return result
        if args.expect != result["plan"]:
            raise transactions.Refusal("plan-changed", "Review the Library removal preview again.", **result)
        if remaining:
            raise transactions.Refusal("library-not-empty", "Preserve or remove the listed contents explicitly first.", **result)
        with settings.edit() as state:
            if library.selected(state) != {"path": str(root), "id": chosen[1]}:
                transactions.ensure_selected(chosen)
            history = library.known(state)
            history.pop(chosen[1], None)
            only.unlink()
            fmt.sync_dir(root)
            state.pop("library_selection", None)
            state["known_libraries"] = history
    return dict(result, state="removed")


# ---------------------------------------------------------------- other data (interface 1.4)

def other_data(chosen, package, wanted=None, required=False):
    """The app's data outside its App Profile, as the Runtime finds it, or
    None when no Runtime offers profile-other (and REQUIRED is false)."""
    try:
        tool, _ = session_runtime("profile-other", wanted)
    except (transactions.Refusal, RuntimeFailure):
        if required:
            raise transactions.Refusal("runtime-capability", "Install a newer Lepton Runtime (interface 1.4) to "
                                       "list and delete this app's other data.")
        return None
    rows = require_ok(runtime.call(tool, ["profile-other", "list", "--library", chosen[0], "--library-id", chosen[1],
                                          "--package", package], 300))["profiles"]
    return tool, rows


def other_text(row):
    where = {"steam": "Steam shortcut data" + (", AppID {}".format(row["appid"]) if row.get("appid") else ""),
             "standalone": "old 'leptron run' data", "recorded": "other App Profile"}.get(row.get("origin"), "data")
    if not row.get("exists"):
        return "{}, already gone (only its record is removed): {}".format(where, row["path"])
    details = []
    if row.get("made_by"):
        details.append("made by Lepton " + str(row["made_by"]).lstrip("v"))
    if row.get("supported") is False:
        details.append("from before v0.5.0")
    details.append(ui.size(row.get("size")))
    return "{} ({}): {}".format(where, ", ".join(details), row["path"])


def remove_other(tool, chosen, package, path, yes, expect):
    command = ["profile-other", "remove", "--library", chosen[0], "--library-id", chosen[1], "--package", package,
               "--profile", path]
    if yes:
        command += ["--yes", "--expect", expect]
    return require_ok(runtime.call(tool, command, 1800))


def combined(parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def remove_unverified(args):
    """Delete a canonical App Profile no Runtime can confirm, such as one made
    before v0.5.0. The Runtime still checks the path, owner and idle state."""
    chosen = transactions.selection()
    package = args.app
    if package != Path(package).name or not fmt.PACKAGE.fullmatch(package):
        raise transactions.Refusal("invalid-profile", "Use the exact package ID.")
    tool, _ = session_runtime("profile-remove-unverified", args.runtime)
    transactions.ensure_selected(chosen)
    command = ["profile-retention", "remove-unverified", "--library", chosen[0], "--library-id", chosen[1],
               "--package", package]
    if args.yes and not getattr(args, "dry_run", False):
        command += ["--yes", "--expect", args.expect]
    result = require_ok(runtime.call(tool, command, 1800))
    return dict(result, package=package, summary=[
        f"Permanently delete the App Profile for {package}? No Runtime can confirm who made it, so it cannot "
        "be checked, converted or kept.", str(chosen[0] / fmt.PROFILES / package),
        "This includes all saves and shared files. The app and other profiles will be kept."])


def remove_google_play(args):
    """Delete the old Google Play (Lepton) shortcut's shared Android data
    through a Runtime that can find and check it (interface 1.9,
    decision 230). It has no Library receipt, so no other removal sees it."""
    tool, _ = session_runtime("google-play-data-remove", args.runtime)
    command = ["google-play-data", "remove"]
    if args.yes and not getattr(args, "dry_run", False):
        command += ["--yes", "--expect", args.expect]
    result = require_ok(runtime.call(tool, command, 1800))
    if result.get("state") == "removed":
        return dict(result, summary=["Deleted the old Google Play data:"] + list(result.get("removed") or []))
    if result.get("state") != "planned":
        return dict(result, summary=[result.get("message") or "Nothing was changed."])
    lines = ["Permanently delete the old Google Play (Lepton) shortcut's Android data?"]
    lines += ["  {} ({})".format(row["path"], ui.size(row.get("size"))) for row in result.get("profiles") or []]
    lines.append("This deletes every game installed through it, their saves and the Google sign-in. The Play "
                 "Store app in your Library, its own App Profile and the Steam shortcut are kept.")
    blockers = (result.get("plan") or {}).get("blockers") or []
    if blockers:
        lines += ["It cannot be deleted now:"] + ["  " + item for item in blockers]
    return dict(result, summary=lines)


def remove_profile(args):
    """Remove by app and kind, retained package, or exact profile path."""
    if getattr(args, "unverified", False):
        if args.kind != "canonical":
            raise transactions.Refusal("usage", "--unverified only applies to 'canonical'.")
        return remove_unverified(args)
    if args.kind == "other":
        return reset_all(args, other_only=True)
    if args.kind == "canonical":
        chosen, package, _, _ = app_config(args.app)
        tool, _ = session_runtime("profile-remove-canonical", args.runtime)
        transactions.ensure_selected(chosen)
        command = ["profile-retention", "remove-canonical", "--library", chosen[0], "--library-id", chosen[1],
                   "--package", package]
        if args.yes and not getattr(args, "dry_run", False):
            command += ["--yes", "--expect", args.expect]
        try:
            result = require_ok(runtime.call(tool, command, 1800))
        except RuntimeFailure as exc:
            if exc.outcome.get("reason") == "profile-ownership-unknown":
                exc.outcome["message"] = (str(exc.outcome.get("message") or "") + " If no Runtime can confirm it, "
                                          f"preview 'leptron profile remove {package} canonical --unverified'.")
            raise
        return dict(result, package=package, summary=[
            f"Permanently delete the entire App Profile for {package}, including saves and shared files?",
            str(chosen[0] / fmt.PROFILES / package), "The app and other profiles will be kept."])
    chosen = transactions.selection()
    raw = args.app
    package = Path(raw).name
    if raw == package or raw == str(chosen[0] / fmt.PROFILES / package):
        try:
            return retention(args)
        except RuntimeFailure as exc:
            if exc.outcome.get("reason") in ("retained-identity", "retained-unknown"):
                exc.outcome["message"] = (str(exc.outcome.get("message") or "") + " Preview "
                                          f"'leptron profile remove {package} canonical --unverified' to delete it anyway.")
            raise
    wanted = str(Path(raw).expanduser().absolute())
    with transactions.locked(chosen, None) as root:
        packages = [item.name for item in fmt.app_entries(root)]
    for package in packages:
        found = other_data(chosen, package, args.runtime, required=True)
        tool, rows = found
        row = next((row for row in rows if row["path"] == wanted or row["path"] == str(Path(wanted).resolve())), None)
        if row is None:
            continue
        transactions.ensure_selected(chosen)
        result = remove_other(tool, chosen, package, row["path"], args.yes and not getattr(args, "dry_run", False),
                              args.expect)
        return dict(result, package=package, profile=row, summary=["Delete " + other_text(row)])
    raise transactions.Refusal("profile-unknown", "{} is not an App Profile or other data of a Library app. See "
                               "'leptron profile list'.".format(raw))


def uninstall(args):
    """Uninstall; with --delete-data the app's other data goes too, under one
    confirmation (decision 2e.7 §3.7)."""
    chosen = transactions.selection()
    _, package, config, _ = app_config(args.app)
    others = other_data(chosen, package, args.runtime) if args.delete_data else None
    rows = [row for row in (others[1] if others else [])]
    yes, expect = args.yes and not getattr(args, "dry_run", False), args.expect
    args.yes, args.expect = False, None
    previews = [remove_other(others[0], chosen, package, row["path"], False, None) for row in rows]
    main = retention(args)
    entries = menu.records(chosen[1], package)
    digest = combined([main.get("digest"), entries] + [item.get("digest") for item in previews])
    name = config.get("name") or package
    summary = ["Uninstall {} ({}) {}".format(name, package, config.get("version_name") or "")]
    if args.delete_data:
        summary.append("  Its App Profile data is deleted permanently.")
        summary += ["  Also deleted: " + other_text(row) for row in rows]
    else:
        summary.append("  Its data is kept and comes back if you install it again ('leptron profile list --kept').")
        left = (main.get("plan") or {}).get("other_profiles") or []
        if left:
            summary.append("  Other data is left as it is: " + ", ".join(left) + " ('leptron profile remove PATH').")
    for legacy, record in entries:
        summary.append("  Remove desktop menu entry: " + menu.describe(legacy, record)["path"])
    found = shortcuts_of_app(chosen, package)
    if found:
        summary.append("  Its {} Steam shortcut{} stay{} in Steam and will not start. Leptron does not change Steam "
                       "here: remove {} with 'leptron steam remove {}' while Steam is closed.".format(
                           len(found), "" if len(found) == 1 else "s", "s" if len(found) == 1 else "",
                           "it" if len(found) == 1 else "them", package))
    elif found is None:
        summary.append("  If it has Steam shortcuts, remove them with 'leptron steam remove {}' while Steam is "
                       "closed.".format(package))
    preview = dict(main, state="planned", digest=digest, package=package, summary=summary, other_data=rows,
                   steam_shortcuts=len(found or []))
    if not yes:
        return preview
    if expect != digest:
        raise transactions.Refusal("plan-changed", "The uninstall plan changed. Review it again.", **preview)
    for row, item in zip(rows, previews):
        transactions.ensure_selected(chosen)
        remove_other(others[0], chosen, package, row["path"], True, item["digest"])
    args.yes, args.expect = True, main["digest"]
    transactions.ensure_selected(chosen)
    result = retention(args)
    try:
        menu.remove(entries)
    except (OSError, ValueError) as exc:
        raise transactions.Refusal("menu-cleanup-incomplete", "{} was uninstalled, but desktop menu cleanup "
                                   "failed: {}".format(package, exc)) from exc
    return dict(result, menu_entries=len(entries), package=package, summary=summary, other_data=rows, state="applied",
                steam_shortcuts=len(found or []))


def reset_all(args, other_only=False):
    """Delete all other data, optionally resetting canonical User Data too."""
    chosen, package, config, _ = app_config(args.app)
    tool, rows = other_data(chosen, package, args.runtime, required=True)
    yes, expect = args.yes, args.expect
    previews = [remove_other(tool, chosen, package, row["path"], False, None) for row in rows]
    profile = chosen[0] / fmt.PROFILES / package
    reset = None
    if not other_only and fmt.exists(profile / "baked"):
        args.yes, args.expect = False, None
        reset = reset_preview(args)
    digest = combined([reset and reset.get("digest")] + [item.get("digest") for item in previews])
    name = config.get("name") or package
    summary = ["Start {} afresh: delete all of its data permanently".format(name)]
    if other_only:
        summary = [f"Permanently delete all other profiles for {name}? The canonical App Profile will be kept."]
    if reset is not None:
        summary.append("  App Profile User Data: " + str(profile))
    summary += ["  " + other_text(row) for row in rows]
    if reset is None and not rows:
        message = f"{name} has no other data to delete." if other_only else f"{name} has no data to delete."
        return {"package": package, "state": "unchanged", "summary": [message]}
    preview = {"package": package, "state": "planned", "digest": digest, "summary": summary, "other_data": rows}
    if not yes:
        return preview
    if expect != digest:
        raise transactions.Refusal("plan-changed", "The reset plan changed. Review it again.", **preview)
    for row, item in zip(rows, previews):
        transactions.ensure_selected(chosen)
        remove_other(tool, chosen, package, row["path"], True, item["digest"])
    if reset is not None:
        args.yes, args.expect = True, reset["digest"]
        profiles(args)
    return dict(preview, state="applied")


def reset_preview(args):
    """The Runtime's reset plan, which reports itself as confirmation-required."""
    try:
        return profiles(args)
    except RuntimeFailure as exc:
        outcome = exc.outcome.get("result") or {}
        if exc.outcome.get("status") == "confirmation-required" or outcome.get("status") == "confirmation-required":
            plan = outcome.get("plan") if isinstance(outcome, dict) else None
            return {"digest": (plan or {}).get("digest") or outcome.get("digest"), "plan": plan}
        raise


def with_other_data(args, result):
    """profile list: add each app's other data when a Runtime can list it."""
    try:
        chosen = transactions.selection()
        with transactions.locked(chosen, None) as root:
            packages = [item.name for item in fmt.app_entries(root)]
    except (transactions.Refusal, ValueError, OSError):
        return result
    rows = [row for row in result["profiles"] if row.get("kind") != "recorded"]
    for package in packages:
        try:
            found = other_data(chosen, package, getattr(args, "runtime", None))
        except (transactions.Refusal, RuntimeFailure):
            found = None
        if found is None:
            return result
        rows += [dict(row, package=package, kind="other", profile=row["path"],
                      state="present" if row.get("exists") else "gone") for row in found[1]]
    return dict(result, profiles=rows, other_searched=True)


# ---------------------------------------------------------------- Desktop menu (2g.3)

def desktop_menu(args):
    """Preview adoption before modifying either generation of menu entries."""
    action = args.menu_command
    package = None
    chosen = transactions.selection()
    if getattr(args, "app", None):
        if action != "add" and fmt.PACKAGE.fullmatch(args.app):
            package = args.app
        else:
            chosen, package, _, _ = app_config(args.app)
    legacy = True if action == "adopt" else None
    rows = menu.records(chosen[1], package, legacy)
    if action == "list":
        entries = [menu.describe(*row) for row in rows]
        lines = ["{} ({}){}{}".format(item["name"], item["package"], " [legacy]" if item["legacy"] else "",
                                     "" if item["present"] else " [missing]") for item in entries]
        return dict(entries=entries, summary=lines or ["No desktop menu entries in this Library."])

    old = {record["package"]: record for original, record in rows if original}
    packages = sorted(old) if action == "adopt" else [package]
    # Check every destination before converting the first old launcher.
    # Include the existing replacements in a bulk adoption's confirmation.
    def destinations():
        if action == "remove":
            return []
        return [menu.destination(menu.identity(chosen[1], app)) for app in packages]

    targets = destinations()
    digest = combined([action, chosen[1], packages, rows, targets])
    if args.expect is not None and args.expect != digest:
        raise transactions.Refusal("plan-changed", "The desktop menu plan changed. Review it again.")
    if not packages or (action == "remove" and not rows):
        return dict(state="unchanged", summary=["No matching desktop menu entries."])
    if args.dry_run or (old and action != "remove" and not args.yes):
        summary = []
        for app in packages:
            verb = "Remove" if action == "remove" else "Adopt" if app in old else "Add or refresh"
            summary.append("{} desktop menu entry for {}.".format(verb, app))
        return dict(state="planned", summary=summary, digest=digest, packages=packages, existing=bool(rows),
                    library={"path": str(chosen[0]), "id": chosen[1]})

    summary = []
    with transactions.locked(chosen, None, write=True, allow_missing=True) as root:
        transactions.ensure_selected(chosen)
        if menu.records(chosen[1], package, legacy) != rows or destinations() != targets:
            raise transactions.Refusal("plan-changed", "The desktop menu changed. Try again.")
        if action == "remove":
            menu.remove(rows)
            summary.append("Removed {} from the desktop menu.".format(package))
        else:
            apps = {app: fmt.load_app(root, app) for app in packages}
            for app, (_, config, apk) in apps.items():
                folder = warning = None
                if app not in old:
                    folder, _, warning = rendered_artwork(apk)
                menu.install(chosen, app, config.get("name") or app, folder, old.get(app))
                verb = "Adopted" if app in old else "Updated" if rows else "Added"
                summary.append("{} desktop menu entry for {}.".format(verb, app))
                if warning:
                    summary.append("Could not refresh the icon for {}. {}".format(app, warning))
    return dict(state="applied", summary=summary, packages=packages)


# ---------------------------------------------------------------- Steam shortcuts (2e.7 §3.9)

def steam_folder():
    from leptron import steam
    found = steam.resolve()
    if found.state != "found":
        raise transactions.Refusal("steam-unavailable", found.problem or "Steam was not found.")
    return found.root


def steam_refusal(exc):
    return transactions.Refusal(getattr(exc, "reason", "steam-files"), str(exc), **getattr(exc, "details", {}))


def steam_closed(args):
    """Steam must be closed to change its files; in a terminal the person can
    exit it and press Enter (decision G1). Leptron never closes Steam."""
    from leptron import steam_shortcuts as shortcuts
    shortcuts.require_closed(ui.wait if ui.interactive(args) else None)


def in_steam(desc):
    if not desc.get("steam_registered"):
        version = short_name(desc)
        raise transactions.Refusal("runtime-not-in-steam", "Lepton Runtime {0} is not registered with Steam. "
                                   "Install it into Steam with 'leptron runtime install {0} --steam', or choose "
                                   "another with --runtime.".format(version))


def pick_runtime(args, capability, label, suitable=lambda describe: True):
    """A Runtime for a shortcut that is not a Library app: --runtime, the
    Runtime for new apps, the only suitable one, or the person's choice.
    Nothing is saved."""
    wanted = args.runtime
    if not wanted:
        default = settings.new_apps_runtime()
        if isinstance(default, dict) and suitable_entry(default, capability, suitable):
            wanted = default.get("tool_id") or default.get("path")
    if not wanted:
        entries = [entry for entry in usable(capability) if suitable(entry.get("describe") or {})]
        chosen = None
        if len(entries) == 1:
            chosen = entries[0]
        elif len(entries) > 1 and ui.interactive(args):
            index = ui.choose("Which Lepton Runtime should {} use?".format(label),
                              ["{} ({})".format(short_name(e), discovery.PLACE_TEXT[e["place"]]) for e in entries])
            chosen = entries[index] if index is not None else None
        elif len(entries) > 1:
            raise transactions.Refusal("runtime-choice-required", "Choose a Lepton Runtime with --runtime: {}.".format(
                ", ".join(short_name(e) for e in entries)), candidates=[short_name(e) for e in entries])
        if chosen is None:
            raise transactions.Refusal("runtime-choice-required", "No suitable Lepton Runtime is installed in Steam. "
                                       "See 'leptron runtime list'.")
        wanted = chosen["root"]
    return session_runtime(capability, wanted)


def suitable_entry(default, capability, suitable):
    for entry in usable(capability):
        names = {entry.get("root"), entry.get("tool_id"), (entry.get("describe") or {}).get("tool_id")}
        if names & {default.get("path"), default.get("tool_id")}:
            return suitable(entry.get("describe") or {})
    return False


def external_file(text):
    """The absolute path of an APK outside the Library, or None when TEXT is
    not such a file."""
    path = Path(os.path.expanduser(text))
    if not path.is_file() or path.suffix.lower() not in (".apk", ".apkm", ".xapk"):
        return None
    return Path(os.path.abspath(str(path)))


def artwork_choices(args):
    from leptron import artwork
    try:
        return artwork.choices(getattr(args, "artwork", None))
    except artwork.ArtworkError as exc:
        raise transactions.Refusal("invalid-artwork", str(exc)) from None


def artwork_source(kind, target):
    """The APK file generated artwork is rendered from, if any."""
    if kind in ("library", "external") and str(target).lower().endswith((".apk", ".apkm")):
        return Path(target)
    return None


def rendered_artwork(source, refresh=False, title=None):
    """(folder, report, error) of the generated artwork for SOURCE."""
    from leptron import artwork
    if source is None:
        return None, {}, None
    try:
        folder, report = artwork.render(source, refresh=refresh, title=title)
        return folder, report, None
    except (artwork.ArtworkError, OSError, ValueError) as exc:
        return None, {}, str(exc)


def artwork_summary(planned, written, report, error):
    return {"written": written, "kept": [str(path) for _, path in planned["kept"]] if planned else [],
            "unchanged": planned["unchanged"] if planned else [], "icon_type": report.get("icon_type"),
            "icon_source": report.get("icon"), "error": error}


def shortcut_review(args, chosen, changes, result):
    """Bind a Library shortcut confirmation to the affected Steam files."""
    expected = getattr(args, "expect", None)
    if chosen is None:
        if expected is not None:
            raise transactions.Refusal("not-library", "Choose a Library application.")
        return
    before = [(str(path), hashlib.sha256(original).hexdigest()) for path, original, _ in changes]
    digest = transactions.plan_digest([args.steam_command, chosen, before, result])
    if expected is not None and expected != digest:
        raise transactions.Refusal("plan-changed", "Steam or the selected Library changed. Review again.")
    result.update(digest=digest, library={"path": str(chosen[0]), "id": chosen[1]})


def steam_add(args):
    from leptron import artwork
    from leptron import steam_shortcuts as shortcuts
    root = steam_folder()
    chosen = package = None
    images = artwork_choices(args)
    if getattr(args, "expect", None) is not None and not args.runtime:
        raise transactions.Refusal("runtime-choice-required", "Choose a Runtime for this shortcut.")
    if not args.app:
        raise transactions.Refusal("invalid-options", "Name the app to add.")
    else:
        external = external_file(args.app)
        library_root = None
        try:
            library_root = transactions.selection()[0]
        except transactions.Refusal:
            pass
        if external is not None and not (library_root and str(external).startswith(str(library_root) + os.sep)):
            from leptron import apk as apk_module
            try:
                label = apk_module.inspect(str(external), None).get("name")
            except Exception:  # noqa: BLE001 - the name is only a default
                label = None
            name = args.name or label or external.stem
            tool, desc = pick_runtime(args, "launch", name, lambda d: bool(d.get("steam_registered")))
            kind, target = "external", external
        else:
            chosen, package, config, apk = app_config(args.app)
            tool, desc = app_runtime(config, args.runtime, "launch-checked-revision", args, package)
            kind, target, name = "library", apk, args.name or config.get("name") or package
    in_steam(desc)
    try:
        if not args.dry_run:
            steam_closed(args)
        user, account = shortcuts.select_user(root, args.steam_account, ui.choose if ui.interactive(args) else None)
        source = None if args.no_artwork else artwork_source(kind, target)
        folder, report, error = (None, {}, None) if args.dry_run else rendered_artwork(source, title=name)
        planned = None
        if folder is not None or images:
            planned = artwork.plan(user, shortcuts.appid(target, name), folder, images)
        changes, details = shortcuts.plan_add(root, user, target, name, desc["tool_id"],
                                              icon=planned["icon"] if planned else "")
        result = {"kind": kind, "package": package, "name": name, "account": shortcuts.account_text(user, account),
                  "appid": details["appid"], "runtime": desc["tool_id"],
                  "runtime_version": str(desc.get("version") or "").lstrip("v"),
                  "reused_compatdata": details["reused_compatdata"], "target": str(target)}
        if chosen and args.runtime:
            if args.dry_run or getattr(args, "expect", None) is not None:
                if not shortcuts.reusable_assignment(root, details["appid"]):
                    raise transactions.Refusal("appid-collision",
                        "Steam already has a compatibility setting for this AppID. Nothing was changed.")
            result.update(revision=config["revision"])
        shortcut_review(args, chosen if args.runtime else None, changes, result)
        if args.dry_run:
            return dict(result, state="planned", artwork={"planned": bool(source or images),
                                                          "chosen": sorted(images)})
        if chosen is not None:
            transactions.ensure_selected(chosen)
        shortcuts.write(changes)
    except (shortcuts.SteamError, ValueError, UnicodeError) as exc:
        raise steam_refusal(exc) from None
    written = []
    if planned is not None:
        try:
            written = artwork.apply(user, details["appid"], planned)
        except (artwork.ArtworkError, OSError) as exc:
            error = "The shortcut was added, but its artwork was not: {}".format(exc)
    return dict(result, state="added", artwork=artwork_summary(planned, written, report, error))


def shortcut_rows(args, everything=True):
    """(Steam folder, rows) of the Lepton shortcuts, with Runtime names."""
    from leptron import steam_shortcuts as shortcuts
    root = steam_folder()
    try:
        targets = library_targets(transactions.selection())
    except transactions.Refusal:
        targets = {}
    rows, complete = shortcuts.listing(root, targets, everything=everything)
    installed = {}
    for entry in discovery.discover()["runtimes"]:
        if entry["state"] == "ready":
            installed[(entry.get("describe") or {}).get("tool_id") or entry["tool_id"]] = short_name(entry)
    for row in rows:
        row["runtime"] = installed.get(row["tool"])
        row["runtime_installed"] = row["tool"] in installed
    return root, rows, complete


def matching_rows(rows, args):
    """The rows APP names: a package or app name, an External App's file, or
    --google-play (the old Google Play shortcut, for list and remove)."""
    from leptron import steam_shortcuts as shortcuts
    if getattr(args, "google_play", False):
        return [row for row in rows if row["kind"] == "google-play"], shortcuts.GOOGLE_PLAY_PACKAGE
    external = external_file(args.app) if args.app else None
    if external is not None:
        target = os.path.realpath(str(external))
        found = [row for row in rows if row["target"] == target]
        if found or not fmt.PACKAGE.fullmatch(args.app):
            return found, str(external)
    package = args.app
    if not fmt.PACKAGE.fullmatch(package):
        package = transactions.resolve(args.app)[1]
    # By the Library file, so an uninstalled app's shortcuts are still found.
    root = transactions.selection()[0]
    targets = {os.path.realpath(str(root / package / (package + suffix))) for suffix in fmt.FORMATS}
    found = [row for row in rows if row["target"] in targets]
    for row in found:
        row["package"], row["kind"] = package, "library"
    return found, package


def library_targets(chosen):
    with transactions.locked(chosen, None) as root:
        targets = {}
        for directory in fmt.app_entries(root):
            for suffix in fmt.FORMATS:
                targets[str(directory / (directory.name + suffix))] = directory.name
    return targets


def steam_remove(args):
    from leptron import steam_shortcuts as shortcuts
    if not args.app and not args.google_play:
        raise transactions.Refusal("invalid-options", "Name the app, or use --google-play.")
    chosen = None
    if not args.google_play and fmt.PACKAGE.fullmatch(args.app) and not external_file(args.app):
        try:
            chosen = transactions.selection()
        except transactions.Refusal:
            pass
    root, rows, complete = shortcut_rows(args)
    rows, package = matching_rows(rows, args)
    try:
        changes, removed = [], []
        for target in sorted({row["target"] for row in rows}):
            more, gone = shortcuts.plan_remove(root, target)
            changes += more
            removed += gone
        if not removed:
            return {"package": package, "state": "unchanged", "removed": []}
        if len({path for path, _, _ in changes}) != len(changes):
            raise transactions.Refusal("ambiguous-shortcuts",
                "Steam has shortcuts for multiple package files. Review them in Steam. Nothing was changed.")
        result = {"package": package, "removed": removed}
        if not complete and getattr(args, "expect", None) is not None:
            raise transactions.Refusal("incomplete", "Some Steam accounts could not be checked.")
        shortcut_review(args, chosen if complete else None, changes, result)
        if args.dry_run:
            return dict(result, state="planned")
        if chosen:
            transactions.ensure_selected(chosen)
        steam_closed(args)
        shortcuts.write(changes)
    except (shortcuts.SteamError, ValueError, UnicodeError) as exc:
        raise steam_refusal(exc) from None
    from leptron import artwork
    gone, kept, error = [], [], None
    for item in removed:
        try:
            more_gone, more_kept = artwork.forget(Path(root) / "userdata" / item["user"], item["appid"])
        except (artwork.ArtworkError, OSError) as exc:
            error = "The shortcuts were removed, but not all of Leptron's artwork: {}".format(exc)
            continue
        gone += [str(path) for path in more_gone]
        kept += [str(path) for path in more_kept]
    return {**result, "state": "removed",
            "artwork": {"removed": gone, "kept": kept, "error": error}}


def steam_artwork(args):
    """Add or renew the artwork of an app's shortcuts: generated artwork
    from its APK and the person's own images. Only Leptron's own files are
    replaced (decision G5)."""
    from leptron import artwork
    from leptron import steam_shortcuts as shortcuts
    if not args.app:
        raise transactions.Refusal("invalid-options", "Name the app.")
    images = artwork_choices(args)
    root, rows, _ = shortcut_rows(args)
    rows, package = matching_rows(rows, args)
    if not rows:
        return {"package": package, "state": "unchanged", "shortcuts": [],
                "message": "{} has no Steam shortcuts.".format(package)}
    source = artwork_source(rows[0]["kind"], rows[0]["target"])
    if rows[0]["kind"] == "library":
        source = artwork_source("library", app_config(package)[3])
    if source is None and not images:
        raise transactions.Refusal("no-artwork", "Leptron has no artwork for this shortcut. Give your own images "
                                   "with --artwork KIND=FILE.")
    rendered = {}
    for row in rows:
        title = row.get("name")
        if title not in rendered:
            rendered[title] = rendered_artwork(source, refresh=args.refresh, title=title)
            folder, report, error = rendered[title]
            if folder is None and not images:
                raise transactions.Refusal("artwork-failed", error or "The artwork could not be rendered.")
    try:
        plans, icon_changes = [], []
        for row in rows:
            user = Path(root) / "userdata" / row["user"]
            folder, report, error = rendered[row.get("name")]
            planned = artwork.plan(user, row["appid"], folder, images)
            plans.append((row, user, planned))
            if planned["icon"] is not None:
                change = shortcuts.plan_icon(user, row["appid"], planned["icon"])
                if change:
                    icon_changes.append(change)
        busy = any(planned["writes"] or planned["removes"] for _, _, planned in plans) or icon_changes
        summary = [{"appid": row["appid"], "user": row["user"], "account": row["account"], "name": row["name"],
                    "writes": [kind for _, _, kind, _ in planned["writes"]],
                    "kept": [str(path) for _, path in planned["kept"]]} for row, _, planned in plans]
        if not busy:
            return {"package": package, "state": "unchanged", "shortcuts": summary, "artwork_error": error}
        if args.dry_run:
            return {"package": package, "state": "planned", "shortcuts": summary, "artwork_error": error}
        steam_closed(args)
        if icon_changes:
            shortcuts.write(icon_changes)
        for row, user, planned in plans:
            artwork.apply(user, row["appid"], planned)
    except (shortcuts.SteamError, ValueError, UnicodeError, OSError) as exc:
        raise steam_refusal(exc) from None
    return {"package": package, "state": "changed", "shortcuts": summary, "artwork_error": error,
            "icon_type": report.get("icon_type")}



def steam_update(args):
    """Point an app's shortcuts at its Lepton Runtime (or --runtime R): only
    Steam's compatibility tool mapping changes; AppID, name, artwork and
    data stay."""
    from leptron import steam_shortcuts as shortcuts
    if not args.app:
        raise transactions.Refusal("invalid-options", "Name the app.")
    root, rows, _ = shortcut_rows(args)
    rows, package = matching_rows(rows, args)
    if not rows:
        return {"package": package, "state": "unchanged", "shortcuts": [],
                "message": "{} has no Steam shortcuts.".format(package)}
    kind = rows[0]["kind"]
    if kind == "library":
        _, package, config, _ = app_config(package)
        tool, desc = app_runtime(config, args.runtime, "launch-checked-revision", args, package)
    else:
        tool, desc = pick_runtime(args, "launch", rows[0]["name"], lambda d: True)
    in_steam(desc)
    stale = [row for row in rows if row["tool"] != desc["tool_id"]]
    result = {"package": package, "runtime": desc["tool_id"],
              "runtime_version": str(desc.get("version") or "").lstrip("v"),
              "shortcuts": [dict(row, new_tool=desc["tool_id"]) for row in stale]}
    if not stale:
        return dict(result, state="unchanged")
    try:
        changes = shortcuts.plan_update(root, [row["appid"] for row in stale], desc["tool_id"])
        if args.dry_run:
            return dict(result, state="planned")
        steam_closed(args)
        shortcuts.write(changes)
    except (shortcuts.SteamError, ValueError, UnicodeError) as exc:
        raise steam_refusal(exc) from None
    return dict(result, state="updated")


def steam_list(args):
    root, rows, complete = shortcut_rows(args)
    if args.app or getattr(args, "google_play", False):
        rows, _ = matching_rows(rows, args)
    return {"shortcuts": rows, "complete": complete, "steam": str(root)}


def shortcuts_of_app(chosen, package):
    """The app's Library shortcuts, or None when Steam cannot be read."""
    from leptron import steam, steam_shortcuts as shortcuts
    try:
        root = steam_folder()
    except transactions.Refusal:
        return [] if steam.resolve().state in ("absent", "flatpak") else None
    try:
        rows, _ = shortcuts.listing(root, {str(chosen[0] / package / (package + suffix)): package
                                           for suffix in fmt.FORMATS})
    except (transactions.Refusal, ValueError, OSError, UnicodeError):
        return None
    return rows


def steam_counts(chosen):
    """{package: shortcut count}, or None when Steam cannot be read. No
    Steam at all: no shortcuts."""
    from leptron import steam, steam_shortcuts as shortcuts
    if steam.resolve().state in ("absent", "flatpak"):
        return {}
    try:
        root = steam_folder()
        rows, _ = shortcuts.listing(root, library_targets(chosen))
    except (transactions.Refusal, ValueError, OSError, UnicodeError):
        return None
    counts = {}
    for row in rows:
        counts[row["package"]] = counts.get(row["package"], 0) + 1
    return counts
