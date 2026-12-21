# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Asynchronous JSON adapter for the independent native CLI."""
import json
import os
import re
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTemporaryDir, QTimer, Signal

COMMANDS = {"menu": ["menu", "list", "--json"], "steam": ["steam", "list", "--json"],
            "profiles": ["profile", "list", "--details", "--json"],
            "apps": ["list", "--json"], "version": ["version", "--json"],
            "runtimes": ["runtime", "list", "--all", "--json"], "library": ["library", "--json"]}
LIMIT = 4 * 1024 * 1024


def management(reply, code, operation, digest):
    status = reply.get("status")
    if not isinstance(status, str) or {"ok": 0, "busy": 3, "refused": 3, "error": 1}.get(status) != code:
        raise ValueError(f"Inconsistent CLI response (exit {code}).")
    if status != "ok":
        if not isinstance(reply.get("message"), str) or not isinstance(reply.get("reason"), str):
            raise ValueError("Incomplete CLI failure response.")
        if digest and (reply.get("operation") != operation or reply.get("restart_required") is True
                       or (reply.get("reason") != "outcome-unknown" and status != "busy"
                           and type(reply.get("recovery_required")) is not bool)):
            raise ValueError("Unconfirmed installer outcome.")
        return reply
    if operation in ("status", "check"):
        if (reply.get("product") != "leptron" or type(reply.get("managed")) is not bool
                or type(reply.get("rollback_available")) is not bool
                or ("recovery_required" in reply and type(reply["recovery_required"]) is not bool)
                or not isinstance(reply.get("running_version"), str) or not reply["running_version"]
                or any(reply.get(k) is not None and not isinstance(reply[k], str)
                       for k in ("previous_version", "active_version", "latest_version", "rollback_reason"))
                or (reply["managed"] and reply.get("active_version") != reply["running_version"])
                or (reply["rollback_available"] and not reply.get("previous_version"))):
            raise ValueError("Incompatible CLI. A newer self-management interface is required.")
        return reply
    if reply.get("operation") != operation or reply.get("recovery_required") is not False:
        raise ValueError("Inconsistent operation response.")
    if digest:
        expected = "installed" if operation == "update" else "rolled-back"
        if (reply.get("digest") != digest or reply.get("state") != expected
                or reply.get("restart_required") is not True):
            raise ValueError("Activation was not confirmed.")
    else:
        plan = reply.get("plan")
        if (reply.get("state") != "planned" or reply.get("restart_required") is not False
                or not isinstance(reply.get("digest"), str)
                or not re.fullmatch("[a-f0-9]{64}", reply["digest"])
                or not isinstance(plan, dict) or plan.get("operation") != operation
                or not isinstance(plan.get("installation"), dict)
                or plan.get("authentication") not in (("verified",) if operation == "update"
                                                       else ("verified", "local-development"))):
            raise ValueError("Invalid CLI preview.")
    return reply


def decode(query, output, code, digest=None):
    try:
        reply = json.loads(output.decode("utf-8"))
    except (ValueError, RecursionError):
        raise ValueError(f"Invalid JSON from Leptron (exit {code}).") from None
    if not isinstance(reply, dict):
        raise ValueError("Expected a JSON object from Leptron.")
    if query.startswith(("runtime-", "app-")):
        status = reply.get("status")
        if status == "ok" and code == 0:
            return reply
        if (isinstance(status, str) and {"busy": 3, "refused": 3, "confirmation-required": 3, "error": 1}.get(status) == code
                and all(isinstance(reply.get(k), str) and reply[k] for k in ("reason", "message"))):
            return reply
        raise ValueError(f"Unconfirmed operation response (exit {code}).")
    if query not in COMMANDS:
        return management(reply, code, query, digest)
    if code or reply.get("status") != "ok":
        reason = reply.get("message") or reply.get("reason") or "Unexpected CLI status"
        if query == "apps" and reply.get("status") == "refused" and code == 3:
            raise ValueError(str(reason))
        raise ValueError(f"{reason} (exit {code})")
    if query == "version":
        version = reply.get("version")
        if reply.get("product") != "leptron" or not isinstance(version, str) or not version.strip():
            raise ValueError("Incompatible Leptron version response.")
        return version

    if query in ("apps", "profiles", "menu", "steam", "library"):
        return reply
    rows, notes, steam = (reply.get(key) for key in ("runtimes", "notes", "steam"))
    if not isinstance(rows, list) or not isinstance(notes, list) or not isinstance(steam, dict):
        raise ValueError("Incomplete runtime inventory.")
    for row in rows:
        if (not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k]
                                                for k in ("state", "path", "place"))
                or not isinstance(row.get("duplicate"), bool)):
            raise ValueError("Invalid runtime entry.")
    if any(not isinstance(n, dict) or not isinstance(n.get("message"), str) for n in notes):
        raise ValueError("Invalid discovery notes.")
    return reply


def seed(cache):
    """Start the window's private cache from the person's Runtime descriptions.
    Leptron checks each one against the Runtime's files before using it, and
    the window never writes the person's own cache."""
    base = os.environ.get("XDG_CACHE_HOME", "")
    source = (Path(base) if os.path.isabs(base) else Path.home() / ".cache") / "leptron/runtimes.json"
    try:
        with open(source, "rb") as handle:
            data = handle.read(LIMIT * 4 + 1)
        if len(data) > LIMIT * 4:
            return
        folder = Path(cache.path()) / "leptron"
        folder.mkdir(mode=0o700, exist_ok=True)
        (folder / "runtimes.json").write_bytes(data)
    except OSError:
        pass   # without it, Runtimes are described once more


class Query(QObject):
    completed = Signal(object, str)

    def __init__(self, cli, query, parent=None, timeout=120000, cache=None):
        super().__init__(parent)
        self.cli, self.query = cli, query
        # One window shares a private cache, so Runtimes are described once, not per request.
        self.cache = QTemporaryDir() if cache is None else cache
        self.process = QProcess(self)
        self.process.setStandardInputFile(QProcess.nullDevice())
        self.process.setStandardErrorFile(QProcess.nullDevice())
        self.process.readyReadStandardOutput.connect(self.read)
        self.process.errorOccurred.connect(self.failed)
        self.process.finished.connect(self.finished)
        self.timer = QTimer(self, singleShot=True, interval=timeout)
        self.timer.timeout.connect(lambda: self.abort("Leptron timed out."))
        self.busy = False
        self.digest = None
        self.extra = []

    def start(self, operation=None, prereleases=False, digest=None, runtime_args=None, app_args=None):
        if self.busy:
            return
        if app_args:
            self.query = "app-" + app_args[0]
            args = [*app_args, "--json"]
        elif runtime_args:
            self.query = "runtime-" + runtime_args[0]
            args = ["runtime", *runtime_args, "--json"]
        elif operation:
            self.query = operation
            args = ["self", operation]
            if prereleases:
                args.append("--prereleases")
            if operation in ("update", "rollback"):
                args.extend(["--yes", "--expect", digest] if digest else ["--dry-run"])
            args.append("--json")
        else:
            args = COMMANDS[self.query] + self.extra
        self.digest = digest
        if not self.cache.isValid():
            self.completed.emit(None, "Cannot create a temporary discovery cache.")
            return
        # The CLI normally persists runtime descriptions. Keep those writes local.
        env = QProcessEnvironment.systemEnvironment()
        if self.query != "runtime-install":
            env.insert("XDG_CACHE_HOME", self.cache.path())
        env.insert("PYTHONDONTWRITEBYTECODE", "1")
        self.process.setProcessEnvironment(env)
        self.output = bytearray()
        self.error = ""
        self.busy = True
        if not digest and not app_args and self.query not in ("runtime-install", "runtime-remove"):
            self.timer.start()
        self.process.start(self.cli, args)

    def read(self):
        chunk = bytes(self.process.readAllStandardOutput())
        if not self.error:
            self.output.extend(chunk)
        if len(self.output) > LIMIT and not self.error:
            self.abort("Leptron response too large.")

    def abort(self, message):
        self.error = message
        # Never time out or kill an execution, even if its response is unusable.
        if not self.digest:
            self.process.kill()

    def failed(self, kind):
        if kind == QProcess.ProcessError.FailedToStart:
            self.finish(None, f"CLI unavailable at {self.cli}. {self.process.errorString()}")

    def finished(self, code, status):
        self.read()
        if self.error or status == QProcess.ExitStatus.CrashExit:
            self.finish(None, self.error or "Leptron exited unexpectedly.")
            return
        try:
            result = decode(self.query, self.output, code, self.digest)
        except ValueError as exc:
            self.finish(None, str(exc))
        else:
            self.finish(result, "")

    def finish(self, data, error):
        self.timer.stop()
        self.busy = False
        self.completed.emit(data, error)
