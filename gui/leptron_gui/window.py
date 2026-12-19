# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Read-only Leptron and runtime views."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QLabel, QListWidget, QMainWindow, QPushButton,
    QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .client import Query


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


class Window(QMainWindow):
    def __init__(self, cli):
        super().__init__()
        self.setWindowTitle("Leptron")
        self.resize(820, 460)
        artwork = Path(__file__).resolve().parents[2] / "extra/artwork"
        theme = "dark" if self.palette().window().color().lightness() < 128 else "light"
        icon = QIcon(str(artwork / f"leptron-icon-{theme}.svg"))
        self.setWindowIcon(icon)
        body = QWidget()
        self.setCentralWidget(body)
        layout = QHBoxLayout(body)
        self.nav = QListWidget()
        self.nav.addItems(["Leptron", "Runtimes", "Applications", "Profiles"])
        self.nav.setSpacing(5)
        for index in (2, 3):
            self.nav.item(index).setFlags(Qt.ItemFlag.NoItemFlags)
        self.nav.setFixedWidth(self.nav.sizeHintForColumn(0) + 56)
        layout.addWidget(self.nav)
        right = QVBoxLayout()
        layout.addLayout(right, 1)
        self.pages = QStackedWidget()
        right.addWidget(self.pages)
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)

        about = QWidget()
        info = QVBoxLayout(about)
        logo = QLabel()
        logo.setPixmap(icon.pixmap(96, 96))
        info.addStretch()
        info.addWidget(logo, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.version = label()
        for widget in (label("Leptron", True), self.version, label(cli)):
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
            info.addWidget(widget)
        info.addStretch()
        self.pages.addWidget(about)

        runtimes = QWidget()
        inventory = QVBoxLayout(runtimes)
        inventory.addWidget(label("Installed runtimes", True))
        self.status = label()
        inventory.addWidget(self.status)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Runtime", "Status", "Location", "Path"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setStretchLastSection(True)
        inventory.addWidget(self.table, 1)
        self.details = label()
        inventory.addWidget(self.details)
        self.table.currentCellChanged.connect(self.show_details)
        self.pages.addWidget(runtimes)
        self.nav.setCurrentRow(0)

        self.refresh = QPushButton("Refresh")
        self.refresh.setShortcut(QKeySequence(QKeySequence.StandardKey.Refresh))
        self.refresh.clicked.connect(self.reload)
        right.addWidget(self.refresh, alignment=Qt.AlignmentFlag.AlignRight)
        self.queries = [Query(cli, "version", self), Query(cli, "runtimes", self)]
        self.queries[0].completed.connect(self.show_version)
        self.queries[1].completed.connect(self.show_inventory)
        self.closing = False
        self.reload()

    def reload(self):
        self.refresh.setEnabled(False)
        self.version.setText("Loading CLI version…")
        self.status.setText("Looking for installed runtimes…")
        self.table.setRowCount(0)
        self.details.clear()
        for query in self.queries:
            query.start()

    def settled(self):
        if not any(q.busy for q in self.queries):
            if self.closing:
                self.close()
            else:
                self.refresh.setEnabled(True)

    def show_version(self, version, error):
        self.version.setText(error or f"CLI version {version}")
        self.settled()

    def show_inventory(self, data, error):
        if error:
            self.status.setText("Discovery failed. " + error)
        else:
            self.rows = data["runtimes"]
            notes = [n["message"] for n in data["notes"]]
            if data["steam"].get("problem"):
                notes.append(str(data["steam"]["problem"]))
            if not self.rows:
                notes.insert(0, "No runtimes reported." if data["notes"] else "No installed runtimes found.")
            self.status.setText("\n".join(notes))
            self.table.setRowCount(len(self.rows))
            for i, row in enumerate(self.rows):
                name = row.get("version") or row.get("tool_id") or row.get("display_name") or "Unknown"
                state = {"attention": "Needs attention", "older": "Older"}.get(
                    row["state"], row["state"].capitalize())
                if row["duplicate"]:
                    state += " (duplicate)"
                place = "Steam" if row["place"] == "steam" else row["place"].capitalize()
                for j, value in enumerate((name, state, place, row["path"])):
                    item = QTableWidgetItem(str(value))
                    self.table.setItem(i, j, item)
            self.table.resizeColumnsToContents()
            if self.rows:
                self.table.setCurrentCell(0, 0)
        self.settled()

    def show_details(self, index, *_):
        if index >= 0:
            row = self.rows[index]
            self.details.setText("\n".join(str(s) for s in
                                          (row["path"], row.get("message") or row.get("reason")) if s))

    def closeEvent(self, event):
        busy = [q for q in self.queries if q.busy]
        if busy:
            event.ignore()
            self.closing = True
            for query in busy:
                query.abort("Window closed.")
        else:
            event.accept()
