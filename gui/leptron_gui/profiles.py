# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Selected application data: checked profile or backup deletion, and
restoring a backup."""
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from .management import label


def usage(size):
    if type(size) is not int or size < 0:
        return "Size unknown"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{size} B"
        size /= 1024


class Profiles(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.data = None
        self.entries = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.summary = label()
        layout.addWidget(self.summary)
        bar = QHBoxLayout()
        self.choices = QComboBox()
        self.choices.setAccessibleName("Profiles and backups")
        self.choices.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.restore = QPushButton("Restore…")
        self.restore.setToolTip("Put the game's data back as it was in this backup. Its current data is kept "
                                "as a new backup.")
        self.restore.clicked.connect(lambda: self.preview("restore"))
        self.delete = QPushButton("Delete…")
        self.delete.clicked.connect(lambda: self.preview("delete"))
        self.choices.currentIndexChanged.connect(self.controls)
        self.action = "delete"
        bar.addWidget(self.choices, 1)
        bar.addWidget(self.restore)
        bar.addWidget(self.delete)
        layout.addLayout(bar)
        self.search = QPushButton("Search for old data")
        self.search.setToolTip("Look for data that older launches (Steam or 'leptron run' before the Library) "
                               "left outside the Library, for every app. With many apps this takes a while.")
        self.search.clicked.connect(self.find_other)
        layout.addWidget(self.search, alignment=Qt.AlignmentFlag.AlignLeft)

    def inventory(self, data):
        self.data = None
        try:
            if (not isinstance(data["profiles"], list)
                    or data["backups"] is not None and not isinstance(data["backups"], list)):
                return
            for item in data["profiles"] + (data["backups"] or []):
                if not isinstance(item["package"], str):
                    return
            self.data = data
        except (KeyError, TypeError):
            pass

    def find_other(self):
        query = self.page.host.queries[3]
        if query.busy or not self.search.isEnabled():
            return
        # Kept for this window: later refreshes include old data too.
        query.extra = ["--other"]
        self.summary.setText("Searching for old data…")
        self.search.setEnabled(False)
        query.start()

    def matches(self):
        lib = (self.data or {}).get("library")
        return isinstance(lib, dict) and (lib.get("path"), lib.get("id")) == self.page.target

    def retained(self):
        if not self.matches():
            return set()
        return {i["package"] for i in self.data["profiles"] + (self.data["backups"] or [])}

    def select(self):
        self.choices.clear()
        self.entries = []
        row = self.page.row
        self.setVisible(bool(row))
        self.summary.setText("Profile information unavailable")
        if row and self.matches():
            for item in self.data["profiles"]:
                if item["package"] == row["package"]:
                    self.add(item, item.get("kind"))
            count = len(self.entries)
            backups = self.data["backups"]
            for item in backups or []:
                if item["package"] == row["package"]:
                    self.add(item, "backup")
            total = str(len(self.entries) - count) if backups is not None else "unknown"
            self.summary.setText(f"Profiles  {count}     Backups  {total}")
        self.search.setVisible(bool(row))
        self.choices.setVisible(bool(self.entries))
        self.delete.setVisible(bool(self.entries))
        self.restore.setVisible(any(kind == "backup" for kind, _ in self.entries))
        self.controls()

    def add(self, item, kind):
        title = {"canonical": "App Profile", "retained": "Retained profile",
                 "backup": "Backup", "other": "Other data"}.get(kind, "Unverified profile")
        if kind == "backup":
            title += " " + str(item.get("time") or item.get("id"))[:16].replace("T", " ")
            if item.get("damaged"):
                title += " (damaged)"
        if kind == "other":
            title += " · " + str(item.get("origin", ""))
        self.entries.append((kind, item))
        self.choices.addItem(f"{title} · {usage(item.get('size'))}")

    def controls(self):
        searched = bool(self.data and self.data.get("other_searched") is not False)
        self.search.setText("Search again for old data" if searched else "Search for old data")
        self.search.setEnabled(bool(self.page.ready))
        index = self.choices.currentIndex()
        if index < 0:
            self.delete.setEnabled(False)
            self.restore.setEnabled(False)
            return
        kind, item = self.entries[index]
        path = item.get("path") or item.get("profile") or ""
        self.choices.setToolTip(str(item.get("reason") or "") + "\n" + str(path))
        enabled = (kind == "backup" and isinstance(item.get("id"), str) and bool(item["id"]) or
                   kind in ("canonical", "retained", "other") and item.get("state") == "present")
        self.delete.setEnabled(bool(self.page.ready and enabled))
        restorable = kind == "backup" and isinstance(item.get("id"), str) and bool(item["id"]) and not item.get("damaged")
        self.restore.setEnabled(bool(self.page.ready and restorable))

    def preview(self, action="delete"):
        if not (self.restore if action == "restore" else self.delete).isEnabled():
            return
        self.action = action
        self.pending = self.entries[self.choices.currentIndex()]
        kind, item = self.pending
        if action == "restore":
            self.page.preview(["profile", "restore", item["id"]])
            return
        if kind == "backup":
            args = ["delete-backup", item["id"]]
        elif kind == "other":
            args = ["remove", item["profile"]]
        else:
            args = ["remove", item["package"]]
            if kind == "canonical":
                args.append("canonical")
        self.page.preview(["profile", *args])

    def review(self, data):
        kind, item = self.pending
        plan = data["plan"]
        package = item["package"]
        root, marker = self.page.target
        path = item.get("path") or item.get("profile")
        if data["state"] != "planned" or not isinstance(path, str) or not os.path.isabs(path):
            raise ValueError
        if self.action == "restore":
            return self.review_restore(data, item, package, root, marker, path)
        if kind == "backup":
            if (plan["action"] != "delete-backup" or plan["marker"] != marker or plan["target"] != path
                    or not item["id"].startswith(package + "/")):
                raise ValueError
            name = "backup"
        else:
            unverified = "--unverified" in self.page.args
            if unverified and kind not in ("canonical", "retained"):
                raise ValueError
            action = ("remove-unverified" if unverified else
                      "remove-canonical" if kind == "canonical" else "remove")
            if (plan["action"] != action or plan["package"] != package
                    or (plan["library"], plan["id"]) != (root, marker)):
                raise ValueError
            if kind == "other":
                if plan["profile"] != path:
                    raise ValueError
            elif not isinstance(plan["profile"], list) or not plan["profile"]:
                raise ValueError
            elif plan["profile"][:2] != item["identity"]:
                raise ValueError
            elif kind == "retained" and not unverified and (plan["retained"]["path"] != path
                                                            or plan["revision"] is not None):
                raise ValueError
            if unverified and (plan["profile"][2] != path or plan["ownership"] != "unverified"):
                raise ValueError
            name = "profile"
        if kind in ("canonical", "retained") and "--unverified" in self.page.args:
            return (data["digest"], "Delete unverified data",
                    f"Leptron cannot verify who made the App Profile for {package}. Delete it permanently anyway?",
                    f"{path}\n\nThis data may come from an older Lepton version. It cannot be checked, "
                    "converted or kept. All saves and shared files in it are erased. It cannot be undone. "
                    "No application will be uninstalled.", "Delete anyway")
        return (data["digest"], f"Delete {name}", f"Permanently delete this {name} for {package}?",
                f"{path}\n\nThis permanently erases the selected data. It cannot be undone. "
                "No application will be uninstalled.", "Delete permanently")

    def review_restore(self, data, item, package, root, marker, path):
        plan = data["plan"]
        if (plan["action"] != "restore-backup" or plan["backup"] != item["id"] or plan["marker"] != marker
                or plan["library"] != root or not item["id"].startswith(package + "/")):
            raise ValueError
        made = str(item.get("time") or "")[:16].replace("T", " ")
        note = (f"{path}\n\nThe game's data goes back to how it was when this backup was made"
                + (f" ({made} UTC)" if made else "") + ". Its current data is not lost: it is kept as a new "
                "backup, which can be restored in the same way.\n\nThe backup runs on the Lepton Runtime it was "
                "made with. If that Runtime is older, the game may offer to update its data again when it starts.")
        if any(linked.startswith("external/") for linked in item.get("linked") or []):
            note += ("\n\nThis backup shares the game's downloaded data with the current data instead of a copy. "
                     "Files the game changed since are as they are now, not as they were.")
        return (data["digest"], "Restore backup", f"Restore this backup of {package}?", note, "Restore")

    def completed(self, data):
        kind, item = self.pending
        if self.action == "restore":
            if data["status"] != "ok" or not isinstance(data.get("replaced"), str):
                raise ValueError
            return "Backup restored. The data it replaced is kept as a backup."
        if kind == "backup":
            if data["deleted"] != item["id"]:
                raise ValueError
            return "Backup deleted."
        if data["state"] != "applied" or data["plan"] != self.page.confirmed["plan"]:
            raise ValueError
        return "Profile deleted."
