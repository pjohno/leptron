# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""First-run Android Library choice. Only the CLI creates or selects a Library."""
import os

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLineEdit, QProgressBar,
    QPushButton, QVBoxLayout, QWidget,
)

from .client import Query
from .management import label

REASONS = {
    "occupied-location": "This folder is not empty. Choose an empty folder, or select it as an existing Library.",
    "invalid-library": "This folder is not an Android Library. Choose the folder that contains the Library.",
}


def folder_dialog(parent, title, start):
    return QFileDialog.getExistingDirectory(
        parent, title, start,
        QFileDialog.Option.ShowDirsOnly | QFileDialog.Option.DontUseNativeDialog)


def empty(folder):
    try:
        return not os.listdir(folder)
    except OSError:
        return False


class CreateDialog(QDialog):
    def __init__(self, parent, default):
        super().__init__(parent)
        self.setWindowTitle("Create a new Android Library")
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        layout.addWidget(label("Leptron creates the Library folder. An existing folder must be empty."))
        row = QHBoxLayout()
        self.path = QLineEdit(default)
        self.path.setAccessibleName("Library location")
        row.addWidget(self.path, 1)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.browse)
        row.addWidget(browse)
        layout.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.create = buttons.addButton("Create Library", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.path.textChanged.connect(lambda _: self.create.setEnabled(bool(self.location())))
        self.create.setEnabled(bool(self.location()))

    def location(self):
        path = os.path.expanduser(self.path.text().strip())
        return os.path.normpath(path) if os.path.isabs(path) else ""

    def browse(self):
        start = os.path.dirname(self.location()) or os.path.expanduser("~")
        folder = folder_dialog(self, "Choose where to create the Library", start)
        if folder:
            self.path.setText(folder if empty(folder) else os.path.join(folder, "Android_Library"))


class LibrarySetup(QWidget):
    def __init__(self, host, cli):
        super().__init__()
        self.host = host
        self.job = Query(cli, "app-library", self, cache=host.cache)
        self.job.completed.connect(self.received)
        self.phase = None
        self.ready = False
        self.found = []
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.addWidget(label("Android Library", True))
        layout.addWidget(label("Leptron keeps your Android applications and their saved data in an "
                               "Android Library. Choose one to continue."))
        self.found_box = QVBoxLayout()
        layout.addLayout(self.found_box)
        self.select = QPushButton("Select an existing Android Library…")
        self.select.clicked.connect(self.choose_existing)
        layout.addWidget(self.select)
        self.create = QPushButton("Create a new Android Library…")
        self.create.clicked.connect(self.choose_new)
        layout.addWidget(self.create)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        layout.addWidget(self.progress)
        self.message = label()
        layout.addWidget(self.message)
        layout.addStretch()
        self.controls(False)

    def inventory(self, data):
        while self.found_box.count():
            self.found_box.takeAt(0).widget().deleteLater()
        self.found = []
        duplicates = data.get("duplicate_ids") or []
        for entry in data.get("candidates") or []:
            if (isinstance(entry, dict) and entry.get("state") == "ready"
                    and isinstance(entry.get("path"), str) and os.path.isabs(entry["path"])):
                button = QPushButton("Use " + entry["path"])
                button.setToolTip("Found an Android Library at this location.")
                button.clicked.connect(lambda _=False, path=entry["path"]: self.run(["use", path]))
                self.found_box.addWidget(button)
                self.found.append(button)
        if duplicates and self.found:
            self.found_box.addWidget(label("Several locations have the same Library identity. "
                                           "Check the paths before selecting one."))
        self.controls(self.ready)

    def controls(self, ready):
        self.ready = ready
        enabled = ready and not self.phase
        for button in (self.select, self.create, *self.found):
            button.setEnabled(enabled)
        self.progress.setVisible(self.phase == "execute")

    def begin(self, phase):
        self.phase = phase
        self.host.management.controls()

    def finish(self, text):
        self.phase = None
        self.message.setText(text)
        self.host.settled()

    def choose_existing(self):
        if not self.select.isEnabled():
            return
        self.begin("choose")
        path = folder_dialog(self, "Select an existing Android Library", os.path.expanduser("~"))
        if path:
            self.run(["use", path])
        else:
            self.finish("")

    def choose_new(self):
        if not self.create.isEnabled():
            return
        self.begin("choose")
        dialog = CreateDialog(self, os.path.join(os.path.expanduser("~"), "Android_Library"))
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        path = dialog.location()
        dialog.deleteLater()
        if accepted and path:
            self.run(["create", path])
        else:
            self.finish("")

    def run(self, args):
        self.args = args
        self.message.setText("Creating the Android Library…" if args[0] == "create"
                             else "Selecting the Android Library…")
        self.begin("execute")
        self.job.start(app_args=["library", *args])

    def received(self, data, error):
        try:
            if error:
                raise ValueError
            if data["status"] != "ok":
                self.finish(REASONS.get(data["reason"], data["message"]))
                return
            library = data["library"]
            if (library["state"] != "ready" or not isinstance(library["path"], str)
                    or not os.path.isabs(library["path"])):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            self.finish("Could not confirm the Library selection. Refresh to check it. " + error)
            return
        self.phase = None
        self.message.clear()
        self.host.reload(starting=True)
