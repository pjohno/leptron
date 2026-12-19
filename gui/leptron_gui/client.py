# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Only the two read-only CLI queries used by the development frontend."""
import json

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTemporaryDir, QTimer, Signal

COMMANDS = {"version": ["version", "--json"],
            "runtimes": ["runtime", "list", "--all", "--json"]}
LIMIT = 4 * 1024 * 1024


def decode(query, output, code):
    try:
        reply = json.loads(output.decode("utf-8"))
    except (ValueError, RecursionError):
        raise ValueError(f"Invalid JSON from Leptron (exit {code}).") from None
    if not isinstance(reply, dict):
        raise ValueError("Expected a JSON object from Leptron.")
    if code or reply.get("status") != "ok":
        reason = reply.get("message") or reply.get("reason") or "Unexpected CLI status"
        raise ValueError(f"{reason} (exit {code})")
    if query == "version":
        version = reply.get("version")
        if reply.get("product") != "leptron" or not isinstance(version, str) or not version.strip():
            raise ValueError("Incompatible Leptron version response.")
        return version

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


class Query(QObject):
    completed = Signal(object, str)

    def __init__(self, cli, query, parent=None, timeout=120000):
        super().__init__(parent)
        self.cli, self.query = cli, query
        self.cache = QTemporaryDir()
        self.process = QProcess(self)
        self.process.setStandardInputFile(QProcess.nullDevice())
        self.process.setStandardErrorFile(QProcess.nullDevice())
        self.process.readyReadStandardOutput.connect(self.read)
        self.process.errorOccurred.connect(self.failed)
        self.process.finished.connect(self.finished)
        self.timer = QTimer(self, singleShot=True, interval=timeout)
        self.timer.timeout.connect(lambda: self.abort("Leptron timed out."))
        self.busy = False

    def start(self):
        if self.busy:
            return
        if not self.cache.isValid():
            self.completed.emit(None, "Cannot create a temporary discovery cache.")
            return
        # The CLI normally persists runtime descriptions. Keep those writes local.
        env = QProcessEnvironment.systemEnvironment()
        env.insert("XDG_CACHE_HOME", self.cache.path())
        env.insert("PYTHONDONTWRITEBYTECODE", "1")
        self.process.setProcessEnvironment(env)
        self.output = bytearray()
        self.error = ""
        self.busy = True
        self.timer.start()
        self.process.start(self.cli, COMMANDS[self.query])

    def read(self):
        self.output.extend(bytes(self.process.readAllStandardOutput()))
        if len(self.output) > LIMIT and not self.error:
            self.abort("Leptron response too large.")

    def abort(self, message):
        self.error = message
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
            result = decode(self.query, self.output, code)
        except ValueError as exc:
            self.finish(None, str(exc))
        else:
            self.finish(result, "")

    def finish(self, data, error):
        self.timer.stop()
        self.busy = False
        self.completed.emit(data, error)
