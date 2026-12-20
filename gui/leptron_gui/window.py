# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Leptron management and runtime inventory."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QKeySequence
from PySide6.QtWidgets import (
    QHBoxLayout, QListWidget, QMainWindow, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .client import Query
from .management import Management
from .runtimes import Runtimes


class Window(QMainWindow):
    def __init__(self, cli):
        super().__init__()
        self.setWindowTitle("Leptron")
        self.resize(min(820, self.screen().availableGeometry().width() - 32), 460)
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

        self.management = Management(self, cli, icon)
        self.pages.addWidget(self.management)
        self.version = self.management.version

        self.runtimes = Runtimes(self, cli)
        self.pages.addWidget(self.runtimes)
        self.status = self.runtimes.status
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
        if self.management.locked or self.management.phase or self.runtimes.phase:
            return
        self.refresh.setEnabled(False)
        self.version.setText("Loading CLI version…")
        self.status.show()
        self.status.setText("Looking for installed runtimes…")
        self.runtimes.clear()
        for query in self.queries:
            query.start()
        self.management.start("status")

    def settled(self):
        if not self.management.phase and not any(q.busy for q in self.queries):
            if self.closing:
                self.close()
            else:
                self.management.controls()

    def show_version(self, version, error):
        if not self.management.info:
            self.version.setText(error or f"CLI version {version}")
        self.settled()

    def show_inventory(self, data, error):
        self.runtimes.inventory(data, error)
        self.settled()

    def closeEvent(self, event):
        if self.runtimes.phase in ("choose", "prepare", "confirm", "execute"):
            event.ignore()
            self.nav.setCurrentRow(1)
            return
        if self.management.phase in ("execute", "confirm"):
            event.ignore()
            self.nav.setCurrentRow(0)
            return
        busy = [q for q in [*self.queries, self.management.job, self.runtimes.job] if q.busy]
        if busy:
            event.ignore()
            self.closing = True
            for query in busy:
                query.abort("Window closed.")
        else:
            event.accept()
