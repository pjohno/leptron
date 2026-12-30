# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Runtime presentation. Only the native CLI prepares and executes changes."""
import os
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QGridLayout, QMessageBox, QProgressBar, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

from .client import Query
from .management import label


def removable(row, capability="runtime-remove-registered"):
    """Whether ROW's Runtime offers CAPABILITY (checked removal of itself, or
    of an older Runtime)."""
    desc = row.get("describe") or {}
    return (isinstance(desc, dict) and isinstance(desc.get("capabilities"), list)
            and capability in desc["capabilities"] and row.get("state") == "ready")


def location(place):
    return "User" if place == "standalone" else place.capitalize()


def named(row):
    """A Runtime's version, marked when it is an Android TV one."""
    name = str(row.get("version") or row.get("tool_id") or row.get("display_name") or "Unknown")
    return name + " (Android TV)" if row.get("form_factor") == "tv" else name


class InstallDialog(QDialog):
    def __init__(self, parent, releases, steam, tv=None):
        super().__init__(parent)
        self.setWindowTitle("Download official runtimes")
        self.setMinimumWidth(360)
        self.releases = {"standard": releases, "tv": tv or []}
        form = QFormLayout(self)
        self.kind = QComboBox()
        self.kind.addItem("Standard", "standard")
        self.kind.addItem("Android TV", "tv")
        self.kind.setToolTip("Android TV is for TV apps, used with a controller, remote or keyboard. "
                             "App data does not move between the two.")
        # A CLI from before Android TV releases does not list them.
        if tv is not None:
            form.addRow("Type", self.kind)
        self.versions = QComboBox()
        self.versions.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.preview = QCheckBox("Include prereleases")
        self.destination = QComboBox()
        if steam:
            self.destination.addItem("Steam", "steam")
        self.destination.addItem("User", "standalone")
        form.addRow("Version", self.versions)
        form.addRow("", self.preview)
        form.addRow("Install location", self.destination)
        self.note = label()
        form.addRow(self.note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.review = buttons.addButton("Download and review", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.kind.currentIndexChanged.connect(self.populate)
        self.preview.toggled.connect(self.populate)
        self.versions.currentIndexChanged.connect(self.describe)
        self.populate()

    def populate(self):
        self.versions.clear()
        for item in self.releases[self.kind.currentData()]:
            if self.preview.isChecked() or not item["prerelease"]:
                self.versions.addItem(item["version"].removeprefix("tv-"), item)
        self.describe()

    def describe(self):
        item = self.versions.currentData()
        self.review.setEnabled(False)
        if not item:
            text = ("No Android TV releases are published yet."
                    if self.kind.currentData() == "tv" and not self.releases["tv"]
                    else "No releases available for this selection.")
        elif item["installed"]:
            text = "This version is already installed."
        elif not item["signed"]:
            text = "This release has no signature. Choose a signed version."
        else:
            size = f'{item["size"] / 1e6:.1f} MB' if item.get("size") else "Size unknown"
            text = f"{size} · You’ll confirm after verification. Existing versions stay installed."
            self.review.setEnabled(True)
        self.note.setText(text)


class FileDialog(QDialog):
    """Where to install a Runtime bundle file. The CLI verifies the bundle
    (checksums, and the signature when there is one) before installing."""

    def __init__(self, parent, path, steam):
        super().__init__(parent)
        self.setWindowTitle("Install runtime from file")
        self.setMinimumWidth(360)
        form = QFormLayout(self)
        name = label(os.path.basename(path))
        name.setToolTip(path)
        form.addRow("Bundle", name)
        self.destination = QComboBox()
        if steam:
            self.destination.addItem("Steam", "steam")
        self.destination.addItem("User", "standalone")
        form.addRow("Install location", self.destination)
        form.addRow(label("Leptron checks the bundle before installing it. Existing versions stay installed."))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        buttons.addButton("Install", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)


class Runtimes(QWidget):
    def __init__(self, host, cli):
        super().__init__()
        self.host = host
        self.job = Query(cli, "runtime-available", self)
        self.job.completed.connect(self.received)
        self.phase = None
        self.uncertain = False
        self.operations = []
        self.steam = False
        outer = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(label("Installed runtimes", True), 1)
        self.install = QPushButton("Download official runtimes")
        self.install.clicked.connect(self.browse)
        top.addWidget(self.install)
        self.from_file = QPushButton("Install runtime from file")
        self.from_file.clicked.connect(self.choose_file)
        top.addWidget(self.from_file)
        outer.addLayout(top)
        self.status = label()
        outer.addWidget(self.status)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        outer.addWidget(self.scroll, 1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        outer.addWidget(self.progress)
        self.message = label()
        outer.addWidget(self.message)
        self.diagnostic = QPushButton("Details…")
        self.diagnostic.clicked.connect(self.show_error)
        outer.addWidget(self.diagnostic, alignment=Qt.AlignmentFlag.AlignLeft)
        self.report("")
        self.clear()

    def report(self, text, detail=""):
        self.message.setText(text)
        self.message.setVisible(bool(text))
        self.error = detail
        self.diagnostic.setVisible(bool(detail))

    def show_error(self):
        box = QMessageBox(self)
        box.setWindowTitle("Runtime details")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(self.error)
        box.exec()
        box.deleteLater()

    def controls(self, ready):
        self.progress.setVisible(self.phase in ("available", "prepare", "execute", "file"))
        enabled = ready and not self.uncertain
        self.install.setEnabled(enabled and "install-signed" in self.operations)
        # A bundle file uses the CLI's plain install: it verifies, then installs.
        self.from_file.setEnabled(enabled and bool(self.operations))
        for button in self.buttons:
            button.setEnabled(enabled and "remove-registered" in self.operations)

    def clear(self):
        self.buttons = []
        self.rows = []
        self.operations = []
        body = QWidget()
        self.grid = QGridLayout(body)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, 1)
        self.grid.setVerticalSpacing(12)
        self.scroll.setWidget(body)
        self.controls(False)

    def inventory(self, data, error):
        if error:
            self.status.setText("Discovery failed. " + error)
            return
        rows = data["runtimes"]
        self.rows = rows
        ops = data.get("runtime_operations")
        self.operations = ops if isinstance(ops, list) else []
        self.steam = data["steam"].get("state") == "found"
        notes = [n["message"] for n in data["notes"]]
        if data["steam"].get("problem"):
            notes.append(str(data["steam"]["problem"]))
        if not rows:
            notes.insert(0, "No runtimes reported." if data["notes"] else "No installed runtimes found.")
        if not self.operations:
            notes.append("Update the Leptron CLI to manage runtimes.")
        self.status.setText("\n".join(notes))
        self.status.setVisible(bool(notes))
        for i, row in enumerate(rows):
            name = named(row)
            version = label(name)
            version.setToolTip(row["path"])
            self.grid.addWidget(version, i * 2, 0)
            installed = label(location(row["place"]))
            installed.setToolTip("Installed location · " + row["path"])
            self.grid.addWidget(installed, i * 2, 1)
            button = QPushButton("Remove")
            button.setAccessibleName(f"Remove {name} ({location(row['place'])})")
            button.setEnabled(False)
            button.clicked.connect(lambda checked=False, entry=row: self.remove(entry))
            self.grid.addWidget(button, i * 2, 2)
            self.buttons.append(button)
            if row["duplicate"] or row["state"] != "ready":
                status = "Duplicate tool ID" if row["duplicate"] else row["state"].capitalize()
                note = row.get("message") or row.get("reason") or ""
                self.grid.addWidget(label(f"{status} · {row['path']}\n{note}".strip()), i * 2 + 1, 0, 1, 3)

    def browse(self):
        if self.install.isEnabled():
            self.run("available", ["available", "--prereleases"], "Checking available versions…")

    def choose_file(self):
        if not self.from_file.isEnabled():
            return
        self.phase = "choose"
        self.host.management.controls()
        path, _ = QFileDialog.getOpenFileName(self, "Install runtime from file", "",
                                              "Lepton Runtime bundles (*.tar.gz)",
                                              options=QFileDialog.Option.DontUseNativeDialog)
        if not path:
            self.finish()
            return
        dialog = FileDialog(self, path, self.steam)
        if dialog.exec():
            self.run("file", ["install", os.path.abspath(path), "--" + dialog.destination.currentData()],
                     "Checking and installing the runtime. Please wait and keep Leptron open. "
                     "This could take several minutes.")
        else:
            self.finish()
        dialog.deleteLater()

    def unsigned(self, data):
        """The bundle is intact but has no signature: install only if the person trusts it."""
        self.phase = "confirm"
        self.host.management.controls()
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Unsigned runtime")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText("This runtime is not signed, so Leptron cannot prove who made it.")
        box.setInformativeText(self.args[1] + "\n\nIts checksums show it is not damaged. "
                               "Install it only if you trust where it came from.")
        accept = box.addButton("Install anyway", QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
        box.exec()
        box.deleteLater()
        if box.clickedButton() != accept:
            self.finish("Cancelled. No installation was changed.")
            return
        self.run("file", [*self.args, "--accept-unsigned"],
                 "Checking and installing the runtime. Please wait and keep Leptron open. "
                 "This could take several minutes.")

    def file_installed(self, data):
        installed, entry = data["installed"], data.get("runtime") or {}
        if data["dry_run"] is not False or not os.path.isabs(installed["root"]):
            raise ValueError
        name = named(entry) if entry.get("version") else str(installed.get("tool_id")
                                                             or os.path.basename(installed["root"]))
        text = f"Runtime {name} installed."
        check = data.get("check")
        if check and check.get("status") != "ok":
            text += " Its check did not pass: " + str(check.get("message") or check.get("reason"))
        if data.get("older"):
            text += (" It is an older runtime: Steam games can use it, but Library apps need runtime 0.5.0 "
                     "or later.")
        if self.args[2] == "--steam":
            text += " Restart Steam to refresh its compatibility tools."
        self.finish(text, refresh=True)

    def remove(self, row):
        if self.phase or self.uncertain or not self.host.refresh.isEnabled():
            return
        # An older runtime (v0.4.x) is removed by its own removal tool.
        if row.get("state") != "older" and not (
                removable(row) or any(other is not row and removable(other, "runtime-remove-other")
                                      for other in self.rows)):
            self.report("This runtime is too old to remove itself. Install a newer runtime, which can remove it; "
                        "until then it stays installed.")
            return
        if not row.get("root") or row["root"] != row["path"]:
            self.report("This installation has no unique managed location. It will stay installed.")
            return
        self.row = row
        self.run("prepare", ["remove", row["root"]], "Checking whether this runtime can be removed…")

    def run(self, phase, args, text, digest=None):
        self.phase = phase
        self.args = args
        self.report(text)
        self.host.management.controls()
        request = list(args)
        if digest:
            request.extend(["--yes", "--expect", digest])
        elif phase == "prepare":
            request.append("--prepare" if args[0] == "install" else "--dry-run")
        self.job.start(runtime_args=request, digest=digest)

    def finish(self, text="", detail="", refresh=False):
        self.phase = None
        self.report(text, detail)
        if refresh:
            self.host.reload()
        else:
            self.host.settled()

    def received(self, data, error):
        if self.host.closing:
            self.finish()
            return
        executing = self.phase in ("execute", "file")
        if (self.phase == "file" and not error and data["status"] == "confirmation-required"
                and data.get("reason") == "unsigned" and "--accept-unsigned" not in self.args):
            self.unsigned(data)
            return
        if error or data["status"] != "ok":
            reason = (data or {}).get("reason")
            detail = error or data["message"]
            if executing and (error or reason == "outcome-unknown" or data["status"] == "error"):
                self.unknown(detail)
            else:
                self.finish(detail, str(reason or error))
            return
        try:
            if self.phase == "available":
                self.choose(data["releases"], data.get("tv_releases"))
            elif self.phase == "file":
                self.file_installed(data)
            elif executing:
                self.completed(data)
            else:
                self.confirm(data)
        except (KeyError, TypeError, ValueError, AttributeError):
            if executing:
                self.unknown("The result did not match the confirmed operation.")
            else:
                self.finish("Incomplete or changed CLI response. Refresh and review again.")

    def unknown(self, detail):
        self.uncertain = True
        self.finish("Outcome unknown. Check installed runtimes and Steam registration before retrying. "
                    "Changes are disabled until you reopen Leptron.", detail)

    def choose(self, releases, tv=None):
        if not isinstance(releases, list) or not (tv is None or isinstance(tv, list)) or any(
                not isinstance(r["version"], str)
                or not re.fullmatch(prefix + r"v?\d+\.\d+\.\d+[-.\w]*", r["version"])
                or not all(isinstance(r[k], bool) for k in ("prerelease", "installed", "signed"))
                or type(r["size"]) is not int or not 0 <= r["size"] < 2**63 for prefix, rows in (("", releases), ("tv-", tv or [])) for r in rows):
            raise ValueError
        self.report("")
        self.phase = "choose"
        self.host.management.controls()
        dialog = InstallDialog(self, releases, self.steam, tv)
        if not dialog.exec() or not dialog.review.isEnabled():
            self.finish()
        else:
            self.run("prepare", ["install", dialog.versions.currentData()["version"], "--" + dialog.destination.currentData()],
                     "Downloading and verifying the runtime…")
        dialog.deleteLater()

    def confirm(self, data):
        plan = data["plan"]
        digest = data["digest"]
        root = plan["root" if self.args[0] == "install" else "runtime"]
        if (data["state"] != "planned" or not re.fullmatch("[0-9a-f]{64}", digest)
                or not isinstance(root, str) or not os.path.isabs(root)
                or not isinstance(plan["tool_id"], str) or not plan["tool_id"]
                or (plan["registration"] is not None and not os.path.isabs(plan["registration"]))):
            raise ValueError
        if self.args[0] == "install":
            action = "Install"
            version = self.args[1]
            shown = version.removeprefix("tv-")
            name = named({"version": shown, "form_factor": "tv" if shown != version else "phone"})
            layout = self.args[2][2:]
            if (data["operation"] != "install" or plan["trust"] != "signed" or plan["reinstall"] is not False
                    or not all(isinstance(plan[k], str) and plan[k] for k in ("image_id", "base_id"))
                    or len(plan["hashes"]) != 2
                    or not all(re.fullmatch("[0-9a-f]{64}", h) for h in plan["hashes"].values())
                    or plan["source"] != version or plan["release"]["version"] != version
                    or plan["layout"] != layout or plan["bundle_id"].lstrip("v") != shown.lstrip("v")):
                raise ValueError
            note = "Existing versions and application preferences will be kept."
        else:
            action = "Remove"
            version = self.row["version"]
            name = named(self.row)
            layout = self.row["place"]
            if (root != self.args[1] or plan["tool_id"] != self.row["tool_id"] or plan["version"] != version
                    or plan["registration"] != self.row.get("registration") or not isinstance(plan["blockers"], list)):
                raise ValueError
            if plan["blockers"]:
                self.finish("Cannot remove this runtime. " + plan["blockers"][0], "\n".join(plan["blockers"]))
                return
            summary = data.get("summary")
            if not isinstance(summary, list) or not all(isinstance(line, str) for line in summary):
                raise ValueError
            # The first line names the Runtime, shown above already.
            note = "\n".join(summary[1:]) or "Application profiles will be kept."
        registration = plan["registration"]
        if registration:
            note += "\nSteam registration will be " + ("added." if action == "Install" else "removed.")
        self.report("")
        self.phase = "confirm"
        self.host.management.controls()
        box = QMessageBox(self)
        box.setWindowTitle(action + " runtime")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"{action} runtime {name} ({location(layout)})?")
        box.setInformativeText(root + "\n\n" + note)
        accept = box.addButton(action, QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
        box.exec()
        box.deleteLater()
        if box.clickedButton() != accept:
            self.finish("Cancelled. No installation was changed.")
            return
        self.plan = plan
        text = ("Installing the runtime. Please wait and keep Leptron open. This could take several minutes."
                if self.args[0] == "install" else "Applying the confirmed change. Please keep Leptron open.")
        self.run("execute", self.args, text, digest)

    def completed(self, data):
        if data["digest"] != self.job.digest:
            raise ValueError
        if self.args[0] == "install":
            if (data["operation"] != "install" or data["state"] != "installed"
                    or data["plan"] != self.plan
                    or (data["check"] is not None or not data.get("older")) and data["check"]["status"] != "ok"
                    or data["installed"]["root"] != self.plan["root"]):
                raise ValueError
            text = f"Runtime {self.args[1]} installed."
            if data.get("older"):
                text += " It is an older runtime: Steam games can use it, but Library apps need runtime 0.5.0 or later."
            if self.plan["registration"]:
                text += " Restart Steam to refresh its compatibility tools."
        else:
            if data["state"] != "removed" or data["path"] != self.args[1]:
                raise ValueError
            text = f"Runtime {self.row['version']} removed."
            if self.plan.get("older"):
                text += " Restart Steam when convenient to refresh its compatibility tools."
                command = data.get("command") or []
                if not isinstance(command, list) or not all(isinstance(line, str) for line in command):
                    raise ValueError
                text += "".join(" " + line for line in command)
            switches = data.get("switches") or {}
            if switches.get("apps") or switches.get("shortcuts"):
                text += " Apps and Steam shortcuts that used it were switched as shown."
        self.finish(text, refresh=True)
