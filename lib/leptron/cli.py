# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""The leptron command line.

Exit codes follow the lepton-runtime convention: 0 done, 1 error, 2 usage,
3 refused. With --json a command prints exactly one JSON object. A refusal
or error also carries `title`, `message`, `data` and `actions` (see
docs/cli.md); programs act on `status` and `reason`, never on the text.
"""
import argparse
import json
import os
import sys
import threading

import leptron
from leptron import completion, discovery, paths, releases, runtime, runtime_install, settings, ui

EXIT_OK, EXIT_ERROR, EXIT_USAGE, EXIT_REFUSED = 0, 1, 2, 3

DESCRIPTION = """\
Leptron manages Android apps for Lepton Runtimes.

This is a development build. It manages Lepton Runtimes, selects Android
Libraries and inspects Android packages."""

INTERFACE_TEXT = "Lepton Runtime interface " + ", ".join(str(m) for m in leptron.INTERFACE_MAJORS)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("leptron: {}\n".format(message))
        sys.exit(EXIT_USAGE)


def emit(result, as_json, text=None):
    """Print RESULT as one JSON object, or TEXT (default: the message)."""
    if as_json:
        sys.stdout.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    else:
        sys.stdout.write((text if text is not None else result.get("message", "")) + "\n")


def version_result():
    return {
        "status": "ok",
        "product": "leptron",
        "version": leptron.__version__,
        "interface_majors": list(leptron.INTERFACE_MAJORS),
        "python": "{}.{}.{}".format(*sys.version_info[:3]),
    }


def version_text(result):
    return "Leptron {} ({})".format(result["version"], INTERFACE_TEXT)


def add_json(parser):
    # Also accepted after the command; SUPPRESS keeps a --json given before it.
    parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="print the result as one JSON object")


# ---------------------------------------------------------------- failures

def action(text, command=None):
    return {"text": text, "command": command}


# What a person can do next, by reason. Commands appear only once they exist.
NEXT_STEPS = {
    "not-found": [action("Give the folder of an installed Lepton Runtime: the one that holds lepton-runtime.")],
    "not-a-folder": [action("Give the folder of an installed Lepton Runtime: the one that holds lepton-runtime.")],
    "no-interface": [action("Leptron manages only Lepton Runtimes with the management interface. "
                            "An older Runtime still works in Steam as before.")],
    "entry-not-regular": [action("Reinstall this Lepton Runtime from its release.")],
    "entry-not-executable": [action("Reinstall this Lepton Runtime from its release.")],
    "unsupported-interface": [action("Use a Leptron version that supports this Runtime's interface.")],
    "unsupported-capability": [action("This Lepton Runtime is too old for this command. "
                                      "Install a newer Lepton Runtime.")],
    "timeout": [action("Try again with a longer time limit.", "--timeout SECONDS")],
    "busy": [action("Wait until the Runtime's other operation has finished, then try again.")],
    "modified": [action("Nothing was changed. Reinstall this Lepton Runtime to restore its files.")],
    "ambiguous": [action("Name the Runtime by its folder.", "leptron runtime list")],
    "untrusted": [action("Leptron runs a Runtime it finds only when its files are yours alone. If you trust "
                         "the folder, name it directly.", "leptron runtime info FOLDER")],
    "half-installed": [action("Run the Runtime's installer again, or remove the leftover folder.")],
    "registration-target-missing": [action("Remove the Steam registration, or reinstall the Runtime.")],
    "not-a-runtime": [action("Remove the Steam registration if you no longer need it.")],
    "previous-copy": [action("Keep it while its saved app profiles are needed; Leptron never removes it.")],
    "unsigned": [action("Install it only if you trust where it came from: repeat with --accept-unsigned.",
                        "--accept-unsigned")],
    "confirm-reinstall": [action("Repeat with --yes to reinstall it.", "--yes")],
    "already-installed": [action("Check it; reinstall it only if the check finds damage.",
                                 "leptron runtime check VERSION")],
    "different-runtime": [action("Install the bundle beside the existing Lepton Runtime, without --reinstall.")],
    "reinstall-target": [action("See the Lepton Runtimes Leptron found.", "leptron runtime list --all")],
    "signature-invalid": [action("Do not install this bundle. Get it again from the Lepton project's releases.")],
    "no-release-key": [action("Reinstall Leptron from its release.")],
    "manifest": [action("Do not install this bundle. Get it again from the Lepton project's releases.")],
    "checksum": [action("Try again; a damaged download is never used.", "leptron runtime install VERSION")],
    "incomplete": [action("Try again; a partial download is never used.", "leptron runtime install VERSION")],
    "address": [action("Do not install this release; report it to the Lepton project.")],
    "unknown-release": [action("See the published releases.", "leptron runtime available")],
    "nothing-installed": [action("See the published releases.", "leptron runtime available")],
    "steam-unavailable": [action("Install into Lepton's standalone folder instead.", "--standalone")],
    "space": [action("Free some space, then try again.")],
    "settings": [action("Repair or remove Leptron's settings file.")],
    "installer-host-check": [action("Fix what the bundle's installer reported, then try again.")],
}
NEXT_STEPS["network"] = [action("Check the internet connection, then try again.", "leptron runtime available")]
NEXT_STEPS["unknown-runtime"] = [action("See the Lepton Runtimes Leptron found.", "leptron runtime list --all")]

TITLES = {
    "info": "Leptron could not read this Lepton Runtime",
    "check": "Leptron could not check this Lepton Runtime",
    "available": "Leptron could not list Lepton Runtime releases",
    "install": "The Lepton Runtime was not installed",
    "update": "The Lepton Runtime was not updated",
    "use": "The Lepton Runtime for new apps was not changed",
}

CHECK_REFUSED_TITLES = {
    "modified": "This Lepton Runtime is not as it was installed",
}


def failure(command, result):
    """Add title, data and actions to a refusal or error outcome."""
    title = TITLES.get(command, "Leptron could not complete the " + command + " operation")
    if result.get("reason") == "outcome-unknown":
        title = "The Runtime operation could not be confirmed"
    if command == "check" and result.get("source") == "runtime":
        title = CHECK_REFUSED_TITLES.get(result.get("reason"), title)
    data = {"runtime": result.get("tool")}
    details = result.get("result")
    if isinstance(details, dict):
        data.update({key: value for key, value in details.items() if key not in ("status", "reason", "message")})
    result = dict(result, title=title, data=data, actions=NEXT_STEPS.get(result.get("reason"), []))
    if not result.get("message"):
        result["message"] = title + "."
    return result


def failure_text(result):
    lines = [result["title"], result["message"]]
    for step in result["actions"]:
        lines.append("Next: " + step["text"] + (" ({})".format(step["command"]) if step["command"] else ""))
    return "\n".join(lines)


# ---------------------------------------------------------------- commands

def cmd_self_change(args):
    from leptron import installer, self_update
    try:
        code, result = self_update.run(args)
    except (releases.ReleaseError, installer.Refused, OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
        reason = getattr(exc, "reason", "installation")
        failed = (not isinstance(exc, (installer.Refused, releases.ReleaseError)) or reason in
                  ("malformed-response", "network", "rate-limit", "download", "incomplete-discovery",
                   "staging", "incomplete", "no-ssh-keygen"))
        code = EXIT_ERROR if failed else EXIT_REFUSED
        result = {"status": "error" if failed else "refused", "reason": reason, "source": "leptron",
                  "message": str(exc), "recovery_required": reason == "recovery-required"}
    uncertain = result.get("state") == "unknown"
    result.setdefault("recovery_required", False if not code else None)
    result.update(operation=args.self_command, restart_required=None if uncertain else
                  result.get("state") in ("installed", "rolled-back"))
    if code:
        result.update(title="Leptron self-management did not complete", actions=[],
                      data={"recovery_required": result.get("recovery_required")})
        if not args.json:
            sys.stderr.write(result["message"] + "\n")
            return code
    emit(result, args.json)
    return code


def cmd_self(args):
    from leptron import self_releases
    try:
        result = self_releases.query(args.self_command, getattr(args, "prereleases", False))
    except releases.ReleaseError as exc:
        return local_failure(args, "Leptron release discovery failed", exc.reason, exc, error=True)
    except (OSError, RecursionError) as exc:
        return local_failure(args, "Cannot inspect Leptron installation", "installation", exc, error=True)
    emit(result, args.json, self_releases.text(result))
    return EXIT_OK


def cmd_self_restore_command(args):
    from leptron import application, installer
    try:
        state, path = application.put_back_command()
    except (OSError, installer.Refused) as exc:
        return local_failure(args, "Cannot put the leptron command back", "command", exc, error=True)
    if state == "not-installed":
        return local_failure(args, "Cannot put the leptron command back", "unmanaged-installation",
                             "Leptron is not installed in its own folder; install it with its installer.")
    message = {"restored": "Put the leptron command back: {}",
               "present": "{} is already there; it was left as it is."}[state].format(path)
    emit({"status": "ok", "state": state, "path": path, "message": message}, args.json, message)
    return EXIT_OK


def cmd_status(args):
    from leptron import status
    result = status.collect()
    emit(result, args.json, status.text(result))
    return EXIT_OK


def cmd_version(args):
    result = version_result()
    emit(result, args.json, version_text(result))
    return EXIT_OK


def android_text(android):
    release = android.get("release")
    api = android.get("sdk")
    parts = ["Android {}".format(release) if release else "Android"]
    if api is not None:
        parts.append("(API {})".format(api))
    if android.get("security_patch"):
        parts.append("security patch {}".format(android["security_patch"]))
    return " ".join(parts)


def translator_text(data):
    info = data.get("translator_info")
    if isinstance(info, dict) and info.get("name"):
        if info.get("version"):
            return "{} {}".format(info["name"], info["version"])
        if isinstance(info.get("revision"), str) and info["revision"]:
            return "{} (source {})".format(info["name"], info["revision"][:12])
        return str(info["name"])
    if "translator_info" in data and data.get("translator_info") is None and data.get("translator") in (None, "none"):
        return "none"
    return str(data.get("translator") or "not recorded")


def info_text(result, verbose=False):
    data = result["result"]
    interface = data.get("interface", {})
    android = data.get("android") if isinstance(data.get("android"), dict) else {}
    lines = [
        "{}".format(data.get("display_name") or data.get("tool_id")),
        "  Lepton Runtime:    {}".format(discovery.full_name(data)),
        "  Android System:    {}".format(android_text(android)),
        "  ARM64 Translator:  {}".format(translator_text(data)),
        "  Steam:             {}".format("registered" if data.get("steam_registered") else "not registered here"),
        "  Interface:         {}.{}".format(interface.get("major"), interface.get("minor")),
    ]
    if verbose:
        lines += [
            "  Steam tool ID:     {}".format(data.get("tool_id")),
            "  Folder:            {}".format(data.get("root") or result["tool"]),
            "  Android image:     {}".format(data.get("image_id")),
            "  Android Base:      {}".format(data.get("base_id")),
            "  Capabilities:      {}".format(", ".join(data.get("capabilities", []))),
        ]
    return "\n".join(lines)


def place_text(entry):
    text = discovery.PLACE_TEXT[entry["place"]]
    if entry["place"] in ("standalone", "extra"):
        text += ", registered with Steam" if entry["steam_registered"] else ", not registered with Steam"
    return text


def found_info_text(entry, verbose=False):
    """info for a Runtime Leptron found: its description and where it is."""
    if entry["state"] == "ready":
        text = info_text({"result": entry["describe"], "tool": entry["root"]}, verbose)
        lines = text.split("\n")
        lines.insert(4, "  Place:             {}".format(place_text(entry)))
        lines = [line for line in lines if not line.startswith("  Steam:  ")]
        return "\n".join(lines)
    lines = [
        "{}".format(entry["display_name"] or entry["tool_id"] or entry["path"]),
        "  Lepton Runtime:    {}".format(discovery.full_name(entry) if entry["version"] else "unknown"),
        "  Place:             {}".format(place_text(entry)),
        "  State:             {}".format(entry["message"]),
    ]
    if verbose:
        lines += ["  Steam tool ID:     {}".format(entry["tool_id"]), "  Folder:            {}".format(entry["path"])]
    return "\n".join(lines)


def runtime_exit(result):
    if result["status"] in ("ok", "new"):
        return EXIT_OK
    if result["status"] in ("refused", "busy", "confirmation-required"):
        return EXIT_REFUSED
    return EXIT_ERROR


def refusal(wanted, reason, message, **data):
    result = runtime.outcome(wanted, "refused", reason, message)
    result["result"] = data
    return result


def find(wanted):
    """(entry or None, refusal or None) for R by version, name or tool ID."""
    found = discovery.discover()
    entry, problem = discovery.choose(wanted, found)
    if problem:
        reason = "unknown-runtime" if problem["reason"] == "not-found" else problem["reason"]
        return None, refusal(wanted, reason, problem["message"], candidates=problem["candidates"])
    return entry, None


def cmd_runtime(args):
    if args.runtime_command == "remove":
        if args.json and args.yes and not args.dry_run and not args.expect:
            return finish(args, refusal("", "confirmation-required", "Preview removal and pass --expect DIGEST."), None)
        return cmd_application(args)
    if args.runtime_command == "list":
        return cmd_runtime_list(args)
    if args.runtime_command == "available":
        return cmd_runtime_available(args)
    if args.runtime_command == "install":
        return cmd_runtime_install(args)
    if args.runtime_command == "update":
        return cmd_runtime_update(args)
    if args.runtime_command == "use":
        return cmd_runtime_use(args)
    wanted = args.runtime
    entry = None
    if not discovery.looks_like_path(wanted):
        entry, problem = find(wanted)
        if problem:
            return finish(args, problem, None)
    if args.runtime_command == "info":
        if entry is None:
            result = runtime.describe(wanted, timeout=args.timeout or runtime.DESCRIBE_TIMEOUT)
            text = info_text(result, args.verbose) if result["status"] == "ok" else None
        elif entry["state"] in ("ready", "older"):
            result = runtime.outcome(entry["root"], "ok", source="leptron", result=entry["describe"])
            result["runtime"] = entry
            text = found_info_text(entry, args.verbose)
        else:
            result = refusal(entry["path"], entry["reason"], entry["message"], runtime_entry=entry)
            text = None
        if result["status"] == "ok":
            from leptron import application, catalogue
            try:
                result["dependencies"] = application.dependencies(result["tool"], result["result"])
            except (application.RuntimeFailure, catalogue.CatalogueError, ValueError, OSError) as exc:
                result["dependencies"] = {"state": "unknown", "message": str(exc)}
            if text and "blockers" in result["dependencies"]:
                text += "\n" + "\n".join(result["dependencies"]["blockers"])
    else:
        if entry is not None and entry["state"] != "ready":
            reason = "no-interface" if entry["state"] == "older" else entry["reason"]
            result = refusal(entry["path"], reason, entry["message"], runtime_entry=entry)
        else:
            result = runtime.verify(entry["root"] if entry else wanted,
                                    timeout=args.timeout or runtime.VERIFY_TIMEOUT)
        text = "This Lepton Runtime is complete and unchanged." if result["status"] == "ok" else None
    return finish(args, result, text)


def finish(args, result, text):
    code = runtime_exit(result)
    if code != EXIT_OK:
        result = failure(getattr(args, "runtime_command", args.command), result)
        if not args.json:
            sys.stderr.write("leptron: " + failure_text(result) + "\n")
            return code
    emit(result, args.json, text)
    return code


def table(rows):
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return ["   ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip() for row in rows]


def android_short(android):
    android = android if isinstance(android, dict) else {}
    return android_text({key: android.get(key) for key in ("release", "sdk")})


def list_text(found, show_all):
    shown = [e for e in found["runtimes"] if show_all or e["state"] in ("ready", "unread")]
    hidden = len(found["runtimes"]) - len(shown)
    lines = []
    if shown:
        rows = [("Lepton Runtime", "Android System", "ARM64 Translator", "Place")]
        for entry in shown:
            place = discovery.PLACE_TEXT[entry["place"]]
            if entry["state"] == "older":
                place += " (older: no management interface)"
            elif entry["state"] == "attention":
                place += " (needs attention)"
            if entry["duplicate"]:
                place += " (duplicate)"
            ready = entry["state"] == "ready"
            rows.append((discovery.full_name(entry) if entry["version"] or entry["tool_id"]
                         else os.path.basename(entry["path"]),
                         android_short(entry["android"]) if ready else "-",
                         translator_text(entry) if ready else "-", place))
        lines += table(rows)
    else:
        lines.append("No Lepton Runtime was found." if not found["runtimes"] else
                     "No usable Lepton Runtime was found.")
    older_place = [e for e in shown if e["state"] == "ready" and e["place"] == "external"]
    if older_place:
        lines += ["", "{} in an older location. It works, but Leptron installs new Lepton Runtimes in the "
                  "standard place. 'leptron runtime info VERSION' shows the details.".format(
                      "1 Lepton Runtime is" if len(older_place) == 1 else
                      "{} Lepton Runtimes are".format(len(older_place)))]
    attention = [e for e in shown if e["state"] == "attention"]
    if attention:
        lines.append("")
        for entry in attention:
            lines.append("Needs attention: {}: {}".format(entry["path"], entry["message"]))
    for note in found["notes"]:
        lines += ["", "Note: " + note["message"]]
    if hidden:
        lines += ["", "{} more (older, or needing attention): leptron runtime list --all".format(hidden)]
    if not found["runtimes"]:
        lines += ["", "Leptron looks in {} and in Steam's compatibility tools folder.".format(
            paths.lepton_tools_dir())]
    return "\n".join(lines)


def cmd_runtime_list(args):
    found = discovery.discover()
    if args.app:
        from leptron import application, catalogue
        try:
            chosen, package, config, _ = application.app_config(args.app)
            from leptron import transactions, library_format as fmt
            with transactions.locked(chosen, package) as root:
                candidate = fmt.load_candidate(root / package, config)
                revision = candidate["config"]["revision"] if candidate else None
        except (catalogue.CatalogueError, OSError, ValueError) as exc:
            return local_failure(args, "Library operation refused", getattr(exc, "reason", "library-app"), exc)
        ready = [row for row in found["runtimes"] if row["state"] == "ready"]

        outcomes = [None] * len(ready)

        def check(index):
            outcomes[index] = runtime.call(ready[index]["root"], [
                "check", "--library", chosen[0], "--package", package,
                "--profile", chosen[0] / "compatdata" / package], 90)

        # Each Runtime checks the App Profile on its own; ask them all at once.
        threads = [threading.Thread(target=check, args=(index,)) for index in range(len(ready))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        needed = {"launch-checked-revision", "launch-json", "launch-remembers-runtime"}
        made_with = application.profile_kind(chosen[0], package)
        for row, checked in zip(ready, outcomes):
            checked = checked or runtime.outcome(row["root"], "error", "check-failed",
                                                 "The Runtime's check did not finish.")
            row["app_profile"] = {"status": checked["status"], "reason": checked["reason"],
                                  "message": checked["message"]}
            desc = row.get("describe") or {}
            row["launch_defaults"] = discovery.launch_defaults(row["root"], desc)
            conflict = application.kind_conflict(config, package, made_with, desc)
            if conflict:
                # An app keeps the kind of Runtime (standard or Android TV, with
                # or without Google apps) its data was made with, until its App
                # Profile is deleted.
                row["app_profile"] = {"status": "refused", "reason": conflict[0], "message": conflict[1]}
                continue
            # Any other Runtime may be chosen, as in Steam: one that needs a
            # migration or refuses explains it itself when the app starts.
            if (not row["duplicate"] and row["reason"] != "previous-copy"
                    and needed.issubset(desc.get("capabilities", []))):
                row["launch_token"] = application.launch_token(chosen, config, candidate, row["root"], desc)
        found["application"] = {"package": package, "preferred_runtime": application.preference(config),
                                "google_apps": (made_with or {}).get("gapps"),
                                "form_factor": (made_with or {}).get("form_factor"),
                                "revision": config["revision"], "candidate": revision,
                                "library": {"path": str(chosen[0]), "id": chosen[1]}}
    result = dict(found, status="ok", runtime_operations=["install-signed", "remove-registered"])
    emit(result, args.json, None if args.app else list_text(found, args.all))
    return EXIT_OK


def installed_versions():
    """(Form factor, version) of the Lepton Runtimes Leptron finds, from its cache when it can."""
    found = set()
    for entry in discovery.discover()["runtimes"]:
        version = releases.parse_version(entry.get("version"))
        if version is not None:
            found.add((entry["form_factor"], version))
    return found


def available_text(result):
    shown = result["releases"] + result["tv_releases"]
    if not shown:
        return "No Lepton Runtime release is published yet."
    rows = [("Lepton Runtime", "Published", "")]
    for item in shown:
        notes = [note for note, wanted in (("prerelease", item["prerelease"]), ("signed", item["signed"]),
                                           ("installed", item["installed"])) if wanted]
        rows.append((releases.short_tag(item["version"]), item["published"] or "?", ", ".join(notes)))
    lines = table(rows)
    if result["prerelease_period"]:
        lines += ["", "No stable release is published yet, so prereleases are shown."]
    elif result["hidden_prereleases"]:
        lines += ["", "{} prerelease{} not shown: leptron runtime available --prereleases".format(
            result["hidden_prereleases"], "" if result["hidden_prereleases"] == 1 else "s")]
    return "\n".join(lines)


def cmd_runtime_available(args, transport=None):
    try:
        found, skipped = releases.fetch(transport)
    except releases.ReleaseError as exc:
        result = runtime.outcome(releases.REPOSITORY, "error", exc.reason, exc.message)
        return finish(args, result, None)
    installed = installed_versions()
    items = {}
    for kind in ("phone", "tv"):
        items[kind] = [dict(r.as_dict(), installed=(kind, r.version) in installed)
                       for r in releases.offered(releases.of_kind(found, kind), args.prereleases)]
    # Android TV releases have their own list: callers that do not know them
    # keep seeing standard releases only.
    result = {
        "status": "ok", "repository": releases.REPOSITORY, "releases": items["phone"], "tv_releases": items["tv"],
        "prerelease_period": not any(not r.prerelease for r in releases.of_kind(found, "phone")),
        "hidden_prereleases": len(found) - len(items["phone"]) - len(items["tv"]),
        "skipped": [{"version": tag, "reason": reason} for tag, reason in skipped],
    }
    emit(result, args.json, available_text(result))
    return EXIT_OK


def confirmer(args):
    """Asks on the terminal; None when nobody can answer (--json, no terminal)."""
    if args.json or not sys.stdin.isatty():
        return None

    def confirm(question):
        sys.stderr.write(question + " [y/N] ")
        sys.stderr.flush()
        answer = sys.stdin.readline().strip().casefold()
        return answer in ("y", "yes")
    return confirm


def size_text(size):
    return "{:.0f} MB".format(size / 1e6) if size else "unknown size"


def plan_text(plan):
    lines = []
    release = plan.get("release")
    if release:
        lines.append("Lepton Runtime {} (published {}, {}{})".format(
            releases.short_tag(release["version"]), release["published"] or "?", size_text(release["size"]),
            ", signed" if release["signed"] else ", not signed"))
        lines.append("  Download: to {}".format(plan["download"]))
    else:
        lines.append("Lepton Runtime bundle {}".format(plan.get("file")))
    lines.append("  Install into: {}".format(plan["place"]))
    if plan.get("reinstall"):
        lines.append("  Replaces: the installed copy of the same Lepton Runtime (confirmed before anything changes)")
    return "\n".join(lines)


def installed_text(result, beside=None):
    if result.get("state") == "planned":
        return plan_text(result["plan"]) + "\nVerified. Confirm with --yes --expect " + result["digest"]
    if result.get("dry_run"):
        return plan_text(result["plan"]) + "\nNothing was downloaded or changed (--dry-run)."
    status = result["installed"]
    entry = result.get("runtime") or {}
    version = discovery.short_name(entry if entry.get("version") else
                                   {"version": status.get("bundle_id"), "tool_id": status.get("tool_id") or ""})
    lines = ["Lepton Runtime {} is {} in {}.".format(
        version, "reinstalled" if result["plan"].get("reinstall") else "installed",
        runtime_install.place_text(status.get("layout")))]
    lines.append("  Folder: {}".format(status.get("root")))
    check = result.get("check")
    if result.get("older"):
        lines.append("It is an older Lepton Runtime: Steam games can use it, but Library apps need Lepton "
                     "Runtime 0.5.0 or later.")
    if check:
        lines.append("  Check:  {}".format("complete and unchanged" if check["status"] == "ok" else
                                           "{} ({})".format(check["message"], check["reason"])))
    if status.get("registration"):
        lines.append("In Steam it appears under Properties > Compatibility after Steam restarts.")
    if beside:
        lines.append("Apps using Lepton Runtime {} keep it until you choose otherwise.".format(beside))
    lines.append("The Lepton Runtime for new apps is unchanged.")
    return "\n".join(lines)


def install_finish(args, run, beside=None):
    try:
        result = run()
    except runtime_install.Stop as stop:
        return finish(args, stop.outcome, None)
    except settings.SettingsError as exc:
        return finish(args, runtime.outcome("", "refused", "settings", str(exc)), None)
    if beside:
        result["beside"] = beside
    return finish(args, result, installed_text(result, beside))


def cmd_runtime_install(args):
    if args.source is None and not args.tv:
        return finish(args, refusal("", "usage", "Give a version ('leptron runtime available' lists them), a bundle "
                                    "file, or --tv for the newest Android TV version."), None)
    if args.tv:
        if args.source is None:
            try:
                args.source = runtime_install.newest("tv")
            except runtime_install.Stop as stop:
                return finish(args, stop.outcome, None)
        elif runtime_install.looks_like_file(args.source):
            return finish(args, refusal("", "usage", "--tv chooses a published version. A bundle file already says "
                                        "whether it is for Android TV: leave out --tv."), None)
        elif not args.source.startswith(releases.TV_TAG):
            args.source = releases.TV_TAG + args.source
    if args.prepare or args.expect is not None:
        if args.dry_run or args.reinstall or args.accept_unsigned:
            return finish(args, refusal("", "usage", "Checked installation requires a new signed release."), None)
        return install_finish(args, lambda: runtime_install.checked_install(
            args.source, args.place, args.prepare, args.yes, args.expect))
    return install_finish(args, lambda: runtime_install.install(
        args.source, choice=args.place, reinstall=args.reinstall, yes=args.yes,
        accept_unsigned=args.accept_unsigned, dry_run=args.dry_run, confirm=confirmer(args)))


def cmd_runtime_update(args):
    try:
        entry, release = runtime_install.update_plan(args.runtime)
    except runtime_install.Stop as stop:
        return finish(args, stop.outcome, None)
    current = discovery.short_name(entry)
    if release is None:
        result = {"status": "ok", "source": "leptron", "runtime": entry, "up_to_date": True,
                  "message": "Lepton Runtime {} is the newest published release.".format(current)}
        emit(result, args.json, result["message"])
        return EXIT_OK
    return install_finish(args, lambda: runtime_install.install(
        release.tag, choice=args.place, yes=args.yes, accept_unsigned=args.accept_unsigned,
        dry_run=args.dry_run, confirm=confirmer(args)), beside=current)


def cmd_runtime_use(args):
    if args.app:
        return cmd_application(args)
    try:
        if args.runtime is None and not args.default:
            chosen = settings.new_apps_runtime()
            result = {"status": "ok", "source": "leptron", "new_apps_runtime": chosen}
            text = ("New apps use Lepton Runtime {} ({}).".format(discovery.short_name(chosen),
                                                                  chosen.get("path"))
                    if chosen else "New apps: Leptron asks which Lepton Runtime to use each time.")
            emit(result, args.json, text)
            return EXIT_OK
        if not args.new_apps:
            sys.stderr.write("leptron: say what the choice is for: --new-apps (choosing for one app comes "
                             "later)\n")
            return EXIT_USAGE
        if args.default and args.runtime is not None:
            sys.stderr.write("leptron: give either a Lepton Runtime or --default, not both\n")
            return EXIT_USAGE
        if args.default:
            settings.set_new_apps_runtime(None)
            result = {"status": "ok", "source": "leptron", "new_apps_runtime": None}
            emit(result, args.json, "New apps: Leptron will ask which Lepton Runtime to use each time.")
            return EXIT_OK
        if discovery.looks_like_path(args.runtime):
            wanted = os.path.realpath(os.path.expanduser(args.runtime))
            found = discovery.discover()
            entry = next((e for e in found["runtimes"] if e["root"] == wanted), None)
            if entry is None:
                return finish(args, refusal(args.runtime, "unknown-runtime",
                                            "No Lepton Runtime Leptron finds is in {}.".format(wanted)), None)
        else:
            entry, problem = find(args.runtime)
            if problem:
                return finish(args, problem, None)
        if entry["state"] != "ready":
            reason = "no-interface" if entry["state"] == "older" else entry["reason"] or "attention"
            return finish(args, refusal(entry["path"], reason, "Only a usable Lepton Runtime with the management "
                                        "interface can be chosen for new apps. " + (entry["message"] or ""),
                                        runtime_entry=entry), None)
        chosen = settings.set_new_apps_runtime(entry)
    except settings.SettingsError as exc:
        return finish(args, runtime.outcome(args.runtime or "", "refused", "settings", str(exc)), None)
    result = {"status": "ok", "source": "leptron", "new_apps_runtime": chosen}
    emit(result, args.json, "New apps will use Lepton Runtime {}. Apps you already have keep theirs.".format(
        discovery.short_name(chosen)))
    return EXIT_OK


def local_failure(args, title, reason, exc, *, error=False, data=None):
    result = {"status": "error" if error else "refused", "source": "leptron", "reason": reason,
              "title": title, "message": str(exc), "data": data or {}, "actions": []}
    if args.json:
        emit(result, True)
    else:
        sys.stderr.write("leptron: " + failure_text(result) + "\n")
    return EXIT_ERROR if error else EXIT_REFUSED


def cmd_library(args):
    from leptron import library, settings
    verb = args.library_command
    try:
        if verb == "create":
            result = library.create(args.path)
        elif verb == "use":
            result = library.use(args.path)
        elif verb == "disconnect":
            result = library.disconnect()
        else:
            result = library.describe()
    except library.LibraryError as exc:
        return local_failure(args, "Android Library operation refused", exc.reason, exc)
    except settings.SettingsError as exc:
        return local_failure(args, "Android Library settings could not be read", "settings", exc)
    except (OSError, ValueError, RuntimeError) as exc:
        return local_failure(args, "Android Library operation failed", "library-io", exc, error=True)
    current = result["library"]
    lines = []
    if verb == "disconnect":
        lines.append("Disconnected Leptron's Library selection. Library files are kept.")
    elif current:
        lines.append("Android Library: {} ({})".format(current["path"], current["state"]))
        if current["state"] == "disconnected":
            lines.append("Reconnect the storage containing the selected Android Library.")
        elif current["state"] == "replaced":
            lines.append("A different Library is at the selected path. Reconnect the original or choose the new Library explicitly.")
        elif current.get("message"):
            lines.append(current["message"])
    else:
        lines.append("No Android Library selected.")
    for entry in result["candidates"]:
        if entry != current:
            lines.append("Found {} ({})".format(entry["path"], entry["state"]))
    if result["duplicate_ids"]:
        lines.append("Multiple locations have the same Library identity. Check the paths before selecting one.")
    retained = result["retained_data_registry"]
    if retained["state"] == "present":
        lines.append("Found {} retained-data record file(s) in {}.".format(retained["record_files"], retained["path"]))
    elif retained["state"] == "unreadable":
        lines.append("The retained-data registry cannot be read at {}.".format(retained["path"]))
    emit(dict(result, status="ok", source="leptron"), args.json, "\n".join(lines))
    return EXIT_OK


def cmd_inspect(args):
    from leptron import apk
    try:
        data = apk.inspect(args.file, args.locale)
    except apk.ExtractorUnavailable as exc:
        return local_failure(args, "APK metadata reader unavailable", "apk-extractor", exc, error=True)
    except apk.SignatureVerificationError as exc:
        return local_failure(args, "Package signature verification failed", "signature-failed", exc,
                             data={"signature_verification": "failed"})
    except (ValueError, OSError) as exc:
        return local_failure(args, "Package inspection refused", "invalid-package", exc)
    description = "{} ({})\nVersion {} (code {})\n{} APK(s), {} OBB file(s)".format(
        data["name"], data["package"], data["version_name"] or "unspecified",
        data["version_code"], len(data["apks"]), len(data["obbs"]))
    if data["signature_verification"] == "unverified":
        description += "\nHost signature verification was unavailable."
    emit({"status": "ok", "source": "leptron", "data": data}, args.json, description)
    return EXIT_OK


def cmd_catalogue(args):
    from leptron import catalogue, library, settings
    app = getattr(args, "app", None)
    long = getattr(args, "long", False)
    detailed = app is not None or long
    try:
        result = catalogue.read(app, verify=detailed)
    except catalogue.CatalogueError as exc:
        return local_failure(args, "Android Library catalogue unavailable", exc.reason, exc, data=exc.details)
    except (library.LibraryError, settings.SettingsError) as exc:
        return local_failure(args, "Android Library settings could not be read", "settings", exc)
    except (OSError, ValueError, RuntimeError) as exc:
        return local_failure(args, "Android Library catalogue could not be read", "library-io", exc, error=True)
    apps = [result["app"]] if app is not None else result["apps"]
    if app is not None:
        from leptron import menu
        package = result["app"]["package"]
        try:
            if menu.records(result["library"]["id"], package, True):
                result["menu_warning"] = ("This legacy desktop entry needs the old Runtime launcher. "
                                          "Adopt it with 'leptron menu add {}'.".format(package))
        except (ValueError, OSError) as exc:
            result["menu_warning"] = "Could not check the desktop entry: {}".format(exc)
    if args.json:
        emit(dict(result, status="ok", source="leptron"), True)
        return EXIT_OK
    if long:
        text = "\n".join(catalogue.describe(entry, True) for entry in apps)
    elif app is not None:
        text = app_info_text(result["app"])
    else:
        text = app_table(apps)
    if result.get("menu_warning"):
        text += "\n" + result["menu_warning"]
    emit(dict(result, status="ok", source="leptron"), False, text or "The Android Library has no apps.")
    return EXIT_OK


def runtime_names():
    """{Steam tool ID: short version} of the Lepton Runtimes found."""
    names = {}
    for entry in discovery.discover()["runtimes"]:
        tool_id = (entry.get("describe") or {}).get("tool_id") or entry.get("tool_id")
        if tool_id:
            names[tool_id] = discovery.short_name(dict(entry, tool_id=tool_id))
    return names


def app_version(stored):
    if not stored:
        return "-"
    name = str(stored.get("version_name") or "").split("+")[0].split(" ")[0]
    return "{} ({})".format(name, stored["version_code"]) if name else "code {}".format(stored["version_code"])


def app_table(apps):
    from leptron import application, transactions
    from leptron.catalogue import safe_text
    if not apps:
        return ""
    names = runtime_names()
    try:
        counts = application.steam_counts(transactions.selection())
    except (transactions.Refusal, ValueError, OSError):
        counts = None
    rows = [("Name", "Package ID", "Version", "Lepton Runtime", "Steam")]
    notes = []
    for entry in apps:
        chosen = entry.get("preferred_runtime") or {}
        runtime_text = names.get(chosen.get("tool_id"), "missing: " + str(chosen.get("tool_id"))) \
            if chosen.get("tool_id") else "not chosen"
        count = (counts or {}).get(entry["package"], 0)
        steam_text = "?" if counts is None else ("{} shortcut{}".format(count, "" if count == 1 else "s")
                                                 if count else "-")
        rows.append((safe_text(entry["name"] or entry["package"]), entry["package"], app_version(entry["stored"]),
                     runtime_text, steam_text))
        if entry["state"] != "ready":
            notes.append("{}: {} ({})".format(entry["package"], entry["state"], entry.get("message") or
                                             "see 'leptron info {}'".format(entry["package"])))
        elif entry["candidate"]["state"] == "pending":
            notes.append("{}: update to {} staged; it is installed when the app next starts.".format(
                entry["package"], app_version(entry["candidate"])))
    lines = ui.columns(rows)
    if notes:
        lines += [""] + notes
    return "\n".join(lines)


def app_info_text(entry):
    from leptron import application, transactions
    from leptron.catalogue import safe_text
    package = entry["package"]
    lines = ["{} ({})".format(safe_text(entry["name"] or package), package)]
    stored = entry["stored"]
    if stored:
        lines.append("  Version:          {}".format(app_version(stored)))
        checked = stored.get("signature_verifier")
        lines.append("  Signature:        {}".format("checked with apksigner" if checked else "not checked"))
    else:
        lines.append("  State:            {}".format(entry["state"]))
    android = entry.get("android_installation") or {}
    records = android.get("records") or []
    if android.get("state") != "recorded":
        installed = "not yet (Android installs it when the app first starts)"
    elif records and all(record.get("freshness") == "matches-stored-revision" for record in records):
        installed = "yes, this version"
    else:
        installed = "an earlier version (updated when the app next starts)"
    lines.append("  Installed:        {}".format(installed))
    if entry["candidate"]["state"] == "pending":
        lines.append("  Staged update:    {} (installed when the app next starts)".format(
            app_version(entry["candidate"])))
    chosen = entry.get("preferred_runtime") or {}
    names = runtime_names()
    lines.append("  Lepton Runtime:   {}".format(
        names.get(chosen.get("tool_id"), "missing ({})".format(chosen.get("tool_id")))
        if chosen.get("tool_id") else "not chosen ('leptron runtime use R --app {}')".format(package)))
    try:
        chosen_library = transactions.selection()
    except (transactions.Refusal, ValueError, OSError):
        chosen_library = None
    if chosen_library:
        profile = chosen_library[0] / "compatdata" / package
        lines.append("  App Profile:      {}{}".format(profile, "" if profile.exists() else " (not created yet)"))
        try:
            found = application.steam_list(argparse.Namespace(app=package))["shortcuts"]
            shown = ["\"{}\" ({})".format(row["name"], row["account"] or row["user"]) for row in found]
            lines.append("  Steam shortcuts:  {}".format(", ".join(shown) if shown else
                                                         "none ('leptron steam add {}')".format(package)))
        except (transactions.Refusal, ValueError, OSError):
            pass
        try:
            others = application.other_data(chosen_library, package)
        except (transactions.Refusal, application.RuntimeFailure):
            others = None
        if others and others[1]:
            lines.append("  Other data:")
            lines += ["    " + application.other_text(row) for row in others[1]]
            lines.append(f"    Delete all other data with 'leptron profile remove {package} other' "
                         "or one folder with 'leptron profile remove FOLDER'.")
    lines.append("  Shared folders:   {}".format(entry.get("shared_folders") or "none"))
    return "\n".join(lines)


def steam_heading(args):
    if args.steam_command == "list":
        return "Steam shortcuts not listed"
    return "Steam shortcut not changed"


def cmd_steam(args):
    from leptron import application, catalogue, settings
    try:
        if args.steam_command == "add":
            result = application.steam_add(args)
        elif args.steam_command == "remove":
            result = application.steam_remove(args)
        elif args.steam_command == "update":
            result = application.steam_update(args)
        elif args.steam_command == "artwork":
            result = application.steam_artwork(args)
        else:
            result = application.steam_list(args)
    except application.RuntimeFailure as exc:
        return finish(args, exc.outcome, None)
    except catalogue.CatalogueError as exc:
        return local_failure(args, steam_heading(args), exc.reason, exc, data=exc.details)
    except (settings.SettingsError, ValueError, OSError) as exc:
        return local_failure(args, steam_heading(args), "steam-files", exc)
    emit(dict(result, status="ok", source="leptron"), args.json, steam_text(args, result))
    return EXIT_OK


def runtime_text(row):
    if row["runtime"]:
        return row["runtime"]
    if row["tool"]:
        return "{} (not installed)".format(row["tool"])
    return "none"


ARTWORK_KINDS = ("portrait", "horizontal", "hero", "logo", "icon")


def artwork_lines(art):
    """Lines about a shortcut's artwork: what was added or kept."""
    if not art:
        return []
    lines = []
    written = [kind for kind in ARTWORK_KINDS if kind in (art.get("written") or [])]
    if written:
        line = "Added artwork: {}.".format(", ".join(written))
        if art.get("icon_type") == "generic":
            line += " The app has no icon Leptron can show, so the artwork uses a plain one."
        lines.append(line)
    for path in art.get("kept") or []:
        lines.append("Kept artwork that Leptron did not make: {}".format(path))
    if art.get("error"):
        lines.append(art["error"])
    return lines


def steam_text(args, result):
    command = args.steam_command
    if command == "add":
        runtime_name = result["runtime_version"] or result["runtime"]
        if result["state"] == "planned":
            return "Would add \"{}\" to Steam for {}, using Lepton Runtime {}. Nothing was changed (--dry-run).".format(
                result["name"], result["account"], runtime_name)
        lines = ["Added \"{}\" to Steam for {}, using Lepton Runtime {}.".format(
            result["name"], result["account"], runtime_name)]
        if result["kind"] == "library":
            lines.append("It shares its data with 'leptron run {}'.".format(result["package"]))
            if result["reused_compatdata"]:
                lines.append("Steam kept data from an earlier shortcut with this name; the app uses its own App Profile.")
        else:
            lines.append("It keeps its data in Steam (it is not in the Android Library). Keep {} where it is: the "
                         "shortcut points to it.".format(result["target"]))
        lines += artwork_lines(result.get("artwork"))
        lines.append("Start Steam; it is under Non-Steam games.")
        return "\n".join(lines)
    if command == "remove":
        if result["state"] == "unchanged":
            return "{} has no Steam shortcut.".format(result["package"])
        verb = "Would remove" if result["state"] == "planned" else "Removed"
        lines = ["{} \"{}\" (Steam account ID {})".format(verb, row["name"], row["user"])
                 for row in result["removed"]] + ["Its data is kept."]
        art = result.get("artwork") or {}
        if art.get("removed"):
            lines.append("Removed the artwork Leptron added ({} files).".format(len(art["removed"])))
        for path in art.get("kept") or []:
            lines.append("Kept artwork that Leptron did not make: {}".format(path))
        if art.get("error"):
            lines.append(art["error"])
        return "\n".join(lines)
    if command == "artwork":
        if not result["shortcuts"]:
            return result.get("message") or "Nothing to do."
        lines = []
        for row in result["shortcuts"]:
            writes = [kind for kind in ARTWORK_KINDS if kind in row["writes"]]
            if writes:
                verb = "Would add" if result["state"] == "planned" else "Added"
                lines.append("{} artwork for \"{}\" (Steam account ID {}): {}.".format(
                    verb, row["name"], row["user"], ", ".join(writes)))
            else:
                lines.append("The artwork of \"{}\" (Steam account ID {}) is up to date.".format(
                    row["name"], row["user"]))
            for path in row["kept"]:
                lines.append("  Kept artwork that Leptron did not make: {}".format(path))
        if result.get("artwork_error"):
            lines.append(result["artwork_error"])
        if result["state"] == "planned":
            lines.append("Nothing was changed (--dry-run).")
        elif result["state"] == "changed":
            lines.append("Start Steam to see it.")
        return "\n".join(lines)
    if command == "update":
        if not result["shortcuts"]:
            return result.get("message") or "Its Steam shortcuts already use Lepton Runtime {}.".format(
                result["runtime_version"] or result["runtime"])
        verb = "Would point" if result["state"] == "planned" else "Pointed"
        lines = ["{} \"{}\" (Steam account ID {}) at Lepton Runtime {} (was {}).".format(
            verb, row["name"], row["user"], result["runtime_version"] or result["runtime"], runtime_text(row))
            for row in result["shortcuts"]]
        if result["state"] != "planned":
            lines.append("Its AppID, artwork and data are unchanged.")
        return "\n".join(lines)
    kinds = {"library": "Library app", "external": "APK file", "google-play": "Google Play"}
    rows = [("Shortcut", "Package ID", "Kind", "Steam account", "Lepton Runtime")]
    stale = []
    for row in result["shortcuts"]:
        rows.append((row["name"], row["package"] or row["target"], kinds.get(row["kind"], row["kind"]),
                     row["account"] or row["user"], runtime_text(row)))
        if not row["runtime_installed"]:
            stale.append(row)
    lines = ui.columns(rows) if len(rows) > 1 else ["No Steam shortcuts use a Lepton Runtime."]
    if any(row["kind"] == "google-play" for row in result["shortcuts"]):
        lines += ["", "\"{}\" no longer starts: add the Play Store APK to the Library instead. Remove the old "
                  "shortcut with 'leptron steam remove --google-play' (Steam closed); its data is kept until "
                  "'leptron profile remove-google-play'.".format(
                      next(row["name"] for row in result["shortcuts"] if row["kind"] == "google-play"))]
        stale = [row for row in stale if row["kind"] != "google-play"]
    if stale:
        lines.append("")
        for row in stale:
            which = row["package"] if row["kind"] == "library" else row["target"]
            lines.append("\"{}\" will not start: its Lepton Runtime is not installed. Fix it with 'leptron steam "
                         "update {}' (Steam closed).".format(row["name"], which))
    if not result["complete"]:
        lines.append("Some Steam accounts' shortcuts could not be read.")
    return "\n".join(lines)


def cmd_transaction(args):
    if getattr(args, "app_action", None) == "now":
        return cmd_application(args)
    from leptron import apk, application, catalogue, library, transactions
    from leptron import library_format as fmt
    action = args.transaction
    try:
        if action in ("install", "update") and not getattr(args, "app_action", None):
            result = transactions.import_package(args, update=action == "update")
        elif action == "refresh":
            result = transactions.refresh(args)
        elif action == "repair":
            result = application.maintain(args, "repair") if args.app else transactions.repair(args)
        else:
            if action == "update" and (args.obb or args.accept_unverified):
                raise transactions.Refusal("invalid-options", "OBB and signature options apply only when staging an input file.")
            args.app = args.file if action == "update" else args.app
            action = getattr(args, "app_action", None) or action
            result = application.maintain(args, "restore") if action == "restore" else transactions.act_on_app(args, action)
    except application.RuntimeFailure as exc:
        return finish(args, exc.outcome, None)
    except apk.SignatureVerificationError as exc:
        return local_failure(args, "Package signature verification failed", "signature-failed", exc,
                             data={"signature_verification": "failed"})
    except apk.ExtractorUnavailable as exc:
        return local_failure(args, "APK metadata reader unavailable", "apk-extractor", exc, error=True)
    except catalogue.CatalogueError as exc:
        return local_failure(args, "Android Library operation refused", exc.reason, exc, data=exc.details)
    except fmt.Interrupted:
        return local_failure(args, "Android Library transaction interrupted", "repair-required",
                             "Review the interrupted entry with 'leptron library repair APP --dry-run'.")
    except (library.LibraryError, settings.SettingsError, OSError, ValueError) as exc:
        return local_failure(args, "Android Library operation refused", "library-transaction", exc)
    refused = {"failed", "damaged", "repair-required", "runtime-safety-deferred", "plan-changed",
               "library-disconnected", "library-replaced", "library-busy", "library-changed", "invalid-library"}
    incomplete = any(row["state"] in refused for row in result.get("apps", ()))
    emit(dict(result, status="partial" if incomplete else "ok", source="leptron"), args.json, transaction_text(result, args))
    return EXIT_REFUSED if incomplete else EXIT_OK


def transaction_text(result, args=None):
    from leptron.catalogue import safe_text
    from leptron.transactions import STATE_TEXT
    lines = []
    for row in result.get("apps", [result]):
        line = "{}: {}".format(row["package"], STATE_TEXT.get(row["state"], row["state"]))
        if row.get("signature_verification") == "unverified" and row["state"] in ("stored", "staged"):
            line += " (signature not checked)"
        lines.append(line)
        if row.get("message"):
            lines.append("  " + safe_text(row["message"]))
        for field, change in row.get("changes", {}).items():
            lines.append("  {}: {} -> {}".format(field.replace("_", " "), safe_text(change["from"]),
                                                 safe_text(change["to"])))
        if row.get("ambiguous_name"):
            change = row["ambiguous_name"]
            lines.append("  Possible name: {} -> {} (add --adopt-unresolved to use it)".format(
                safe_text(change["from"]), safe_text(change["to"])))
    if args is not None and getattr(args, "dry_run", False):
        lines.append("Nothing was changed (--dry-run).")
    elif result.get("state") == "stored" and args is not None and args.command == "install":
        lines.append("Start it with 'leptron run {0}', or add it to Steam with 'leptron steam add {0}'.".format(
            result["package"]))
    return "\n".join(lines)


def add_transaction_options(parser, action):
    parser.add_argument("--dry-run", action="store_true", help="show the plan without writing Library files")
    parser.add_argument("--yes", action="store_true", help="confirm the planned change")
    parser.add_argument("--expect", metavar="PLAN", help="refuse a plan different from the previously reviewed one")
    add_json(parser)
    parser.set_defaults(handler=cmd_transaction, transaction=action)


CONFIRMABLE = {("menu",), ("uninstall",), ("reset",), ("profile", "copy"), ("profile", "restore"), ("profile", "delete-backup"),
               ("profile", "migrate"), ("profile", "backup"), ("profile", "remove"), ("profile", "adopt"),
               ("profile", "clean"), ("profile", "remove-google-play"), ("library", "empty"), ("library", "remove"), ("runtime", "remove"),
               ("storage",)}


def topic(args):
    sub = {"profile": "profile_command", "library": "library_command", "runtime": "runtime_command"}.get(args.command)
    return (args.command, getattr(args, sub)) if sub else (args.command,)


def digest_of(result):
    if isinstance(result.get("digest"), str):
        return result["digest"]
    plan = result.get("plan")
    if isinstance(plan, str):
        return plan
    if isinstance(plan, dict) and isinstance(plan.get("digest"), str):
        return plan["digest"]
    return None


def summary_lines(result):
    if result.get("summary"):
        summary = result["summary"]
        return summary.splitlines() if isinstance(summary, str) else list(summary)
    plan = result.get("plan")
    if isinstance(plan, dict) and isinstance(plan.get("actions"), list):
        # A Runtime reset plan: what is deleted, and what is kept.
        lines = ["Delete permanently ({}):".format(ui.size(plan.get("bytes")))]
        for item in plan["actions"]:
            if item.get("type") == "delete":
                lines.append("  {}{}".format(item.get("label") or item.get("path"),
                                             " ({})".format(ui.size(item["bytes"])) if item.get("bytes") else ""))
        for item in plan.get("kept") or []:
            lines.append("  Kept: {} ({})".format(item.get("path"), item.get("reason")))
        return lines
    if isinstance(plan, dict):
        return ui.render(plan)
    return ui.render({key: value for key, value in result.items() if key not in ("state", "plan")} or result)


def run_confirmed(args, operation):
    """Preview, ask (or take --yes), then apply exactly what was previewed
    (decisions D1 and 2e.7 §3.2). --yes --expect DIGEST still works."""
    from leptron import application
    if getattr(args, "dry_run", False) or (getattr(args, "yes", False) and getattr(args, "expect", None)):
        return operation()
    wanted = getattr(args, "yes", False)
    args.yes, args.expect = False, None
    try:
        preview = operation()
    except application.RuntimeFailure as exc:
        if exc.outcome.get("status") != "confirmation-required" or not isinstance(exc.outcome.get("result"), dict):
            raise
        preview = dict(exc.outcome["result"], status="ok", state="planned")
    digest = digest_of(preview)
    plan = preview.get("plan")
    blocked = isinstance(plan, dict) and plan.get("blockers")
    if digest is None or blocked or preview.get("state") == "unchanged" or preview.get("entries") == []:
        return preview
    if not wanted:
        if not ui.interactive(args):
            return dict(preview, state="planned", confirm="Nothing was changed. Run the command again with --yes "
                        "to do this.")
        ui.say("\n".join(summary_lines(preview)))
        if not ui.ask("Continue?"):
            return dict(preview, state="cancelled")
    args.yes, args.expect = True, digest
    return operation()


def application_text(args, result):
    """Readable text for an application command's result."""
    state = result.get("state")
    if state == "planned" and result.get("confirm"):
        return "\n".join(summary_lines(result) + [result["confirm"]])
    if state == "cancelled":
        return "Nothing was changed."
    if getattr(args, "dry_run", False) and digest_of(result):
        return "\n".join(summary_lines(result) + ["Nothing was changed (--dry-run)."])
    command = args.command
    if command == "menu" or command == "profile" and args.profile_command == "remove-google-play":
        return "\n".join(result["summary"])
    if command == "runtime" and args.runtime_command == "use":
        chosen = result.get("preferred_runtime")
        if not chosen:
            return "{} has no preferred Lepton Runtime now: Leptron asks when it starts.".format(result["package"])
        lines = ["{} will use Lepton Runtime {}.".format(result.get("name") or result["package"],
                                                         result.get("runtime_name") or chosen.get("tool_id"))]
        if result.get("shortcuts_updated"):
            lines.append("Its Steam shortcuts use it too.")
        elif result.get("shortcuts_message"):
            lines.append("Its Steam shortcuts were not changed: " + result["shortcuts_message"])
        elif result.get("stale_shortcuts"):
            lines.append("Its Steam shortcuts still use another Lepton Runtime. Point them at this one with "
                         "'leptron steam update {}' (Steam closed).".format(result["package"]))
        return "\n".join(lines)
    if command == "uninstall":
        name = result.get("package")
        text = ("{} is uninstalled and its data deleted.".format(name) if args.delete_data else
                "{} is uninstalled. Its data was kept: it comes back if you install the app again.".format(name))
        if result.get("menu_entries"):
            text += "\nRemoved its desktop menu entries."
        if result.get("steam_shortcuts"):
            text += ("\nIts Steam shortcuts are still in Steam. Remove them with 'leptron steam remove {}' while "
                     "Steam is closed.".format(name))
        return text
    if command == "reset":
        if state == "unchanged":
            return "\n".join(result.get("summary") or ["Nothing to reset."])
        return "{}'s data was deleted. It starts afresh next time.".format(result.get("package") or args.app)
    if command == "profile" and args.profile_command == "remove":
        if state == "unchanged":
            return "\n".join(result["summary"])
        if args.kind:
            return f"Deleted {args.kind} profile data for {result['package']}."
        profile = result.get("profile")
        return "Deleted {}.".format(profile["path"] if isinstance(profile, dict) else args.app)
    if command == "profile" and args.profile_command == "list":
        return profile_list_text(result)
    if command == "profile" and args.profile_command == "google-id":
        if not result.get("device_id"):
            return "No Google device ID yet: start the sign-in and wait for Android to open the Play Store."
        return ("Google device ID: {}\nIf Google says this device is not certified, register this ID at "
                "https://www.google.com/android/uncertified".format(result["device_id"]))
    if command == "profile" and args.profile_command == "backups":
        return backup_list_text(result)
    if command == "config":
        return config_text(result)
    if command == "stop":
        stopped = result.get("stopped") or []
        return "Stopped {}.".format(", ".join(stopped)) if stopped else "Nothing was running."
    if command == "session" and args.session_command == "list":
        rows = [("Session", "State", "App Profile")] + [
            (str(row.get("name") or row.get("id")), str(row.get("state") or "?"), str(row.get("data") or "-"))
            for row in result.get("sessions", [])]
        return "\n".join(ui.columns(rows)) if len(rows) > 1 else "No Lepton sessions."
    if command == "storage" and not (args.previous or args.base):
        return storage_text(result)
    lines = ui.render({key: value for key, value in result.items() if key not in ("state",)})
    if state == "applied":
        lines = ["Done."] + [line for line in lines if line.startswith(("Messages", "  - "))]
    return "\n".join(lines) or "Done."


def backup_list_text(result):
    import shutil
    from leptron.catalogue import safe_text

    kinds = {"manual backup": "Manual", "before migration": "Migration",
             "replaced by import": "Import", "replaced by restore": "Restore"}
    rows = [("Backup ID", "Kind", "Size", "Created (UTC)")]
    for item in result.get("backups", []):
        reason = safe_text(item.get("reason") or "-")
        stamp = safe_text(item.get("time") or "-")[:16].replace("T", " ")
        size = item.get("size")
        display = "?" if size is None else "<1 MB" if 0 < size < 1000000 else ui.size(size)
        rows.append((safe_text(item.get("id") or "-"), kinds.get(reason, reason), display, stamp))
    if len(rows) == 1:
        return "No App Profile backups."
    # The ID already includes the timestamp. On narrow terminals drop the
    # duplicate date before sacrificing a single character of a copyable ID.
    if sys.stdout.isatty():
        width = shutil.get_terminal_size((100, 24)).columns
        if sum(max(map(len, column)) for column in zip(*rows)) + 9 > width:
            rows = [row[:3] for row in rows]
    lines = ui.columns(rows, whole=(0, 2))
    lines += ["", "Restore a backup with 'leptron profile restore BACKUP_ID'. "
                  "Delete one with 'leptron profile delete-backup BACKUP_ID'."]
    return "\n".join(lines)


def profile_list_text(result):
    rows = [("Package ID", "Kind", "State", "Size", "Folder")]
    for item in result.get("profiles", []):
        rows.append((item.get("package") or "?", item.get("kind") or "?",
                     str(item.get("state") or ("present" if item.get("exists", True) else "gone")),
                     ui.size(item["size"]) if item.get("size") else "-", item.get("profile") or item.get("path") or "?"))
    lines = ui.columns(rows) if len(rows) > 1 else ["No App Profiles."]
    if any(item.get("kind") == "canonical" for item in result["profiles"]):
        lines += ["", "Delete an entire App Profile with 'leptron profile remove APP canonical'."]
    if result.get("other_searched") is False:
        lines += ["", "Search for data older launches left elsewhere with 'leptron profile list --other'."]
    if any(item.get("kind") == "other" for item in result.get("profiles", [])):
        lines += ["", "Use 'leptron profile remove APP other' for all other data or 'leptron profile remove FOLDER' for one folder."]
    return "\n".join(lines)


def config_text(result):
    shares = (result.get("shared_folders") or {}).get("custom") or []
    if "defaults" in result:
        return "Suggested shared folders: " + ", ".join(result["defaults"])
    lines = ["{}: {} shared folder{}".format(result.get("package"), len(shares) or "no",
                                             "" if len(shares) == 1 else "s")]
    for share in shares:
        lines.append("  {} -> {} ({})".format(share["name"], share["path"],
                                             "read-only" if share.get("read_only", True) else "writable"))
    defaults = (result.get("shared_folders") or {}).get("defaults") or []
    if defaults:
        lines.append("Standard folders: " + ", ".join(
            "{} ({})".format(name, "writable" if mode == "rw" else "read-only")
            for name, _, mode in (item.partition(":") for item in defaults)))
    if "media_shared" in result:
        lines.append("Media folders (Music, Pictures, Videos): {}".format(
            "shared read-only" if result["media_shared"] else "not shared"))
    for key, name in (("video_hwaccel", "Hardware video decoding"), ("gamepad_hotplug", "Controller hotplug")):
        if key in result:
            lines.append("{} (experimental): {}{}".format(
                name, "on" if result[key] else "off",
                ", the Runtime's default" if result[key] and key in result["default_switches"] else ""))
    chosen = result.get("preferred_runtime")
    if isinstance(chosen, dict):
        lines.append("Lepton Runtime: {}".format(chosen.get("tool_id") or chosen.get("path")))
    return "\n".join(lines)


def storage_text(result):
    totals = {}
    for item in result.get("items", []):
        totals[item["kind"]] = totals.get(item["kind"], 0) + (item.get("bytes") or 0)
    names = {"apk": "Stored APKs", "obb": "OBB files", "profile": "App Profiles", "base": "Android Bases",
             "backup": "Backups", "candidate": "Staged updates", "previous": "Previous APKs",
             "runtime": "Lepton Runtimes", "previous-runtime": "Previous Runtime copies",
             "library-metadata": "Library records"}
    rows = [("What", "Size")] + [(names.get(kind, kind), ui.size(size)) for kind, size in sorted(totals.items())]
    lines = ["Android Library: {}".format(result.get("library"))] + ui.columns(rows)
    lines.append("Total: {}".format(ui.size(result.get("allocated_bytes"))))
    free = (result.get("filesystem") or {}).get("free")
    if free is not None:
        lines.append("Free space: {}".format(ui.size(free)))
    return "\n".join(lines)


def cmd_application(args):
    from leptron import application, catalogue, settings
    try:
        if args.command in ("run", "update"):
            return application.launch(args, apply=args.command == "update")
        if topic(args) in CONFIRMABLE:
            result = run_confirmed(args, lambda: application_operation(args))
        else:
            result = application_operation(args)
    except application.RuntimeFailure as exc:
        return finish(args, exc.outcome, None)
    except catalogue.CatalogueError as exc:
        return local_failure(args, "Library operation refused", exc.reason, exc, data=exc.details)
    except (settings.SettingsError, ValueError, OSError) as exc:
        return local_failure(args, "Library operation failed", "library-app", exc)
    emit(dict(result, status="ok", source="leptron"), args.json, application_text(args, result))
    return EXIT_OK


def application_operation(args):
    from leptron import application, catalogue
    if args.command == "menu":
        return application.desktop_menu(args)
    if args.command == "runtime":
        result = application.remove_runtime(args) if args.runtime_command == "remove" else application.set_runtime(args)
    elif args.command == "config":
        result = application.sharing(args)
    elif args.command == "storage":
        from leptron import storage
        if args.previous or args.base:
            if args.storage_command != "free":
                raise catalogue.CatalogueError("invalid-options", "Use 'storage free' to preview a selected item.")
            result = application.free_previous(args) if args.previous else application.free_base(args)
        else:
            result = storage.report(args.storage_command == "free")
    elif args.command == "library":
        result = (application.remove_library(args) if args.library_command == "remove"
                  else application.batch_cleanup(args, "uninstall"))
    elif args.command == "profile" and args.profile_command == "clean":
        result = application.batch_cleanup(args, "remove")
    elif args.command == "profile" and args.profile_command == "remove-google-play":
        result = application.remove_google_play(args)
    elif args.command == "uninstall":
        result = application.uninstall(args)
    elif args.command == "profile" and args.profile_command == "remove":
        result = application.remove_profile(args)
    elif args.command == "reset" and args.all:
        result = application.reset_all(args)
    elif args.command == "profile" and (
            args.profile_command == "adopt" or args.profile_command == "restore" and args.target_app):
        result = application.retention(args)
    elif args.command in ("profile", "reset"):
        result = application.profiles(args)
        if args.command == "profile" and args.profile_command == "list" and not args.details:
            result = application.with_other_data(args, result) if args.other else dict(result, other_searched=False)
    else:
        result = application.sessions(args)
    return result


def cmd_help(args):
    parser = args.parsers.get(tuple(args.topic))
    if parser is None:
        sys.stderr.write("leptron: no help for '{}'. Run 'leptron help'.\n".format(" ".join(args.topic)))
        return EXIT_USAGE
    parser.print_help()
    return EXIT_OK


# ---------------------------------------------------------------- parser

def build_parser():
    parsers = {}
    parser = Parser(prog="leptron", description=DESCRIPTION,
                    formatter_class=argparse.RawDescriptionHelpFormatter)
    parsers[()] = parser
    parser.add_argument("--version", action="store_true", help="print Leptron's version and exit")
    parser.add_argument("--json", action="store_true", help="print the result as one JSON object")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND", parser_class=Parser)

    status = commands.add_parser("status", help="show Leptron's installation, command and folders")
    add_json(status)
    status.set_defaults(handler=cmd_status)
    parsers[("status",)] = status

    own = commands.add_parser("self", help="inspect Leptron and check its published releases")
    parsers[("self",)] = own
    own_commands = own.add_subparsers(dest="self_command", metavar="COMMAND", parser_class=Parser, required=True)
    for name, help_text in (("status", "show the local Leptron installation without contacting GitHub"),
                            ("available", "list published Leptron releases from GitHub"),
                            ("check", "compare this Leptron with releases on GitHub")):
        sub = own_commands.add_parser(name, help=help_text, description=help_text)
        if name != "status":
            sub.add_argument("--prereleases", action="store_true", help="also include prereleases")
        add_json(sub)
        sub.set_defaults(handler=cmd_self)
        parsers[("self", name)] = sub

    sub = own_commands.add_parser("restore-command", help="put the leptron command in ~/.local/bin back if it is missing",
                                  description="Link ~/.local/bin/leptron to the installed Leptron again if nothing is "
                                              "there. Anything already there is left as it is.")
    add_json(sub)
    sub.set_defaults(handler=cmd_self_restore_command)
    parsers[("self", "restore-command")] = sub

    for name, help_text in (("update", "review or install a newer authenticated Leptron release"),
                            ("rollback", "review or switch to the previous local Leptron installation")):
        sub = own_commands.add_parser(name, help=help_text, description=help_text, allow_abbrev=False)
        if name == "update":
            sub.add_argument("requested_version", nargs="?", metavar="VERSION", help="exact version (default: newest eligible)")
            sub.add_argument("--prereleases", action="store_true", help="also include prereleases")
        confirm = sub.add_mutually_exclusive_group()
        confirm.add_argument("--dry-run", action="store_true", help="verify and show the plan without activation")
        confirm.add_argument("--yes", action="store_true", help="apply the plan identified by --expect")
        sub.add_argument("--expect", metavar="DIGEST", help="digest from an identical --dry-run request")
        add_json(sub)
        sub.set_defaults(handler=cmd_self_change)
        parsers[("self", name)] = sub

    rt = commands.add_parser("runtime", help="find, check and install Lepton Runtimes")
    parsers[("runtime",)] = rt
    rt_commands = rt.add_subparsers(dest="runtime_command", metavar="COMMAND", parser_class=Parser)
    rt_commands.required = True
    listing = rt_commands.add_parser("list", help="list the Lepton Runtimes Leptron finds",
                                     description="List the Lepton Runtimes Leptron finds.")
    listing.add_argument("--all", action="store_true", help="also list older Runtimes and those needing attention")
    listing.add_argument("--for", dest="app", metavar="APP", help="check each Runtime against this App Profile")
    add_json(listing)
    listing.set_defaults(handler=cmd_runtime)
    parsers[("runtime", "list")] = listing
    available = rt_commands.add_parser("available", help="list the published Lepton Runtime releases",
                                       description="List the published Lepton Runtime releases, newest first. "
                                       "This reads GitHub's release list; it downloads nothing.")
    available.add_argument("--prereleases", action="store_true", help="also list prereleases")
    add_json(available)
    available.set_defaults(handler=cmd_runtime)
    parsers[("runtime", "available")] = available
    installing = rt_commands.add_parser(
        "install", help="install a Lepton Runtime from a release or a bundle file",
        description="Install a Lepton Runtime beside the ones already installed, from a published release "
        "(VERSION, or --tv for Android TV) or a bundle file (NAME.tar.gz with its .install.sh and .sha256 beside it). The bundle is "
        "verified, then installed by its own installer.")
    installing.add_argument("source", metavar="VERSION|FILE", nargs="?",
                            help="0.5.1, tv-0.5.1 for Android TV, or a bundle file")
    installing.add_argument("--tv", action="store_true",
                            help="an Android TV version: VERSION, or the newest without one")
    installing.add_argument("--prepare", action="store_true", help="download and verify a signed version for confirmation")
    installing.add_argument("--expect", metavar="DIGEST", help="install only the signed release and layout reviewed")
    updating = rt_commands.add_parser(
        "update", help="install the newest release beside an installed Lepton Runtime",
        description="Install the newest published release newer than R (default: the newest installed Lepton "
        "Runtime, a standard one if there is one) beside it. An Android TV Runtime gets Android TV releases. R stays installed, and apps keep the Lepton Runtime they use.")
    updating.add_argument("runtime", metavar="R", nargs="?",
                          help="the Runtime: its version, name, Steam tool ID or folder")
    for sub, name in ((installing, "install"), (updating, "update")):
        where = sub.add_mutually_exclusive_group()
        where.add_argument("--steam", dest="place", action="store_const", const="steam",
                           help="into Steam's compatibility tools folder (default when Steam is found)")
        where.add_argument("--standalone", dest="place", action="store_const", const="standalone",
                           help="into Lepton's standalone folder")
        if name == "install":
            sub.add_argument("--reinstall", action="store_true",
                             help="replace the installed copy of this same Lepton Runtime (its settings are kept)")
        sub.add_argument("--yes", action="store_true", help="do not ask before reinstalling")
        sub.add_argument("--accept-unsigned", action="store_true",
                         help="install an unsigned bundle without asking (never an invalid signature)")
        sub.add_argument("--dry-run", action="store_true", help="show what would be done; change nothing")
        add_json(sub)
        sub.set_defaults(handler=cmd_runtime)
        parsers[("runtime", name)] = sub
    using = rt_commands.add_parser(
        "use", help="show or choose the Lepton Runtime for new apps",
        description="Without arguments, show the Lepton Runtime new apps use. With R --new-apps, choose it; "
        "with --default --new-apps, ask each time. Apps you already have keep theirs.")
    using.add_argument("runtime", metavar="R", nargs="?",
                       help="the Runtime: its version, name, Steam tool ID or folder")
    using.add_argument("--new-apps", action="store_true", help="the choice is for apps added from now on")
    using.add_argument("--app", metavar="APP", help="set the preferred Runtime for a Library app")
    using.add_argument("--default", action="store_true", help="no fixed choice: ask each time")
    add_json(using)
    using.set_defaults(handler=cmd_runtime)
    parsers[("runtime", "use")] = using
    removing = rt_commands.add_parser("remove", help="preview or remove a checked Runtime")
    removing.add_argument("runtimes", metavar="R", nargs="+")
    removing.add_argument("--switch-to", metavar="R",
                          help="move apps and Steam shortcuts that use it to R first (needs Steam closed); "
                               "otherwise they are left for you to change")
    add_transaction_options(removing, "runtime-remove")
    removing.set_defaults(handler=cmd_runtime)
    parsers[("runtime", "remove")] = removing
    for name, text in (("info", "show a Lepton Runtime's version, Android System and ARM64 Translator"),
                       ("check", "check that a Lepton Runtime is complete and unchanged (never repairs)")):
        sub = rt_commands.add_parser(name, help=text, description=text[0].upper() + text[1:] + ".")
        sub.add_argument("runtime", metavar="R",
                         help="the Runtime: its version, name, Steam tool ID or folder")
        sub.add_argument("--timeout", type=float, help="seconds to wait for the Runtime")
        if name == "info":
            sub.add_argument("--verbose", action="store_true",
                             help="also show the Steam tool ID, folder, image and base")
        add_json(sub)
        sub.set_defaults(handler=cmd_runtime)
        parsers[("runtime", name)] = sub

    lib = commands.add_parser("library", help="show or select the Android Library")
    add_json(lib)
    lib.set_defaults(handler=cmd_library)
    parsers[("library",)] = lib
    lib_commands = lib.add_subparsers(dest="library_command", metavar="COMMAND", parser_class=Parser)
    for name, help_text in (
        ("create", "create and select a Library in an empty directory"),
        ("use", "select an existing Android Library"),
        ("disconnect", "clear Leptron's Library selection and keep the Library files"),
    ):
        command = lib_commands.add_parser(name, help=help_text)
        if name == "create":
            command.add_argument("path", nargs="?", help="default: ~/Android_Library")
        if name == "use":
            command.add_argument("path")
        add_json(command)
        command.set_defaults(handler=cmd_library)
        parsers[("library", name)] = command

    repair = lib_commands.add_parser("repair", help="resume a checked, interrupted Library file transaction")
    repair.add_argument("app", metavar="APP", nargs="?")
    repair.add_argument("--runtime", metavar="R")
    add_transaction_options(repair, "repair")
    parsers[("library", "repair")] = repair
    refresh = lib_commands.add_parser("refresh-metadata", help="refresh missing application and version display names")
    targets = refresh.add_mutually_exclusive_group(required=True)
    targets.add_argument("app", metavar="APP", nargs="?")
    targets.add_argument("--all", action="store_true", help="preview or refresh every eligible Library app")
    refresh.add_argument("--locale", metavar="TAG")
    refresh.add_argument("--adopt-unresolved", action="store_true", help="include unmarked names equal to their package ID")
    add_transaction_options(refresh, "refresh")
    parsers[("library", "refresh-metadata")] = refresh
    for name in ("empty", "remove"):
        sub = lib_commands.add_parser(name)
        sub.add_argument("--runtime", metavar="R")
        add_transaction_options(sub, name)
        sub.set_defaults(handler=cmd_application)
        parsers[("library", name)] = sub

    inspection = commands.add_parser("inspect", help="read metadata from an APK, APKM, XAPK or ZIP")
    inspection.add_argument("file", metavar="FILE")
    inspection.add_argument("--locale", metavar="TAG", help="prefer a language, for example fr-CA")
    add_json(inspection)
    inspection.set_defaults(handler=cmd_inspect)
    parsers[("inspect",)] = inspection

    apps = commands.add_parser("list", help="list applications stored in the selected Android Library")
    apps.add_argument("--long", action="store_true", help="show detailed records and check the stored APK digests")
    info = commands.add_parser("info", help="show one Library app, its stored APK and recorded Android installation")
    info.add_argument("app", metavar="APP", help="exact package ID or unambiguous application name")
    info.add_argument("--long", action="store_true", help="show the detailed records")
    for command, name in ((apps, "list"), (info, "info")):
        add_json(command)
        command.set_defaults(handler=cmd_catalogue)
        parsers[(name,)] = command

    for name, help_text in (("install", "add an APK, APKM, XAPK or ZIP to the Library"),
                            ("update", "stage an app update, cancel a candidate or restore a previous APK")):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("file", metavar="FILE" if name == "install" else "FILE|APP")
        command.add_argument("--obb", action="append", default=[], metavar="FILE")
        command.add_argument("--accept-unverified", action="store_true",
                             help="allow a manual import without host signing evidence where permitted")
        if name == "install":
            command.add_argument("--name", help="set an explicit Library catalogue name")
        else:
            variant = command.add_mutually_exclusive_group()
            variant.add_argument("--cancel", dest="app_action", action="store_const", const="cancel")
            variant.add_argument("--restore-apk", dest="app_action", action="store_const", const="restore")
            variant.add_argument("--now", dest="app_action", action="store_const", const="now")
            command.add_argument("--runtime", metavar="R", help="Runtime override for --now")
            variant.add_argument("--replace-same-version", action="store_true")
        add_transaction_options(command, name)
        parsers[(name,)] = command
    reinstall = commands.add_parser("reinstall", help="schedule installation of the stored APK, keeping User Data")
    reinstall.add_argument("app", metavar="APP")
    add_transaction_options(reinstall, "reinstall")
    parsers[("reinstall",)] = reinstall

    run = commands.add_parser("run", help="start a Library app with its canonical App Profile")
    run.add_argument("app", metavar="APP")
    run.add_argument("--runtime", metavar="R")
    run.add_argument("--expect", metavar="TOKEN", help="require the selection from runtime list --for")
    run.add_argument("--google-sign-in", action="store_true",
                     help="install the app, then open the Play Store to sign in to Google (Runtimes with Google apps)")
    stop = commands.add_parser("stop", help="stop a Lepton session gracefully")
    stop_by = stop.add_mutually_exclusive_group(required=True)
    stop_by.add_argument("app", nargs="?", metavar="APP")
    stop_by.add_argument("--all", action="store_true")
    stop.add_argument("--runtime", metavar="R")
    stop.add_argument("--expect", metavar="TOKEN", help="stop only the session from session list --library")
    sessions = commands.add_parser("session", help="inspect Lepton sessions")
    session_commands = sessions.add_subparsers(dest="session_command", required=True)
    session_list = session_commands.add_parser("list")
    session_list.add_argument("--library", action="store_true", help="active sessions in the selected Library")
    session_info = session_commands.add_parser("info")
    session_info.add_argument("session")
    for sub in (session_list, session_info):
        sub.add_argument("--runtime", metavar="R")
    config = commands.add_parser("config", help="inspect app settings or manage Shared Folders")
    config_commands = config.add_subparsers(dest="config_command", required=True)
    show = config_commands.add_parser("show")
    show.add_argument("app", metavar="APP")
    share = config_commands.add_parser("share")
    share.add_argument("app", metavar="APP", nargs="?")
    share.add_argument("name", metavar="NAME", nargs="?")
    share.add_argument("path", metavar="PATH", nargs="?")
    share.add_argument("--writable", action="store_true")
    share.add_argument("--defaults", action="store_true")
    unshare = config_commands.add_parser("unshare")
    unshare.add_argument("app", metavar="APP")
    unshare.add_argument("name", metavar="NAME")
    media = config_commands.add_parser("media", help="share Music, Pictures and Videos read-only, or stop")
    media.add_argument("app", metavar="APP")
    media.add_argument("state", choices=("on", "off"))
    video = config_commands.add_parser("video", help="hardware video decoding (experimental) on or off")
    video.add_argument("app", metavar="APP")
    video.add_argument("state", choices=("on", "off"))
    hotplug = config_commands.add_parser("hotplug", help="controller hotplug (experimental) on or off")
    hotplug.add_argument("app", metavar="APP")
    hotplug.add_argument("state", choices=("on", "off"))
    for sub, topic in ((run, ("run",)), (stop, ("stop",)), (session_list, ("session", "list")),
                       (session_info, ("session", "info")), (show, ("config", "show")),
                       (share, ("config", "share")), (unshare, ("config", "unshare")),
                       (media, ("config", "media")), (video, ("config", "video")),
                       (hotplug, ("config", "hotplug"))):
        add_json(sub)
        sub.set_defaults(handler=cmd_application)
        parsers[topic] = sub
    parsers[("session",)] = sessions
    parsers[("config",)] = config

    profile = commands.add_parser("profile", help="inspect and maintain Android App Profiles")
    actions = profile.add_subparsers(dest="profile_command", required=True)
    for action in ("list", "info", "google-id", "inspect", "reconstruct", "copy", "backups", "restore", "delete-backup",
                   "migrate", "repair", "backup", "reset", "remove", "adopt"):
        sub = actions.add_parser(action) if action != "reset" else commands.add_parser("reset", help="reset App Profile User Data")
        if action == "reset":
            sub.set_defaults(profile_command="reset")
            sub.add_argument("--all", action="store_true",
                             help="also delete the app's other data (old Steam or 'leptron run' data)")
        if action in ("restore", "delete-backup"):
            sub.add_argument("backup", metavar="BACKUP")
            if action == "restore":
                sub.add_argument("--app", dest="target_app", metavar="APP", help="restore a retained App Profile")
        elif action == "list":
            sub.add_argument("--kept", action="store_true")
            sub.add_argument("--details", action="store_true", help="include allocated bytes and backup inventory in JSON")
            sub.add_argument("--other", action="store_true",
                             help="also search for data older launches left outside the Library (slower)")
        elif action == "backups":
            sub.add_argument("app", metavar="APP", nargs="?")
        elif action != "list":
            sub.add_argument("app", metavar="PROFILE|APP" if action in ("info", "inspect", "reconstruct") else "APP")
        sub.add_argument("--runtime", metavar="R")
        if action == "remove":
            sub.add_argument("kind", nargs="?", choices=("canonical", "other"),
                             help="delete the entire App Profile or all other profiles for APP. Omit for a single path or retained package")
            sub.add_argument("--unverified", action="store_true",
                             help="with canonical: delete an App Profile no Runtime can confirm (for example from before v0.5.0)")
        if action in ("inspect", "reconstruct"):
            sub.add_argument("--source-runtime", action="append", default=[])
            sub.add_argument("--package")
        if action == "reconstruct":
            sub.add_argument("--backup")
            sub.add_argument("--undo", action="store_true")
            sub.add_argument("--accept-asserted", action="store_true")
        if action == "copy":
            sub.add_argument("--from", dest="source", required=True)
            sub.add_argument("--replace", action="store_true")
        if action == "migrate":
            sub.add_argument("--accept-unverified", action="store_true")
            sub.add_argument("--link-downloads", action="store_true",
                             help="share the game's downloaded data (Android/data/PACKAGE) with the backup instead "
                                  "of copying it. Saves space, but saves kept there are not protected")
        if action in ("reconstruct", "copy", "restore", "delete-backup", "migrate", "repair", "backup", "reset",
                      "remove", "adopt"):
            sub.add_argument("--yes", action="store_true")
        if action in ("copy", "restore", "delete-backup", "migrate", "backup", "reset", "remove", "adopt"):
            sub.add_argument("--expect", metavar="DIGEST")
        add_json(sub)
        sub.set_defaults(handler=cmd_application)
        parsers[("profile", action) if action != "reset" else ("reset",)] = sub
    parsers[("profile",)] = profile
    clean = actions.add_parser("clean", help="preview or remove retained profiles with no Library app")
    clean.add_argument("--runtime", metavar="R")
    add_transaction_options(clean, "profile-clean")
    clean.set_defaults(handler=cmd_application)
    parsers[("profile", "clean")] = clean
    old_play = actions.add_parser("remove-google-play",
                                  help="preview or delete the old Google Play (Lepton) shortcut's shared data")
    old_play.add_argument("--runtime", metavar="R")
    add_transaction_options(old_play, "remove-google-play")
    old_play.set_defaults(handler=cmd_application)
    parsers[("profile", "remove-google-play")] = old_play
    uninstall = commands.add_parser("uninstall", help="remove a Library application, keeping its User Data by default")
    uninstall.add_argument("app", metavar="APP")
    data_policy = uninstall.add_mutually_exclusive_group()
    data_policy.add_argument("--keep-data", action="store_true")
    data_policy.add_argument("--delete-data", action="store_true")
    uninstall.add_argument("--runtime", metavar="R")
    add_transaction_options(uninstall, "uninstall")
    uninstall.set_defaults(handler=cmd_application)
    parsers[("uninstall",)] = uninstall
    storage = commands.add_parser("storage", help="report allocated Library and Runtime storage")
    storage.add_argument("storage_command", nargs="?", choices=("free",))
    cleanup = storage.add_mutually_exclusive_group()
    cleanup.add_argument("--previous", metavar="PATH")
    cleanup.add_argument("--base", metavar="BASE_ID")
    storage.add_argument("--runtime", metavar="R")
    storage.add_argument("--dry-run", action="store_true")
    storage.add_argument("--yes", action="store_true")
    storage.add_argument("--expect", metavar="DIGEST")
    add_json(storage)
    storage.set_defaults(handler=cmd_application)
    parsers[("storage",)] = storage

    menu = commands.add_parser("menu", help="manage desktop menu entries for Library apps")
    parsers[("menu",)] = menu
    menu_commands = menu.add_subparsers(dest="menu_command", required=True, metavar="COMMAND", parser_class=Parser)
    for action, description in (("add", "add, refresh or adopt an app's desktop entry"),
                                ("remove", "remove an app's desktop entries"),
                                ("list", "show desktop entries in the selected Library"),
                                ("adopt", "convert legacy desktop entries in the selected Library")):
        sub = menu_commands.add_parser(action, help=description)
        if action == "adopt":
            sub.add_argument("--all", action="store_true", required=True)
        elif action == "list":
            sub.add_argument("app", metavar="APP", nargs="?")
        else:
            sub.add_argument("app", metavar="APP")
        if action == "list":
            add_json(sub)
        else:
            add_transaction_options(sub, action)
        sub.set_defaults(handler=cmd_application)
        parsers[("menu", action)] = sub

    steam_group = commands.add_parser("steam", help="add, update, remove and list Steam shortcuts")
    parsers[("steam",)] = steam_group
    steam_commands = steam_group.add_subparsers(dest="steam_command", metavar="COMMAND", parser_class=Parser)
    steam_commands.required = True
    adding = steam_commands.add_parser(
        "add", help="add a Steam shortcut for a Library app or an APK file (Steam must be closed)")
    adding.add_argument("app", metavar="APP|FILE", nargs="?")
    adding.add_argument("--name", help="the name shown in Steam (default: the app's name)")
    adding.add_argument("--runtime", metavar="R", help="the Lepton Runtime (default: the app's own)")
    adding.add_argument("--steam-account", metavar="ACCOUNT", help="Steam account ID or name, when there are several")
    adding.add_argument("--no-artwork", action="store_true", help="do not add generated artwork")
    adding.add_argument("--artwork", metavar="KIND=FILE", action="append",
                        help="use your own image: portrait, horizontal, hero, logo or icon (repeatable)")
    adding.add_argument("--dry-run", action="store_true", help="check everything; change nothing")
    adding.add_argument("--expect", metavar="DIGEST", help="require the reviewed Library shortcut and Runtime")
    art = steam_commands.add_parser(
        "artwork", help="add or renew an app's Steam artwork, e.g. after an update (Steam must be closed)")
    art.add_argument("app", metavar="APP|FILE", nargs="?")
    art.add_argument("--refresh", action="store_true", help="render the generated artwork again")
    art.add_argument("--artwork", metavar="KIND=FILE", action="append",
                     help="use your own image: portrait, horizontal, hero, logo or icon (repeatable)")
    art.add_argument("--dry-run", action="store_true", help="show what would change")
    updating_steam = steam_commands.add_parser(
        "update", help="point an app's Steam shortcuts at its Lepton Runtime (Steam must be closed)")
    updating_steam.add_argument("app", metavar="APP|FILE", nargs="?")
    updating_steam.add_argument("--runtime", metavar="R", help="this Lepton Runtime instead of the app's own")
    updating_steam.add_argument("--dry-run", action="store_true", help="show what would change")
    removing_steam = steam_commands.add_parser("remove", help="remove an app's Steam shortcuts (Steam must be closed)")
    removing_steam.add_argument("app", metavar="APP|FILE", nargs="?")
    removing_steam.add_argument("--google-play", action="store_true",
                                help="the old Google Play (Lepton) shortcut earlier versions added")
    removing_steam.add_argument("--dry-run", action="store_true", help="show what would be removed")
    removing_steam.add_argument("--expect", metavar="DIGEST", help="require the reviewed Library shortcuts")
    listing_steam = steam_commands.add_parser("list", help="list the Steam shortcuts that use a Lepton Runtime")
    listing_steam.add_argument("app", metavar="APP|FILE", nargs="?")
    listing_steam.add_argument("--google-play", action="store_true",
                               help="only the old Google Play (Lepton) shortcut")
    for name, sub in (("add", adding), ("update", updating_steam), ("remove", removing_steam),
                      ("list", listing_steam), ("artwork", art)):
        add_json(sub)
        sub.set_defaults(handler=cmd_steam)
        parsers[("steam", name)] = sub

    version = commands.add_parser("version", help="print Leptron's version")
    add_json(version)
    version.set_defaults(handler=cmd_version)
    parsers[("version",)] = version

    completing = commands.add_parser("completion", help="print a shell completion script (bash, zsh or fish)",
                                     description="Print a completion script. Leptron's installer installs these "
                                                 "for you; to load one by hand: source <(leptron completion bash)")
    completing.add_argument("shell", choices=completion.SHELLS)
    completing.set_defaults(handler=cmd_completion)
    parsers[("completion",)] = completing

    helper = commands.add_parser("help", help="show help for a command")
    helper.add_argument("topic", nargs="*", metavar="COMMAND")
    helper.set_defaults(handler=cmd_help, parsers=parsers)
    parsers[("help",)] = helper
    return parser


# Old command names (2c.1 §4): not aliases. For one release each prints its
# replacement and exits 2.
OLD_NAMES = {
    "apply": "leptron update APP --now",
    "discard": "leptron update APP --cancel",
    "restore-apk": "leptron update APP --restore-apk",
    "recover": "leptron library repair APP",
    "add-to-steam": "leptron steam add APP",
    "remove-from-steam": "leptron steam remove APP",
    "shortcuts": "leptron steam list / leptron steam remove APP",
    "add-to-menu": "leptron menu add APP",
    "remove-from-menu": "leptron menu remove APP",
    "profiles": "leptron profile ... (for example leptron profile copy, leptron reset APP)",
    "migrate": "leptron profile migrate APP --runtime R",
    "retained": "leptron profile list --kept / leptron profile restore / leptron profile remove",
    "init": "leptron library create [PATH] / leptron library use PATH",
    "forget": "leptron library disconnect",
    "tools": "leptron runtime ...",
    "containers": "leptron session ... / leptron stop",
}


def old_name(words):
    """The replacement text when the command word is an old name, else None."""
    command = next((word for word in words if not word.startswith("-")), None)
    return OLD_NAMES.get(command) and (command, OLD_NAMES[command])


def cmd_completion(args):
    sys.stdout.write(completion.script(args.shell))
    return EXIT_OK


def main(argv=None):
    parser = build_parser()
    words = sys.argv[1:] if argv is None else list(argv)
    if words[:1] == ["__complete"]:
        # Hidden: called by the completion scripts.
        return completion.complete(parser, words[1:])
    old = old_name(words)
    if old:
        sys.stderr.write("leptron: '{}' is now '{}'. Run 'leptron help' for every command.\n".format(*old))
        return EXIT_USAGE
    args = parser.parse_args(argv)
    if args.version:
        return cmd_version(args)
    if not getattr(args, "handler", None):
        parser.print_help()
        return EXIT_OK
    return args.handler(args)
