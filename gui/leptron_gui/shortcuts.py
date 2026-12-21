# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Display existing launchers and review the native CLI's shortcut plans."""
from PySide6.QtWidgets import QHBoxLayout, QInputDialog, QPushButton, QWidget


class Shortcuts(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.entries = {}
        self.buttons = {}
        bar = QHBoxLayout(self)
        bar.setContentsMargins(0, 0, 0, 0)
        for kind in ("steam", "menu"):
            button = QPushButton()
            button.clicked.connect(lambda checked=False, key=kind: self.preview(key))
            bar.addWidget(button)
            self.buttons[kind] = button

    def inventory(self, kind, data, error):
        try:
            if error or kind == "steam" and data["complete"] is not True:
                raise ValueError
            rows = data["shortcuts" if kind == "steam" else "entries"]
            if not isinstance(rows, list):
                raise ValueError
            self.entries[kind] = {row["package"] for row in rows
                                  if kind == "menu" or row.get("kind") == "library"}
        except (TypeError, ValueError, AttributeError, KeyError):
            self.entries.pop(kind, None)
        self.buttons[kind].setToolTip(error or ("" if kind in self.entries else "Shortcut inventory incomplete."))
        self.controls()

    def controls(self):
        row = self.page.row
        self.setVisible(bool(row and row["state"] == "ready"))
        for kind, button in self.buttons.items():
            exists = self.page.selected in self.entries.get(kind, ())
            name = "Steam" if kind == "steam" else "menu"
            button.setText(("Remove from " if exists else "Add to ") + name)
            button.setEnabled(self.page.ready and kind in self.entries)

    def preview(self, kind):
        package = self.page.selected
        adding = package not in self.entries[kind]
        args = [kind, "add" if adding else "remove", package]
        if adding and kind == "steam":
            selected = self.page.play.runtimes.currentData()
            if not selected:
                self.page.message.setText("Select a compatible Runtime before adding to Steam.")
                return
            args.extend(["--runtime", selected[0]])
        self.page.preview(args)

    def choose_account(self, data):
        """The Steam account ID the person picks from a steam-account refusal,
        or None when they cancel. The CLI never guesses between accounts."""
        details = data["data"]
        ids, labels = details["accounts"], details.get("account_labels") or details["accounts"]
        if (not isinstance(ids, list) or len(ids) < 2 or not isinstance(labels, list) or len(labels) != len(ids)
                or not all(isinstance(i, str) and i.isdigit() for i in ids)
                or not all(isinstance(label, str) and label for label in labels)):
            raise ValueError
        label, ok = QInputDialog.getItem(self, self.buttons["steam"].text(),
                                         "This computer's Steam has several accounts.\n"
                                         "Which Steam account should get the shortcut?", labels, 0, False)
        return ids[labels.index(label)] if ok and label in labels else None

    def review(self, data):
        kind, operation, package = self.page.args[:3]
        adding = operation == "add"
        title = self.buttons[kind].text()
        name = self.page.row.get("name") or package
        if data["state"] != "planned":
            raise ValueError
        if kind == "menu":
            if data["packages"] != [package] or data["existing"] != (not adding):
                raise ValueError
            note = ("This launcher uses the application's saved Runtime preference."
                    if adding else "Only the managed desktop menu entry and its icon will be removed.")
        elif data["package"] != package:
            raise ValueError
        elif adding:
            if data["kind"] != "library" or data["revision"] != self.page.row["stored"]["revision"]:
                raise ValueError
            note = (f"Steam account  {data['account']}\nRuntime  {data['runtime_version']}\n"
                    "Exit Steam before confirming.")
        else:
            accounts = [str(row["user"]) for row in data["removed"]]
            if not accounts:
                raise ValueError
            note = ("Remove the shortcuts and managed artwork for these Steam accounts?\n"
                    + ", ".join(accounts) + "\nExit Steam before confirming.")
        return data["digest"], title, f"{title} — {name}?", package + "\n\n" + note, title

    def completed(self, data):
        kind, operation, package = self.page.args[:3]
        adding = operation == "add"
        if kind == "menu":
            if data["state"] != "applied" or data["packages"] != [package]:
                raise ValueError
            return "\n".join(data["summary"])
        if (data["digest"] != self.page.confirmed["digest"] or data["package"] != package
                or data["state"] != ("added" if adding else "removed")):
            raise ValueError
        msg = "Added to Steam." if adding else "Removed from Steam. Application data was kept."
        return (msg + " " + str(data.get("artwork", {}).get("error") or "")).strip()
