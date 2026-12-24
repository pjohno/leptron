# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Leptron management and runtime inventory."""
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon, QKeySequence
from PySide6.QtWidgets import (
    QHBoxLayout, QListWidget, QMainWindow, QProgressBar, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .applications import Applications
from .client import Query
from .launcher import InstallPage
from .library import LibrarySetup
from .management import Management, label
from .runtimes import Runtimes


def loading_page():
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.addStretch()
    layout.addWidget(label("Starting Leptron Launcher", True), alignment=Qt.AlignmentFlag.AlignHCenter)
    progress = QProgressBar()
    progress.setRange(0, 0)
    progress.setMaximumWidth(320)
    layout.addWidget(progress, alignment=Qt.AlignmentFlag.AlignHCenter)
    text = label("Looking for installed runtimes and reading your Android Library…")
    text.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    layout.addWidget(text)
    layout.addStretch(2)
    return page


class Window(QMainWindow):
    def __init__(self, cli, release=None):
        super().__init__()
        # release: the CLI carried in the AppImage, offered only when no --cli was given.
        self.release = release
        self.cli_version = None
        self.setWindowTitle("Leptron Launcher")
        self.resize(min(820, self.screen().availableGeometry().width() - 32), 460)
        artwork = Path(__file__).resolve().parents[2] / "extra/artwork"
        theme = "dark" if self.palette().window().color().lightness() < 128 else "light"
        icon = QIcon(str(artwork / f"leptron-icon-{theme}.svg"))
        self.setWindowIcon(icon)
        body = QWidget()
        self.setCentralWidget(body)
        layout = QHBoxLayout(body)
        self.nav = QListWidget()
        self.nav.addItems(["Applications", "Runtimes", "Leptron"])
        self.nav.setSpacing(5)
        self.nav.setFixedWidth(self.nav.sizeHintForColumn(0) + 56)
        layout.addWidget(self.nav)
        right = QVBoxLayout()
        layout.addLayout(right, 1)
        self.pages = QStackedWidget()
        right.addWidget(self.pages)
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        # Assistive technologies select an entry without moving the current row: follow them too.
        self.nav.itemSelectionChanged.connect(self.follow_selection)

        self.management = Management(self, cli, icon)
        # Applications slot: loading, first-run CLI and Library choices, then the Library itself.
        self.home = QStackedWidget()
        self.loading = loading_page()
        self.setup = LibrarySetup(self, cli)
        self.apps = Applications(self, cli)
        self.first_run = InstallPage(self, release) if release else None
        for page in (self.loading, self.setup, self.apps, self.first_run):
            if page:
                self.home.addWidget(page)
        self.pages.addWidget(self.home)
        self.version = self.management.version

        self.runtimes = Runtimes(self, cli)
        self.pages.addWidget(self.runtimes)
        self.pages.addWidget(self.management)
        self.status = self.runtimes.status
        self.nav.setCurrentRow(0)

        self.refresh = QPushButton("Refresh")
        self.refresh.setShortcut(QKeySequence(QKeySequence.StandardKey.Refresh))
        self.refresh.clicked.connect(lambda: self.reload())
        right.addWidget(self.refresh, alignment=Qt.AlignmentFlag.AlignRight)
        self.queries = [Query(cli, kind, self)
                        for kind in ("version", "runtimes", "apps", "profiles", "library")]
        for kind in ("menu", "steam"):
            query = Query(cli, kind, self)
            query.completed.connect(lambda data, error, key=kind: self.show_shortcuts(key, data, error))
            self.queries.append(query)
        self.waiting = []
        self.jobs = [*self.queries, self.management.command_job, self.apps.job, *(s.job for s in self.apps.switches), self.apps.play.lookup, self.apps.play.sessions,
                     self.management.job, self.management.installer, self.runtimes.job, self.setup.job]
        if self.first_run:
            self.jobs.append(self.first_run.job)
        self.queries[0].completed.connect(self.show_version)
        self.queries[1].completed.connect(self.show_inventory)
        self.queries[2].completed.connect(self.show_apps)
        self.queries[3].completed.connect(self.show_profiles)
        self.queries[4].completed.connect(self.show_library)
        self.closing = False
        self.library = None
        self.reload(starting=True)

    def installing(self):
        return bool((self.first_run and self.first_run.phase) or self.management.installer.busy)

    def follow_selection(self):
        rows = [self.nav.row(item) for item in self.nav.selectedItems()]
        if rows and rows[0] != self.nav.currentRow():
            self.nav.setCurrentRow(rows[0])

    def reload(self, starting=False):
        if (self.management.locked or self.management.phase or self.runtimes.phase or self.apps.phase
                or self.setup.phase or self.installing()):
            return
        self.cli_version = None
        if starting:
            self.home.setCurrentWidget(self.loading)
        self.library = None
        self.refresh.setEnabled(False)
        self.version.setText("Loading CLI version…")
        self.status.show()
        self.status.setText("Looking for installed runtimes…")
        self.apps.clear()
        self.runtimes.clear()
        # Runtimes first: the other queries then reuse their descriptions.
        self.waiting = self.queries[2:]
        for query in self.queries[:2]:
            query.start()
        self.management.start("status")

    def continue_loading(self):
        waiting, self.waiting = self.waiting, []
        if not self.closing:
            for query in waiting:
                query.start()

    def settled(self):
        if not self.management.phase and not self.waiting and not any(q.busy for q in self.queries):
            if self.closing:
                if not any(q.busy for q in self.jobs):
                    self.close()
            else:
                self.management.controls()
                self.present()
                # Start-up offers (a newer carried CLI, a missing command) once everything has loaded.
                QTimer.singleShot(0, self.offer_at_start)

    def offer_at_start(self):
        # One question at a time: a newer carried CLI first, then a missing command.
        self.management.offer_update()
        self.management.offer_command()

    def present(self):
        unconfigured = bool(self.library and self.library.get("state") == "unconfigured")
        if self.first_run and (self.first_run.phase or not self.cli_version):
            # No usable CLI: offer the one this Launcher carries before anything else.
            self.home.setCurrentWidget(self.first_run)
            self.nav.setCurrentRow(0)
        elif self.setup.phase or (unconfigured and not self.apps.phase):
            self.home.setCurrentWidget(self.setup)
        else:
            self.home.setCurrentWidget(self.apps)

    def show_library(self, data, error):
        # An unreadable selection report keeps the Applications page and its CLI message.
        if not error and isinstance(data.get("state"), str) and isinstance(data.get("candidates"), list):
            self.library = data
            self.setup.inventory(data)
        self.settled()

    def show_version(self, version, error):
        self.cli_version = None if error else version
        if not self.management.info:
            self.version.setText(error or f"CLI version {version}")
        self.settled()

    def installed(self):
        """The first-run installation succeeded: start again with the installed CLI."""
        self.management.relaunch()

    def show_shortcuts(self, kind, data, error):
        self.apps.shortcuts.inventory(kind, data, error)
        self.settled()

    def show_profiles(self, data, error):
        self.apps.profile_inventory(data, error)
        self.settled()

    def show_apps(self, data, error):
        self.apps.inventory(data, error)
        self.settled()

    def show_inventory(self, data, error):
        self.runtimes.inventory(data, error)
        self.continue_loading()
        self.settled()

    def closeEvent(self, event):
        if self.runtimes.phase in ("choose", "prepare", "confirm", "execute"):
            event.ignore()
            self.nav.setCurrentRow(1)
            return
        if self.apps.phase or self.setup.phase or (self.first_run and self.first_run.phase):
            event.ignore()
            self.nav.setCurrentRow(0)
            return
        if self.management.installer.busy:
            event.ignore()
            self.nav.setCurrentRow(2)
            return
        if self.management.phase in ("execute", "confirm"):
            event.ignore()
            self.nav.setCurrentRow(2)
            return
        busy = [q for q in self.jobs if q.busy]
        if busy:
            event.ignore()
            self.closing = True
            for query in busy:
                query.abort("Window closed.")
        else:
            event.accept()
