# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Presentation and confirmation only. All installation decisions belong to the CLI."""
import os
import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QGroupBox, QHBoxLayout, QLabel, QMessageBox, QProgressBar,
    QPushButton, QVBoxLayout, QWidget,
)

from .client import Query

# Long enough to read that the Launcher is restarting.
RESTART_DELAY = 600
from . import launcher
from .launcher import Installer, explain

PACKAGED = (os.path.isfile(os.path.join(os.path.dirname(sys.executable), "qt.conf"))
            and os.path.isfile(os.path.join(os.path.dirname(__file__), "../../AppRun")))


def label(text="", heading=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    if heading:
        font = widget.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.4)
        widget.setFont(font)
    return widget


class Management(QWidget):
    def __init__(self, window, cli, icon):
        super().__init__()
        self.host = window
        self.job = Query(cli, "status", self)
        self.job.completed.connect(self.received)
        self.installer = Installer(self)
        self.installer.completed.connect(self.matched)
        self.info = self.target = self.phase = None
        self.locked = self.uncertain = False
        # The start-up offer of a newer carried CLI is made once per start.
        self.offered = False
        # So is the offer to put a missing ~/.local/bin/leptron back.
        self.command_offered = False
        self.command_job = Query(cli, "restore-command", self)
        self.command_job.completed.connect(self.command_restored)
        outer = QVBoxLayout(self)
        outer.setSpacing(14)
        header = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(icon.pixmap(64, 64))
        header.addWidget(logo)
        title = QVBoxLayout()
        title.addWidget(label("Leptron Launcher", True))
        release = window.release
        title.addWidget(label(f"Leptron Launcher {release['version']} · AppImage" if release else
                              "Leptron Launcher · AppImage" if PACKAGED else "Leptron Launcher · source checkout"))
        self.version = label()
        self.version.setToolTip(cli)
        title.addWidget(self.version)
        header.addLayout(title, 1)
        outer.addLayout(header)

        # Released together, updated separately: a different CLI is tolerated and can be matched.
        self.matching = QGroupBox("Leptron command-line tool")
        row = QHBoxLayout(self.matching)
        self.mismatch = label()
        row.addWidget(self.mismatch, 1)
        self.match = QPushButton(f"Install CLI {release['version']}" if release else "")
        self.match.clicked.connect(lambda: self.install_matching())
        row.addWidget(self.match)
        self.matching.hide()
        outer.addWidget(self.matching)

        updates = QGroupBox("Leptron updates")
        layout = QVBoxLayout(updates)
        layout.setSpacing(12)
        self.available = label()
        layout.addWidget(self.available)
        row = QHBoxLayout()
        self.prereleases = QCheckBox("Include prereleases")
        self.prereleases.toggled.connect(self.clear_release)
        row.addWidget(self.prereleases)
        row.addStretch()
        self.check = QPushButton("Check for updates")
        self.check.clicked.connect(lambda: self.start("check"))
        self.install = QPushButton("Update")
        self.install.clicked.connect(lambda: self.start("update"))
        row.addWidget(self.check)
        row.addWidget(self.install)
        layout.addLayout(row)
        outer.addWidget(updates)

        previous = QGroupBox("Previous version")
        row = QHBoxLayout(previous)
        self.previous = label()
        self.rollback = QPushButton("Roll back")
        self.rollback.clicked.connect(lambda: self.start("rollback"))
        row.addWidget(self.previous, 1)
        row.addWidget(self.rollback)
        outer.addWidget(previous)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        outer.addWidget(self.progress)
        self.message = label()
        outer.addWidget(self.message)
        row = QHBoxLayout()
        self.details = QPushButton("Details…")
        self.details.clicked.connect(self.diagnostic)
        self.details.hide()
        row.addWidget(self.details)
        row.addStretch()
        self.recheck = QPushButton("Recheck installation")
        self.recheck.clicked.connect(lambda: self.start("status"))
        row.addWidget(self.recheck)
        self.restart = QPushButton("Restart Leptron Launcher")
        self.restart.clicked.connect(self.relaunch)
        self.quit = QPushButton("Close")
        self.quit.clicked.connect(window.close)
        row.addWidget(self.restart)
        row.addWidget(self.quit)
        outer.addLayout(row)
        outer.addStretch()

    def clear_release(self):
        self.available.setText("Updates have not been checked.")
        self.target = None
        self.install.setEnabled(False)

    def controls(self):
        ready = not self.phase and not self.locked and not any(q.busy for q in self.host.queries)
        ready = ready and not self.host.runtimes.phase and not self.host.apps.phase and not self.host.setup.phase
        first_run = getattr(self.host, "first_run", None)
        ready = ready and not (first_run and first_run.phase)
        self.host.refresh.setEnabled(ready and not self.installer.busy)
        if first_run:
            first_run.controls(ready and not self.installer.busy)
        ready = ready and not self.host.runtimes.uncertain and not self.host.apps.uncertain
        self.host.setup.controls(ready)
        self.host.apps.controls(ready)
        ready = ready and not self.host.apps.play.pid and not self.host.apps.play.active
        self.host.runtimes.controls(ready)
        self.progress.setVisible(bool(self.phase and self.phase != "confirm"))
        self.recheck.setVisible(self.uncertain)
        self.recheck.setEnabled(not self.phase)
        self.restart.setVisible(self.locked and not self.uncertain)
        self.quit.setVisible(self.locked)
        release, cli = self.host.release, self.host.cli_version
        self.matching.setVisible(bool(release and cli and cli != release["version"]) or self.installer.busy)
        if release and cli and launcher.newer(cli, release["version"]):
            self.mismatch.setText(f"This Launcher carries Leptron {release['version']}, older than the installed "
                                  f"CLI {cli}. Installing it would go back to the older version.")
            self.match.setText(f"Install older CLI {release['version']}")
        elif release and cli:
            self.mismatch.setText(f"This Launcher carries Leptron {release['version']}; the installed CLI is "
                                  f"{cli}. Install the matching CLI to use them together.")
            self.match.setText(f"Install CLI {release['version']}")
        self.match.setEnabled(bool(ready and not self.installer.busy))
        ready = ready and not self.installer.busy
        usable = bool(ready and self.info and not self.info.get("recovery_required"))
        self.check.setEnabled(usable)
        self.prereleases.setEnabled(usable)
        managed = usable and self.info["managed"] and "recovery_required" in self.info
        self.install.setEnabled(bool(managed and self.target))
        self.rollback.setEnabled(managed and self.info["rollback_available"])

    def report(self, message, detail=""):
        self.message.setText(message)
        self.detail = detail
        self.details.setVisible(bool(detail))

    def diagnostic(self):
        box = QMessageBox(self)
        box.setWindowTitle("Leptron diagnostics")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(self.detail)
        box.exec()

    def start(self, operation, digest=None):
        if self.host.runtimes.phase or self.host.apps.phase:
            return
        if (self.host.runtimes.uncertain or self.host.apps.uncertain) and operation != "status":
            return
        if self.locked and not (self.uncertain and operation == "status"):
            return
        if self.job.busy or (self.phase and self.phase != "confirm"):
            return
        if operation in ("status", "check"):
            self.clear_release()
        if operation == "status":
            self.info = None
            self.previous.setText("Reading installation…")
        self.phase = "execute" if digest else operation
        text = {"status": "", "check": "Checking for updates…",
                "update": "Downloading and verifying the release…",
                "rollback": "Checking the previous installation…",
                "execute": "Applying the confirmed change. Please keep Leptron open."}
        self.report(text[self.phase])
        self.controls()
        self.job.start(operation, operation in ("check", "update") and self.prereleases.isChecked(), digest)

    def inventory(self, data):
        self.report("")
        self.info = data
        mode = "Managed installation" if data["managed"] else "Unmanaged or inactive"
        self.version.setText(f"CLI {data['running_version']} · {mode}")
        previous = data.get("previous_version")
        text = previous or "No previous version retained."
        if "recovery_required" not in data:
            self.previous.setText(text)
            self.report("This CLI supports inventory only. A newer CLI is required for checked changes.")
            return
        if previous and not data["rollback_available"]:
            reasons = {"signature-invalid": "Its signature is no longer authorised.",
                       "no-ssh-keygen": "OpenSSH verification is unavailable.",
                       "command-owner": "The command is no longer managed by Leptron.",
                       "unmanaged-installation": "Run the active managed CLI.",
                       "recovery-required": "Recovery is required first.",
                       "no-rollback": "This is already the active version."}
            text += " · Rollback unavailable. " + reasons.get(data.get("rollback_reason"),
                                                             "Installation or trust checks failed.")
        self.previous.setText(text)
        if self.uncertain and data["managed"] and not data["recovery_required"]:
            self.uncertain = False
            self.report("Review the active CLI version above. No recovery is pending. Restart before continuing.")
        elif data["recovery_required"]:
            self.report("Recovery required. Run the trusted installer with --recover, then refresh.")
        elif not data["managed"]:
            self.report("Use the active managed CLI to update or roll back.")

    def received(self, data, error):
        phase, op = self.phase, self.job.query
        self.phase = None
        if self.host.closing:
            self.host.settled()
            return
        if error or data["status"] != "ok":
            self.failure(phase, data or {}, error)
        elif phase in ("status", "check"):
            self.inventory(data)
            if phase == "check":
                latest = data.get("latest_version")
                state = data.get("comparison")
                if not isinstance(state, str) or data.get("prereleases") is not self.prereleases.isChecked():
                    self.report("The CLI returned a different release channel. Check again.")
                elif state == "update-available" and latest:
                    self.target = latest
                    self.available.setText(f"Version {latest} available. Update will verify the release first.")
                else:
                    self.available.setText({"up-to-date": "You’re up to date.",
                                            "installed-ahead": "The installed version is newer.",
                                            "no-releases": "No published releases.",
                                            "no-stable-releases": "No stable releases."}.get(
                                                state, "Unable to compare versions."))
        elif phase == "execute":
            target = self.target if op == "update" else self.info["previous_version"]
            if (data.get("active_version") != target or
                    data.get("previous_version") != self.info["running_version"]):
                self.failure(phase, {}, "The activated versions differ from the confirmed plan.")
            else:
                self.locked = True
                self.version.setText(f"CLI {target} · Managed installation")
                self.previous.setText(data["previous_version"])
                self.available.setText("Update installed." if op == "update" else "Rollback complete.")
                self.restart_soon("The active CLI changed.")
        else:
            plan = data["plan"]
            old = self.info["running_version"]
            target = self.target if op == "update" else self.info["previous_version"]
            selected = plan.get("selection")
            wrong_channel = op == "update" and (not isinstance(selected, dict)
                                                or selected.get("prereleases") is not self.prereleases.isChecked())
            if wrong_channel or plan["installation"].get("current") != old or plan.get("target") != target:
                self.info = None
                self.clear_release()
                self.report("The installation or release changed. Refresh and review a new plan.")
            else:
                self.phase = "confirm"
                self.controls()
                if self.confirm(op, old, target, plan["authentication"]):
                    self.start(op, data["digest"])
                    return
                self.phase = None
                self.report("Cancelled. No changes made.")
        self.host.settled()

    def confirm(self, op, old, target, authentication):
        action = "Update" if op == "update" else "Roll back"
        box = QMessageBox(self)
        box.setWindowTitle(action + " Leptron")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"{action} the Leptron CLI from {old} to {target}?")
        kind = "Verified release" if authentication == "verified" else "Local development build"
        box.setInformativeText(f"{kind}. Leptron Launcher restarts by itself afterwards.")
        accept = box.addButton(action, QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
        box.exec()
        return box.clickedButton() == accept

    def failure(self, phase, data, error):
        reason = data.get("reason")
        detail = error or f"{reason}\n{data.get('message', '')}"
        self.clear_release()
        if phase == "status":
            self.previous.setText("Installation details unavailable.")
        if reason == "outcome-unknown" or (phase == "execute" and error):
            self.locked = self.uncertain = True
            self.version.setText("Active CLI version unconfirmed")
            self.previous.setText("Rollback suspended.")
            msg = ("Outcome unknown. Wait for the installer, check self status and run the trusted "
                   "installer with --recover before rechecking. Do not repeat the operation.")
        elif data.get("recovery_required"):
            self.info = None
            msg = "Recovery required. Run the trusted installer with --recover, then refresh."
        elif data.get("status") == "busy":
            self.info = None
            msg = "Another installation is running. Wait for it to finish, then refresh."
        elif reason == "activation-failed":
            msg = "Activation failed. The previous installation was restored."
        elif reason == "plan-changed":
            self.info = None
            msg = "The confirmed plan changed. Refresh and review a new plan."
        elif reason == "trust-required":
            msg = "This development installation has no established update trust."
        elif data.get("status") == "refused":
            msg = "Request refused. Review the details and refresh before trying again."
        else:
            msg = {"status": "Cannot read installation status.", "check": "Update check failed."}.get(
                phase, "The operation failed. See Details for the CLI response.")
        if phase in ("execute", "rollback", "update") and not self.locked:
            self.info = None
            if "refresh" not in msg.lower():
                msg += " Refresh to review the installation."
        self.report(msg, detail)

    def idle(self):
        """Nothing is loading, changing or running, so a question can be asked."""
        host = self.host
        first_run = getattr(host, "first_run", None)
        return not (self.phase or self.locked or self.installer.busy or any(q.busy for q in host.queries)
                    or getattr(host, "waiting", None) or host.runtimes.phase or host.apps.phase
                    or host.setup.phase or (first_run and first_run.phase)
                    or host.apps.play.pid or host.apps.play.active)

    def offer_update(self):
        """Once per start: offer the carried CLI when it is newer than the
        installed one, unless the person said Not now to that version."""
        release, cli = self.host.release, self.host.cli_version
        if (self.offered or not release or not cli or not launcher.newer(release["version"], cli)
                or launcher.declined() == release["version"] or not self.idle()):
            return
        self.offered = True
        self.install_matching(offered=True)

    def offer_command(self):
        """Once per start: if the managed CLI's command ~/.local/bin/leptron is
        missing (removing an older Lepton Runtime outside Leptron can take it),
        offer to put it back. The CLI makes the link; anything there is kept."""
        info = self.info or {}
        if (self.command_offered or not info.get("managed") or info.get("command_state") != "absent"
                or self.command_job.busy or not self.idle()):
            return
        self.command_offered = True
        box = QMessageBox(self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setWindowTitle("The leptron command is missing")
        box.setText("The leptron command (~/.local/bin/leptron) is missing. Put it back?")
        box.setInformativeText("Your terminal uses it. Removing an older Lepton Runtime outside Leptron can remove "
                               "it. Leptron Launcher, the menu and Steam keep working without it.")
        accept = box.addButton("Put back", QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(accept)
        box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        box.deleteLater()
        if box.clickedButton() != accept:
            self.report("Not now. Run 'leptron self restore-command' by its full path, "
                        "~/.local/share/leptron/current/bin/leptron, to put the command back later.")
            return
        self.command_job.start("restore-command")

    def command_restored(self, data, error):
        if error or not data or data.get("status") != "ok":
            self.report("Could not put the leptron command back.", error or (data or {}).get("message", ""))
        else:
            self.report(data.get("message", "Put the leptron command back."))
            if self.info is not None:
                self.info["command_state"] = "leptron" if data.get("state") == "restored" else "present"

    def install_matching(self, offered=False):
        release, cli = self.host.release, self.host.cli_version
        if not release or not cli or self.phase or self.locked or self.installer.busy:
            return
        box = QMessageBox(self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        if offered:
            box.setWindowTitle("Update the Leptron CLI")
            box.setText(f"This Launcher carries Leptron {release['version']}; you have {cli}. "
                        f"Update the CLI now?")
            box.setInformativeText("Your terminal and Steam shortcuts use the same leptron command. The "
                                   f"installed CLI {cli} is kept as the previous version, so you can roll "
                                   "back. Leptron's normal installer checks the files first, then Leptron "
                                   "Launcher restarts by itself.")
            accept = box.addButton("Update", QMessageBox.ButtonRole.AcceptRole)
            box.setDefaultButton(accept)
            box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
        else:
            box.setWindowTitle("Install the matching CLI")
            box.setText(f"Install Leptron {release['version']} from this Launcher?")
            box.setInformativeText(f"The installed CLI {cli} is kept as the previous version, so you can roll "
                                   f"back. Leptron's normal installer checks the files first, then Leptron "
                                   f"Launcher restarts by itself.")
            accept = box.addButton("Install", QMessageBox.ButtonRole.AcceptRole)
            box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
        box.exec()
        box.deleteLater()
        if box.clickedButton() != accept:
            if offered:
                launcher.decline(release["version"])
                self.report(f"Not now. You can install CLI {release['version']} from this page later.")
            else:
                self.report("Cancelled. No changes made.")
            return
        self.report("Installing the matching CLI. Please keep Leptron Launcher open.")
        self.installer.start(release)
        self.host.management.controls()

    def matched(self, reply, error):
        if self.host.closing:
            self.host.settled()
            return
        if error or reply.get("status") != "ok":
            self.report(*explain(reply or {}, error))
            if error:
                self.locked = self.uncertain = True
                self.version.setText("Active CLI version unconfirmed")
        else:
            self.locked = True
            self.version.setText(f"CLI {reply['active_version']} · Managed installation")
            self.restart_soon("The matching CLI is installed.", reply.get("message", ""))
        self.controls()

    def restart_soon(self, text, detail=""):
        """A changed CLI needs a fresh Launcher: everything stays disabled
        (locked) and the Launcher restarts by itself. The Restart button
        remains only in case restarting fails."""
        if self.host.closing:
            return
        self.report(text + " Restarting Leptron Launcher…", detail)
        QTimer.singleShot(RESTART_DELAY, lambda: None if self.host.closing else self.relaunch())

    def relaunch(self):
        try:
            os.execv(sys.executable, [sys.executable, *(sys.orig_argv[1:] if PACKAGED else sys.argv)])
        except OSError as exc:
            self.report("Could not restart. Close and relaunch the GUI.", str(exc))
