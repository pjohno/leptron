# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Selected Android Library. The CLI owns package inspection and changes."""
import os
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QListWidget, QMessageBox, QProgressBar,
    QPushButton, QVBoxLayout, QWidget,
)

from .client import Query
from .management import label


def identity(library):
    path, key = library["path"], library["id"]
    if not isinstance(path, str) or not os.path.isabs(path) or not isinstance(key, str) or not key:
        raise ValueError
    return path, key


class Applications(QWidget):
    def __init__(self, host, cli):
        super().__init__()
        self.host = host
        self.job = Query(cli, "app-install", self)
        self.job.completed.connect(self.received)
        self.phase = None
        self.uncertain = False
        self.selected = None
        self.row = None
        self.ready = False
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
        self.items.setAccessibleName("Library applications")
        self.items.currentRowChanged.connect(self.show_details)
        body.addWidget(self.items, 2)
        self.details = QVBoxLayout()
        body.addLayout(self.details, 3)
        self.name = label("", True)
        self.description = label()
        self.details.addWidget(self.name)
        self.details.addWidget(self.description)
        self.details.addStretch()
        self.remove = QPushButton("Uninstall")
        self.remove.clicked.connect(self.uninstall)
        self.details.addWidget(self.remove, alignment=Qt.AlignmentFlag.AlignLeft)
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
        self.rows = []
        self.items.clear()
        self.show_details(-1)
        if not self.uncertain:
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
                if row["state"] == "ready" and not row["stored"]["revision"]:
                    raise ValueError
        except (KeyError, TypeError, ValueError):
            self.library.setText("Incomplete Library inventory. Refresh or check the CLI version.")
            return
        self.target, self.rows = target, rows
        self.library.setText(target[0])
        if not rows:
            self.description.setText("No applications in this Library.")
            return
        index = 0
        for i, row in enumerate(rows):
            self.items.addItem(str(row.get("name") or row["package"]))
            if row["package"] == self.selected:
                index = i
        self.items.setCurrentRow(index)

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
                runtime = row.get("preferred_runtime")
                tool = runtime.get("tool_id") if isinstance(runtime, dict) else None
                self.description.setText(f"{self.selected}\n\nVersion  {version}\n"
                                         f"Preferred runtime  {tool or 'Default'}")
            else:
                self.description.setText(f"{self.selected}\n\n{row.get('message') or row['state']}")
        self.controls(self.ready)

    def controls(self, ready):
        self.ready = ready
        self.items.setEnabled(ready)
        self.progress.setVisible(self.phase in ("preview", "execute"))
        self.add.setEnabled(ready and self.target is not None)
        self.remove.setVisible(bool(self.row))
        self.remove.setEnabled(bool(ready and self.row and self.row["state"] == "ready"))

    def choose(self):
        if not self.add.isEnabled():
            return
        self.phase = "choose"
        self.host.management.controls()
        path, _ = QFileDialog.getOpenFileName(
            self, "Import application", "", "Android packages (*.apk *.apkm *.xapk)",
            options=QFileDialog.Option.DontUseNativeDialog)
        if path:
            self.preview(["install", path])
        else:
            self.finish("")

    def uninstall(self):
        if self.remove.isEnabled():
            self.preview(["uninstall", self.row["package"], "--keep-data"])

    def preview(self, args):
        self.args = args
        self.phase = "preview"
        self.message.setText("Checking the package and Library…")
        self.host.management.controls()
        self.job.start(app_args=[*args, "--dry-run"])

    def finish(self, text):
        self.phase = None
        self.message.setText(text)
        self.host.settled()

    def received(self, data, error):
        executing = self.phase == "execute"
        try:
            if error:
                raise ValueError
            if data["status"] != "ok":
                if executing and (data["status"] == "error" or data["reason"] in
                                  ("outcome-unknown", "menu-cleanup-incomplete")):
                    raise ValueError
                self.finish(data["message"])
                return
            if executing:
                self.completed(data)
            else:
                self.review(data)
        except (KeyError, TypeError, ValueError, AttributeError):
            if executing:
                self.uncertain = True
                self.finish("Outcome unknown. Refresh and check the Library before reopening Leptron. "
                            + (error or data.get("message", "")))
            else:
                self.finish(error or "The Library or preview changed. Refresh and check your CLI version.")

    def review(self, data):
        package = data["package"]
        if not isinstance(package, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", package):
            raise ValueError
        extra = []
        if self.args[0] == "install":
            digest = data["plan"]
            if (identity(data["library"]) != self.target or data["state"] != "would-install"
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
        self.confirmed = data
        self.phase = "execute"
        self.message.setText("Applying the confirmed change. Please keep Leptron open.")
        self.host.management.controls()
        self.job.start(app_args=[*self.args, *extra, "--yes", "--expect", digest], digest=digest)

    def completed(self, data):
        package = self.confirmed["package"]
        if data["package"] != package or data["plan"] != self.confirmed["plan"]:
            raise ValueError
        if self.args[0] == "install":
            if (data["state"] != "stored" or identity(data["library"]) != self.target
                    or data["signature_verification"] != self.confirmed["signature_verification"]):
                raise ValueError
            self.selected = package
            message = f"Imported {package}. Android installs it on first launch."
        else:
            if data["state"] != "applied" or data["other_data"] != []:
                raise ValueError
            message = f"Uninstalled {package}. Application data was kept."
        self.phase = None
        self.host.reload()
        self.message.setText(message)
