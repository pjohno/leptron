# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Runtime choice and a detached, checked native launch, including a Google
sign-in launch on a Runtime with Google apps."""
import os
import re
import tempfile

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton, QWidget

from .client import LIMIT, Query, decode
from .runtimes import location, named


class Play(QWidget):
    def __init__(self, page, cli):
        super().__init__()
        self.page = page
        self.sessions = Query(cli, "app-session", self)
        self.sessions.completed.connect(self.observed)
        self.active = {}
        self.scanned = None
        self.stopping = None
        self.launching = None
        self.watch = QTimer(self, interval=3000)
        self.watch.timeout.connect(self.scan)
        self.watch.start()
        self.lookup = Query(cli, "app-runtime", self)
        self.lookup.completed.connect(self.populate)
        # A Runtime chosen here is saved at once as the app's preference.
        self.saver = Query(cli, "app-runtime-use", self)
        self.saver.completed.connect(self.saved)
        self.preferred_root = None
        self.defaults = {}
        self.saving = None
        # During a sign-in: the profile's Google device ID, for Google's
        # uncertified-device registration, once Android has made one.
        self.signing = None
        self.device = Query(cli, "app-google-id", self)
        self.device.completed.connect(self.device_id)
        self.device_timer = QTimer(self, interval=5000)
        self.device_timer.timeout.connect(self.ask_device_id)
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
        self.sign_in = QPushButton("Sign in to Google")
        self.sign_in.setAccessibleName("Sign in to Google")
        self.sign_in.setToolTip("Install the app, then open the Play Store to sign in to Google. The sign-in is "
                                "kept with this app's data. Press Stop when you have finished.")
        self.sign_in.setMinimumHeight(36)
        self.sign_in.setVisible(False)
        self.sign_in.clicked.connect(lambda: self.launch(sign_in=True))
        self.runtimes.currentIndexChanged.connect(self.controls)
        self.runtimes.currentIndexChanged.connect(self.show_defaults)
        self.runtimes.activated.connect(self.choose)
        bar = QHBoxLayout(self)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.button, 1)
        bar.addWidget(self.sign_in, 1)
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
        data = self.runtimes.currentData()
        google = bool(data and len(data) > 2 and data[2])
        self.sign_in.setVisible(google)
        self.sign_in.setEnabled(bool(google and self.page.ready and not session and not self.pid))
        if self.signing and (self.signing[0] != self.page.selected or not (session or self.pid)):
            self.stop_signing()
        self.runtimes.setEnabled(bool(self.page.ready and not session and self.runtimes.count()
                                      and not self.saving))
        if self.saving:
            self.button.setEnabled(False)

    def launch_defaults(self):
        """What the chosen Runtime does with switches the app has not saved;
        None while no Runtime is chosen."""
        data = self.runtimes.currentData()
        return self.defaults.get(data[0]) if data else None

    def show_defaults(self):
        for switch in self.page.switches:
            switch.select()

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
        # Preserve an explicit selection through a staged update or refresh,
        # and save it as the app's preferred Runtime straight away.
        data = self.runtimes.currentData()
        if not data:
            return
        self.choice = (self.page.target, self.page.selected, data[0])
        if data[0] == self.preferred_root or self.saver.busy:
            return
        self.saving = (self.page.target, self.page.selected, data[0], self.runtimes.currentText())
        self.page.message.setText("Saving the runtime choice…")
        self.saver.start(app_args=["runtime", "use", data[0], "--app", self.page.selected])
        self.controls()

    def saved(self, data, error):
        saving, self.saving = self.saving, None
        if self.page.host.closing or not saving:
            return
        target, package, root, label = saving
        current = (self.page.target, self.page.selected)
        if error or not data or data.get("status") != "ok":
            message = error or (data or {}).get("message") or "The choice could not be saved."
            if current == (target, package):
                self.page.message.setText("The runtime choice was not saved. " + str(message))
                self.choice = None
                self.select()
            return
        if current != (target, package):
            return
        self.preferred_root = root
        text = f"{data.get('name') or package} will use runtime {label.split(' · ')[0]}."
        if data.get("stale_shortcuts"):
            text += " Its Steam shortcuts still use another runtime: update them in Steam shortcuts."
        self.page.message.setText(text)
        self.controls()

    def select(self):
        self.preferred_root = None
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
                checked = entry.get("app_profile") or {}
                other = {"profile-google-apps": "other Google apps",
                         "profile-form-factor": "other type"}.get(checked.get("reason"))
                if not token and other:
                    # Shown but not selectable: the app's data was made with
                    # the other kind of Runtime (standard or Android TV, with
                    # or without Google apps).
                    self.runtimes.addItem(f'{named(entry)} · {location(entry["place"])} · {other}', None)
                    item = self.runtimes.model().item(self.runtimes.count() - 1)
                    if item is not None:
                        item.setEnabled(False)
                    self.runtimes.setItemData(self.runtimes.count() - 1, str(checked.get("message") or ""),
                                              Qt.ItemDataRole.ToolTipRole)
                    continue
                if not token:
                    continue
                if not re.fullmatch("[0-9a-f]{64}", token) or not os.path.isabs(entry["root"]):
                    raise ValueError
                if (entry["tool_id"] == preferred.get("tool_id") or entry["root"] == preferred.get("path")):
                    index = self.runtimes.count()
                    self.preferred_root = entry["root"]
                if self.choice == (self.page.target, row["package"], entry["root"]):
                    selected = self.runtimes.count()
                self.defaults[entry["root"]] = entry.get("launch_defaults")
                desc = entry.get("describe") or {}
                google = desc.get("gapps") is True and "launch-google-sign-in" in desc.get("capabilities", [])
                note = ("" if checked.get("status") in (None, "ok", "new") else
                        " · needs migration" if checked.get("reason") == "migration-required" else
                        " · needs attention")
                google_label = " · Google apps" if desc.get("gapps") is True else ""
                self.runtimes.addItem(f'{named(entry)} · {location(entry["place"])}{google_label}{note}',
                                      (entry["root"], token, google))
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
        self.runtimes.setToolTip(reason or "Choosing a runtime saves it for this app.")
        self.controls()

    def launch(self, sign_in=False):
        if not (self.sign_in if sign_in else self.button).isEnabled():
            return
        data = self.runtimes.currentData()
        path, token = data[:2]
        google = len(data) > 2 and data[2]
        if sign_in and not google:
            return
        # A QProcess owner would terminate the launcher on window destruction.
        # Keep only a private anonymous report and reap without waiting in Qt.
        cli = self.lookup.cli
        args = [cli, "run", self.page.selected, "--runtime", path, "--expect", token, "--json"]
        if sign_in:
            args.append("--google-sign-in")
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
        if sign_in:
            self.signing = (self.page.selected, path)
            self.page.message.setText(self.signing_text())
            self.device_timer.start()
        else:
            self.page.message.setText("Launch in progress. You can close Leptron without stopping the application.")
        self.page.host.management.controls()
        self.timer.start()

    def signing_text(self, device=None):
        text = ("Sign in to Google in the Play Store in the Android window. The sign-in is kept with this app's "
                "data. When you have finished, press Stop.")
        if device:
            text += (f" If Google says this device is not certified, register device ID {device} at "
                     "google.com/android/uncertified, then sign in again.")
        return text

    def ask_device_id(self):
        if not self.signing or self.device.busy or self.page.host.closing:
            return
        package, path = self.signing
        self.device.start(app_args=["profile", "google-id", package, "--runtime", path])

    def device_id(self, data, error):
        if self.page.host.closing:
            self.page.host.settled()
            return
        found = data.get("device_id") if not error and data.get("status") == "ok" else None
        if self.signing and isinstance(found, str) and found.isdigit():
            self.device_timer.stop()
            if self.page.selected == self.signing[0] and not self.page.phase:
                self.page.message.setText(self.signing_text(found))

    def stop_signing(self):
        self.signing = None
        self.device_timer.stop()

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
