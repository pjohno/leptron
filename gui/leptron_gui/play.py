# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Runtime choice and a detached, checked native launch."""
import os
import re
import tempfile

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton, QWidget

from .client import LIMIT, Query, decode
from .runtimes import location


class Play(QWidget):
    def __init__(self, page, cli):
        super().__init__()
        self.page = page
        self.sessions = Query(cli, "app-session", self, cache=page.host.cache)
        self.sessions.completed.connect(self.observed)
        self.active = {}
        self.scanned = None
        self.stopping = None
        self.launching = None
        self.watch = QTimer(self, interval=3000)
        self.watch.timeout.connect(self.scan)
        self.watch.start()
        self.lookup = Query(cli, "app-runtime", self, cache=page.host.cache)
        self.lookup.completed.connect(self.populate)
        self.request = None
        self.choice = None
        self.pid = None
        self.timer = QTimer(self, interval=500)
        self.timer.timeout.connect(self.poll)
        self.runtimes = QComboBox()
        self.runtimes.setAccessibleName("Select runtime")
        self.runtimes.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.button = QPushButton("▶  Play")
        self.button.setAccessibleName("Play")
        self.button.setMinimumHeight(36)
        font = self.button.font()
        font.setBold(True)
        self.button.setFont(font)
        self.button.clicked.connect(self.activate)
        self.runtimes.currentIndexChanged.connect(self.controls)
        self.runtimes.activated.connect(self.choose)
        bar = QHBoxLayout(self)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.button, 1)
        bar.addWidget(self.runtimes, 2)

    def scan(self):
        host = self.page.host
        if (not self.page.target or host.closing or self.sessions.busy or self.page.phase
                or host.management.phase not in (None, "status") or host.runtimes.phase or host.management.locked):
            return
        self.scanned = self.page.target
        self.sessions.start(app_args=["session", "list", "--library"])

    def observed(self, data, error):
        host = self.page.host
        if host.closing:
            host.settled()
            return
        if self.scanned != self.page.target:
            self.scan()
            return
        try:
            lib = data["library"]
            if (lib["path"], lib["id"]) != self.scanned or data["status"] != "ok":
                raise ValueError
            active = {}
            for row in data["sessions"]:
                token = row["stop_token"]
                if token is not None and not re.fullmatch("[a-f0-9]{64}", token):
                    raise ValueError
                active[row["package"]] = (token, row["id"])
            ended = self.page.selected in self.active and self.page.selected not in active
            self.active = active
            if ended and not self.pid and not self.page.phase and host.refresh.isEnabled():
                host.reload()
                return
        except (KeyError, ValueError, TypeError):
            # On a failed read, never reuse an old Stop token.
            self.active = dict.fromkeys(self.active, (None, None))
        host.management.controls()

    def controls(self):
        session = self.active.get(self.page.selected)
        if session:
            text = "Stop" if session[0] else "Running"
            enabled = self.page.can_stop and bool(session[0])
        elif self.pid:
            text, enabled = ("Launching…" if self.launching == self.page.selected else "Play"), False
        else:
            text = "Play"
            enabled = self.page.ready and self.runtimes.currentData()
        self.button.setText("▶  Play" if text == "Play" else text)
        self.button.setAccessibleName(text)
        self.button.setEnabled(bool(enabled))
        self.runtimes.setEnabled(bool(self.page.ready and not session and self.runtimes.count()))

    def activate(self):
        session = self.active.get(self.page.selected)
        if session and session[0] and self.button.isEnabled():
            token, self.stopping = session
            self.page.phase = "execute"
            self.page.args = ["stop", self.page.selected]
            self.page.message.setText("Stopping the application…")
            self.page.host.management.controls()
            self.page.job.start(app_args=[*self.page.args, "--expect", token], digest=token)
        elif not session:
            self.launch()

    def choose(self):
        # Preserve an explicit selection through a staged update or refresh.
        # Only Android startup may change the saved preference.
        if self.runtimes.currentData():
            self.choice = (self.page.target, self.page.selected, self.runtimes.currentData()[0])

    def select(self):
        self.runtimes.clear()
        self.runtimes.setPlaceholderText("Checking runtimes…")
        row = self.page.row
        self.setVisible(bool(row and row["state"] == "ready"))
        if row and row["state"] == "ready" and not self.lookup.busy:
            self.request = row
            self.lookup.start(app_args=["runtime", "list", "--for", row["package"]])

    def populate(self, data, error):
        if self.page.host.closing:
            self.page.host.settled()
            return
        row = self.page.row
        if row is not self.request:
            self.select()
            return
        reason = error or data.get("message", "")
        try:
            app = data["application"]
            if (app["package"] != row["package"] or app["revision"] != row["stored"]["revision"]
                    or app["candidate"] != row.get("candidate", {}).get("revision")
                    or (app["library"]["path"], app["library"]["id"]) != self.page.target):
                raise ValueError
            preferred = app["preferred_runtime"] or {}
            index = -1
            selected = -1
            for entry in data["runtimes"]:
                token = entry.get("launch_token")
                if not token:
                    continue
                if not re.fullmatch("[0-9a-f]{64}", token) or not os.path.isabs(entry["root"]):
                    raise ValueError
                if (entry["tool_id"] == preferred.get("tool_id") or entry["root"] == preferred.get("path")):
                    index = self.runtimes.count()
                if self.choice == (self.page.target, row["package"], entry["root"]):
                    selected = self.runtimes.count()
                checked = entry.get("app_profile") or {}
                note = ("" if checked.get("status") in (None, "ok", "new") else
                        " · needs migration" if checked.get("reason") == "migration-required" else
                        " · needs attention")
                self.runtimes.addItem(f'{entry["version"]} · {location(entry["place"])}{note}',
                                      (entry["root"], token))
                if note:
                    # The Runtime explains this, and offers any migration, when the app starts.
                    self.runtimes.setItemData(self.runtimes.count() - 1, str(checked.get("message") or ""),
                                              Qt.ItemDataRole.ToolTipRole)
            if index < 0 and not preferred and self.runtimes.count() == 1:
                index = 0
            self.runtimes.setCurrentIndex(selected if selected >= 0 else index)
        except (KeyError, TypeError, ValueError, AttributeError):
            self.runtimes.clear()
            reason = reason or "Refresh the Library and check the CLI version."
        self.runtimes.setPlaceholderText("Select runtime" if self.runtimes.count() else "No usable runtime")
        self.runtimes.setToolTip(reason or "The Runtime remembers this choice after successful Android startup.")
        self.controls()

    def launch(self):
        if not self.button.isEnabled():
            return
        path, token = self.runtimes.currentData()
        # A QProcess owner would terminate the launcher on window destruction.
        # Keep only a private anonymous report and reap without waiting in Qt.
        cli = self.lookup.cli
        args = [cli, "run", self.page.selected, "--runtime", path, "--expect", token, "--json"]
        try:
            report = tempfile.TemporaryFile()
            actions = [(os.POSIX_SPAWN_OPEN, 0, os.devnull, os.O_RDONLY, 0),
                       (os.POSIX_SPAWN_DUP2, report.fileno(), 1),
                       (os.POSIX_SPAWN_OPEN, 2, os.devnull, os.O_WRONLY, 0)]
            self.pid = os.posix_spawn(cli, args, os.environ, file_actions=actions, setpgroup=0)
        except (OSError, NotImplementedError) as exc:
            self.page.message.setText(f"Could not start Leptron. {exc}")
            return
        self.choice = None
        self.launching = self.page.selected
        self.report = report
        self.page.message.setText("Launch in progress. You can close Leptron without stopping the application.")
        self.page.host.management.controls()
        self.timer.start()

    def poll(self):
        try:
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if not pid:
                return
            self.report.seek(0)
            result = decode("app-run", self.report.read(LIMIT), os.waitstatus_to_exitcode(status))
            text = "Launch finished." if result["status"] == "ok" else result["message"]
        except (OSError, ValueError):
            text = "No confirmed launch result. Check the Runtime log."
        self.timer.stop()
        self.pid = None
        self.report.close()
        if not self.page.phase:
            self.page.host.reload()
            self.page.message.setText(text)
