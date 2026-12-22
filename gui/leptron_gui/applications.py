# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Selected Android Library. The CLI owns package inspection and changes."""
import os
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QHBoxLayout, QListWidget, QMessageBox, QProgressBar,
    QPushButton, QVBoxLayout, QWidget,
)

from .client import Query
from .management import label
from .play import Play
from .profiles import Profiles
from .shortcuts import Shortcuts


# Refusals after which only the unverified App Profile removal can delete the data.
UNVERIFIABLE = {"profile-ownership-unknown", "retained-identity", "retained-unknown", "profile-unknown"}


def identity(library):
    path, key = library["path"], library["id"]
    if not isinstance(path, str) or not os.path.isabs(path) or not isinstance(key, str) or not key:
        raise ValueError
    return path, key


class Media(QCheckBox):
    """Share the person's Music, Pictures and Videos folders read-only."""

    def __init__(self, page, cli):
        super().__init__("Share Music, Pictures and Videos (read-only)")
        self.page = page
        self.setAccessibleName("Share media folders")
        self.setToolTip("The app sees these folders in Android's own Music, Pictures and Movies folders, "
                        "and cannot change them. Takes effect the next time the app starts.")
        self.job = Query(cli, "app-config", self, cache=page.host.cache)
        self.job.completed.connect(self.saved)
        self.clicked.connect(self.change)

    def select(self):
        row = self.page.row
        self.setVisible(bool(row and row["state"] == "ready"))
        self.setChecked(bool(row and row.get("media_shared") is True))
        self.controls()

    def controls(self):
        self.setEnabled(bool(self.page.ready and self.page.row and not self.job.busy))

    def change(self, checked):
        row = self.page.row
        if not row or self.job.busy:
            return
        self.request = row
        self.job.start(app_args=["config", "media", row["package"], "on" if checked else "off"])
        self.controls()

    def saved(self, data, error):
        host = self.page.host
        if host.closing:
            host.settled()
            return
        row = self.request
        if error or data.get("status") != "ok" or data.get("package") != row["package"]:
            self.page.message.setText(error or data.get("message") or "The setting was not changed.")
        else:
            row["media_shared"] = data.get("media_shared") is True
            self.page.message.setText("Media folders {} the next time the app starts.".format(
                "are shared" if row["media_shared"] else "stop being shared"))
        if row is self.page.row:
            self.select()


class Applications(QWidget):
    def __init__(self, host, cli):
        super().__init__()
        self.host = host
        self.job = Query(cli, "app-install", self, cache=host.cache)
        self.job.completed.connect(self.received)
        self.phase = None
        self.args = []
        self.uncertain = False
        self.selected = None
        self.row = None
        self.ready = False
        self.can_stop = False
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(label("Applications", True), 1)
        self.add = QPushButton("Import application")
        self.add.clicked.connect(self.choose)
        top.addWidget(self.add)
        layout.addLayout(top)
        self.library = label()
        layout.addWidget(self.library)
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        self.items = QListWidget()
        self.items.setWordWrap(True)
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.items.setAccessibleName("Library applications")
        self.items.currentRowChanged.connect(self.show_details)
        body.addWidget(self.items, 2)
        self.details = QVBoxLayout()
        body.addLayout(self.details, 3)
        self.name = label("", True)
        self.description = label()
        self.details.addWidget(self.name)
        self.details.addWidget(self.description)
        self.play = Play(self, cli)
        self.details.addWidget(self.play)
        self.media = Media(self, cli)
        self.details.addWidget(self.media)
        self.shortcuts = Shortcuts(self)
        self.details.addWidget(self.shortcuts)
        self.profiles = Profiles(self)
        self.details.addWidget(self.profiles)
        self.details.addStretch()
        actions = QHBoxLayout()
        self.update_app = QPushButton("Update application")
        self.update_app.clicked.connect(lambda: self.choose(True))
        actions.addWidget(self.update_app)
        self.remove = QPushButton("Uninstall")
        self.remove.clicked.connect(self.uninstall)
        actions.addWidget(self.remove)
        self.details.addLayout(actions)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        layout.addWidget(self.progress)
        self.message = label()
        layout.addWidget(self.message)
        self.clear()

    def clear(self):
        self.controls(False)
        self.library.setText("Reading Android Library…")
        self.target = None
        self.profiles.data = None
        self.shortcuts.entries.clear()
        self.rows = []
        self.items.clear()
        self.show_details(-1)
        if not self.uncertain and not self.play.pid:
            self.message.clear()

    def inventory(self, data, error):
        if error:
            self.library.setText(error)
            return
        try:
            target = identity(data["library"])
            rows = data["apps"]
            if data["library"]["state"] != "ready" or not isinstance(rows, list):
                raise ValueError
            for row in rows:
                if not isinstance(row["package"], str) or not row["package"] or not isinstance(row["state"], str):
                    raise ValueError
                if row["state"] == "ready":
                    records = row.get("android_installation", {}).get("records", [])
                    if (not row["stored"]["revision"] or not isinstance(row.get("candidate", {}), dict)
                            or not isinstance(records, list) or not all(isinstance(r, dict) for r in records)):
                        raise ValueError
        except (KeyError, TypeError, ValueError, AttributeError):
            self.library.setText("Incomplete Library inventory. Refresh or check the CLI version.")
            return
        self.target, self.rows = target, rows
        if self.play.scanned != target:
            self.play.active = {}
        self.play.scan()
        self.library.setText(target[0])
        self.append_retained()
        if not rows:
            self.description.setText("No applications in this Library.")
            return
        index = 0
        for i, row in enumerate(rows):
            self.items.addItem(str(row.get("name") or row["package"]))
            if row["package"] == self.selected:
                index = i
        self.items.setCurrentRow(index)

    def append_retained(self):
        present = {r["package"] for r in self.rows}
        for package in sorted(self.profiles.retained() - present):
            self.rows.append(dict(package=package, state="retained", name="Saved data · " + package))

    def profile_inventory(self, data, error):
        self.profiles.inventory(data)
        if self.target is not None:
            self.append_retained()
            for row in self.rows[self.items.count():]:
                self.items.addItem(row["name"])
                if row["package"] == self.selected or self.items.currentRow() < 0:
                    self.items.setCurrentRow(self.items.count() - 1)
            self.profiles.select()

    def show_details(self, index):
        self.row = self.rows[index] if 0 <= index < len(self.rows) else None
        self.name.clear()
        self.description.clear()
        row = self.row
        if row:
            self.selected = row["package"]
            self.name.setText(str(row.get("name") or self.selected))
            if row["state"] == "ready":
                stored = row["stored"]
                version = stored.get("version_name") or stored.get("version_code") or "Unknown"
                lines = [self.selected, f"Library version  {version}"]
                records = (row.get("android_installation") or {}).get("records", [])
                if any(r.get("freshness") == "matches-stored-revision" for r in records):
                    lines.append("Android installation recorded for this version.")
                candidate = row.get("candidate") or {}
                if candidate.get("state") == "pending":
                    release = candidate.get("version_name")
                    if not release or release == version:
                        release = candidate.get("version_code")
                    lines.append(f"Update {release} staged. Android will try it on next launch.")
                elif candidate.get("state") == "rejected":
                    lines.append("Android rejected the staged update.")
                elif candidate.get("state") == "damaged":
                    lines.append("The staged update needs attention.")
                self.description.setText("\n".join(lines))
            elif row["state"] == "retained":
                self.name.setText("Saved data")
                self.description.setText(f"{self.selected}\nApplication uninstalled.")
            else:
                self.description.setText(f"{self.selected}\n\n{row.get('message') or row['state']}")
        self.play.select()
        self.media.select()
        self.profiles.select()
        self.controls(self.can_stop)

    def controls(self, ready):
        self.can_stop = ready
        self.items.setEnabled(ready)
        ready = ready and not self.play.pid and self.selected not in self.play.active
        self.ready = ready
        self.progress.setVisible(self.phase in ("preview", "execute"))
        self.add.setEnabled(ready and self.target is not None)
        self.play.controls()
        self.media.controls()
        self.shortcuts.controls()
        self.profiles.controls()
        installed = bool(self.row and self.row["state"] != "retained")
        self.remove.setVisible(installed)
        self.update_app.setVisible(installed)
        self.update_app.setEnabled(bool(ready and installed and self.row["state"] == "ready"))
        self.remove.setEnabled(bool(ready and self.row and self.row["state"] == "ready"))

    def choose(self, update=False):
        if not self.add.isEnabled():
            return
        self.phase = "choose"
        self.host.management.controls()
        path, _ = QFileDialog.getOpenFileName(
            self, "Update application" if update else "Import application", "", "Android packages (*.apk *.apkm *.xapk *.zip)",
            options=QFileDialog.Option.DontUseNativeDialog)
        if path:
            self.preview(["update" if update else "install", path])
        else:
            self.finish("")

    def uninstall(self):
        if self.remove.isEnabled():
            self.preview(["uninstall", self.row["package"], "--keep-data"])

    def preview(self, args):
        self.args = args
        self.phase = "preview"
        self.message.setText("Checking the requested change…")
        self.host.management.controls()
        self.job.start(app_args=args if args[0] == "profile" else [*args, "--dry-run"])

    def finish(self, text):
        self.phase = None
        self.message.setText(text)
        self.host.settled()

    def received(self, data, error):
        if self.args[0] == "stop":
            if error or data.get("status") != "ok" or data.get("stopped") != [self.play.stopping]:
                self.finish(error or data.get("message") or "Could not confirm that the application stopped.")
                self.play.scan()
            else:
                self.refresh_after("Stop requested.")
            return
        executing = self.phase == "execute"
        try:
            if error:
                raise ValueError
            if data["status"] != "ok":
                if executing and (data["status"] == "error" or data["reason"] in
                                  ("outcome-unknown", "menu-cleanup-incomplete")):
                    raise ValueError
                if (not executing and self.args[:2] == ["profile", "remove"] and "--unverified" not in self.args
                        and self.profiles.pending[0] in ("canonical", "retained") and data["reason"] in UNVERIFIABLE):
                    # No checked removal applies. Preview the unverified deletion instead (decision 193).
                    self.preview(["profile", "remove", self.profiles.pending[1]["package"], "canonical", "--unverified"])
                    return
                if (not executing and self.args[:2] == ["steam", "add"] and "--steam-account" not in self.args
                        and data["reason"] == "steam-account"):
                    account = self.shortcuts.choose_account(data)
                    if account is None:
                        self.finish("Cancelled. No application was changed.")
                    else:
                        self.preview([*self.args, "--steam-account", account])
                    return
                self.finish(self.refusal_text(data))
                return
            if executing:
                self.completed(data)
            else:
                self.confirmed = data
                self.review(data)
        except (KeyError, TypeError, ValueError, AttributeError):
            if executing:
                self.uncertain = True
                self.finish("Outcome unknown. Refresh and check the Library before reopening Leptron. "
                            + (error or data.get("message", "")))
            else:
                self.finish(error or "The Library or preview changed. Refresh and check your CLI version.")

    def refusal_text(self, data):
        if "--unverified" in self.args and data["reason"] in ("runtime-unavailable", "runtime-capability"):
            return "Deleting this older data needs a newer Lepton Runtime."
        if self.args[0] == "uninstall" and data["reason"] == "profile-ownership-unknown":
            return ("This app's saved data cannot be verified, so it cannot be kept. "
                    "Delete its App Profile first, then uninstall.")
        return data["message"]

    def review(self, data):
        if self.args[0] in ("steam", "menu"):
            if identity(data["library"]) != self.target:
                raise ValueError
            self.confirm(*self.shortcuts.review(data))
            return
        if self.args[0] == "profile":
            self.confirm(*self.profiles.review(data))
            return
        package = data["package"]
        if not isinstance(package, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", package):
            raise ValueError
        extra = []
        if self.args[0] in ("install", "update"):
            update = self.args[0] == "update"
            if update and package != self.selected:
                self.finish("Choose an update for " + self.selected + ".")
                return
            if update and data["state"] == "unchanged":
                self.finish("This version is already stored or staged.")
                return
            if update and data["current_revision"] != self.row["stored"]["revision"]:
                raise ValueError
            if update and data["same_version_replacement"]:
                self.finish("Replacing a different file with the same version requires the CLI.")
                return
            digest = data["plan"]
            if (identity(data["library"]) != self.target or data["state"] != ("would-stage" if update else "would-install")
                    or type(data["version_code"]) is not int
                    or data["signature_verification"] not in ("verified", "unverified")):
                raise ValueError
            title = "Import application"
            text = f"Import {package} (version code {data['version_code']})?"
            note = f"{self.args[1]}\n\nAndroid Library\n{self.target[0]}\n\n"
            if data["signature_verification"] == "unverified":
                note += "The signature could not be verified. Only import files from a source you trust."
                extra.append("--accept-unverified")
                action = "Import unverified"
            else:
                note += "Package signature verified."
                action = "Import"
            if update:
                title = "Update application"
                text = f"Stage {package} (version code {data['version_code']})?"
                note = note.replace("Only import files", "Only stage files")
                note += "\n\nAndroid will try the update on the next launch."
                if data["replaces_candidate"]:
                    note += " This replaces the staged update."
                action = "Stage unverified" if extra else "Stage update"
        else:
            digest = data["digest"]
            plan = data["plan"]
            if (data["state"] != "planned" or plan["action"] != "uninstall"
                    or package != self.args[1] or plan["package"] != package
                    or (plan["library"], plan["id"]) != self.target
                    or plan["revision"]["revision"] != self.row["stored"]["revision"]
                    or data["other_data"] != [] or not isinstance(data["summary"], list)):
                raise ValueError
            title = "Uninstall application"
            text = f"Uninstall {package}?"
            note = f"Application data will be kept.\n{self.target[0]}\n\n" + "\n".join(data["summary"][2:])
            action = "Uninstall"
        self.confirm(digest, title, text, note, action, extra)

    def confirm(self, digest, title, text, note, action, extra=()):
        if not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError
        self.phase = "confirm"
        self.host.management.controls()
        box = QMessageBox(self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setWindowTitle(title)
        box.setText(text)
        box.setInformativeText(note)
        accept = box.addButton(action, QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
        box.exec()
        box.deleteLater()
        if box.clickedButton() != accept:
            self.finish("Cancelled. No application was changed.")
            return
        self.phase = "execute"
        self.message.setText("Applying the confirmed change. Please keep Leptron open.")
        self.host.management.controls()
        args = [*self.args, *extra]
        if self.args[0] != "steam":
            args.append("--yes")
        self.job.start(app_args=[*args, "--expect", digest], digest=digest)

    def completed(self, data):
        if self.args[0] in ("steam", "menu"):
            self.refresh_after(self.shortcuts.completed(data))
            return
        if self.args[0] == "profile":
            self.refresh_after(self.profiles.completed(data))
            return
        package = self.confirmed["package"]
        if data["package"] != package or data["plan"] != self.confirmed["plan"]:
            raise ValueError
        if self.args[0] in ("install", "update"):
            update = self.args[0] == "update"
            if (data["state"] != ("staged" if update else "stored") or identity(data["library"]) != self.target
                    or data["signature_verification"] != self.confirmed["signature_verification"]):
                raise ValueError
            self.selected = package
            message = ("Update staged." if update else
                       f"Imported {package}. Android installs it on first launch.")
        else:
            if data["state"] != "applied" or data["other_data"] != []:
                raise ValueError
            self.play.choice = None
            message = f"Uninstalled {package}. Application data was kept."
        self.refresh_after(message)

    def refresh_after(self, message):
        self.phase = None
        self.host.reload()
        self.message.setText(message)
