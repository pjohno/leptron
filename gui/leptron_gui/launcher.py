# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Leptron Launcher's own CLI: find it, and install the copy carried in the AppImage.

The installer stays the only installation authority. This module only chooses
its arguments, explains what will happen and reads its JSON reply. It never
copies, links or verifies program files itself.
"""
import json
import os
from pathlib import Path
import re

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Qt, Signal
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QMessageBox, QProgressBar, QPushButton, QVBoxLayout, QWidget

VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?")
LIMIT = 1024 * 1024


def version_key(version):
    """Semantic-version precedence: a release outranks its prereleases, and
    numeric identifiers compare as numbers (dev.35 > dev.9)."""
    version = version.lstrip("v")
    core, _, pre = version.partition("-")
    numbers = tuple(int(part) for part in core.split("."))
    if not pre:
        return numbers, (1,)
    parts = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split("."))
    return numbers, (0, parts)


def newer(carried, installed):
    """Whether the carried CLI version is newer than the installed one."""
    try:
        if not VERSION.fullmatch(carried.lstrip("v")) or not VERSION.fullmatch(installed.lstrip("v")):
            return False
        return version_key(carried) > version_key(installed)
    except (AttributeError, ValueError):
        return False


def state_file():
    """The Launcher's own small state, apart from the CLI's folders."""
    base = os.environ.get("XDG_STATE_HOME") or ""
    return (Path(base) if os.path.isabs(base) else Path.home() / ".local/state") / "leptron-launcher/launcher.json"


def declined():
    """The carried CLI version the person chose not to install now, or None."""
    try:
        value = json.loads(state_file().read_text(encoding="utf-8")).get("declined_cli")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, str) else None


def decline(version):
    """Remember not to offer VERSION again at start-up. Failing to remember only
    means asking again next time."""
    path = state_file()
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"declined_cli": version}) + "\n", encoding="utf-8")
        os.replace(temporary, path)
    except OSError:
        pass


def data_dir():
    base = os.environ.get("XDG_DATA_HOME") or ""
    return (Path(base) if os.path.isabs(base) else Path.home() / ".local/share") / "leptron"


def command():
    return Path.home() / ".local/bin/leptron"


def managed_cli():
    return data_dir() / "current/bin/leptron"


def default_cli():
    """The managed installation when there is one, so a foreign ~/.local/bin/leptron cannot stand in."""
    managed = managed_cli()
    return managed if os.access(managed, os.X_OK) else command()


def embedded(root):
    """The CLI release carried in the image, or None. Names must match the recorded version exactly."""
    folder = Path(root) / "cli"
    try:
        info = json.loads((folder / "release.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    version = info.get("version") if isinstance(info, dict) else None
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        return None
    release = {"version": version, "folder": folder,
               "archive": folder / f"leptron-{version}.tar.gz",
               "installer": folder / f"leptron-{version}.install.sh"}
    manifest = folder / f"leptron-{version}.tar.gz.sha256"
    if not all(path.is_file() and not path.is_symlink() for path in (release["archive"], release["installer"], manifest)):
        return None
    release["signed"] = (folder / f"leptron-{version}.tar.gz.sha256.sig").is_file()
    return release


def command_owner():
    """Who owns ~/.local/bin/leptron, for wording only. The installer decides again under its lock."""
    path = command()
    if not os.path.lexists(path):
        return "absent"
    if not path.is_symlink():
        return "other"
    target = os.path.realpath(path)
    if target == os.path.realpath(managed_cli()):
        return "leptron"
    if not os.path.exists(target):
        return "dangling"
    folder = os.path.dirname(target)
    while folder != os.path.dirname(folder):
        if os.path.isfile(os.path.join(folder, "lepton-runtime")) or \
                os.path.isfile(os.path.join(folder, "toolmanifest.vdf")):
            return "lepton-runtime"
        folder = os.path.dirname(folder)
    return "other"


def enrolled():
    """True when this home already has, or once had, Leptron release trust."""
    root = data_dir()
    state = os.environ.get("XDG_STATE_HOME") or ""
    state = (Path(state) if os.path.isabs(state) else Path.home() / ".local/state") / "leptron"
    return any(os.path.lexists(p) for p in (root / "trust-required", root / "release-trust", state / "release-trust"))


def install_args(release, take_over):
    """The normal installer on the carried archive. A signed copy enrols trust like --bootstrap-trust."""
    args = [str(release["installer"]), "--json"]
    if release["signed"] and not enrolled():
        args.append("--bootstrap-trust")
    if take_over:
        args.append("--take-over-command")
    return args + [str(release["archive"])]


class Installer(QObject):
    """Run the carried installer once. Confirmed changes are never killed or timed out."""
    completed = Signal(object, str)

    def __init__(self, parent, cache):
        super().__init__(parent)
        self.cache = cache
        self.busy = False
        self.release = None
        self.process = QProcess(self)
        self.process.setStandardInputFile(QProcess.nullDevice())
        self.process.errorOccurred.connect(self.failed)
        self.process.finished.connect(self.finished)

    def start(self, release, take_over=False):
        if self.busy:
            return
        # Like self-update's handoff: no user shell startup files and no bundled Python or Qt paths.
        env = QProcessEnvironment()
        for key in ("HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CONFIG_HOME", "LANG", "LC_ALL"):
            if key in os.environ:
                env.insert(key, os.environ[key])
        env.insert("PATH", os.defpath)
        self.process.setProcessEnvironment(env)
        self.process.setWorkingDirectory("/")
        self.release, self.busy = release, True
        self.process.start("/bin/sh", install_args(release, take_over))

    def abort(self, message):
        pass  # Never interrupt an installation; the window waits for it.

    def failed(self, kind):
        if kind == QProcess.ProcessError.FailedToStart:
            self.finish(None, f"Could not start the installer. {self.process.errorString()}")

    def finished(self, code, status):
        output = bytes(self.process.readAllStandardOutput())[:LIMIT]
        detail = bytes(self.process.readAllStandardError())[:LIMIT].decode("utf-8", "replace")
        if status == QProcess.ExitStatus.CrashExit:
            self.finish(None, "The installer stopped unexpectedly. " + detail)
            return
        try:
            reply = json.loads(output.decode("utf-8"))
        except (ValueError, RecursionError):
            self.finish(None, f"No valid installer response (exit {code}). {detail}".strip())
            return
        expected = {0: "ok", 1: "error", 2: "usage", 3: "refused", 4: "busy"}
        if (not isinstance(reply, dict) or reply.get("product") != "leptron" or reply.get("operation") != "install"
                or reply.get("status") != expected.get(code) or not isinstance(reply.get("message"), str)):
            self.finish(None, f"Unexpected installer response (exit {code}).")
            return
        if code == 0 and (reply.get("state") != "installed" or reply.get("recovery_required") is not False
                          or reply.get("active_version") != self.release["version"]):
            self.finish(None, "The installer did not confirm the installation.")
            return
        self.finish(reply, "")

    def finish(self, reply, error):
        self.busy = False
        self.completed.emit(reply, error)


def explain(reply, error):
    """A sentence for a failed installation, and the details to show."""
    if error:
        return "The installation could not be confirmed. Nothing will be retried.", error
    detail = reply.get("message", "")
    if reply.get("status") == "busy":
        return "Another Leptron installation is running. Wait for it, then try again.", detail
    if reply.get("recovery_required"):
        return "A previous installation was interrupted. Run Leptron's installer with --recover.", detail
    reason = next((line.split(": ", 1)[-1] for line in detail.splitlines()
                   if line.startswith("leptron installer: ")), "")
    return ("Leptron was not installed. " + reason).strip(), detail


class InstallPage(QWidget):
    """First run: Leptron Launcher needs its CLI. Installs only after an explicit confirmation."""

    def __init__(self, host, release):
        super().__init__()
        from .management import label
        self.host, self.release = host, release
        self.job = Installer(self, host.cache)
        self.job.completed.connect(self.received)
        self.phase = None
        self.detail = ""
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(label("Install Leptron", True))
        layout.addWidget(label(
            f"Leptron Launcher needs the Leptron command-line tool to manage your Android apps. "
            f"This Launcher carries Leptron {release['version']}. Installing puts the program in "
            f"~/.local/share/leptron and the command at ~/.local/bin/leptron, using Leptron's normal "
            f"installer. Your Android Library, Lepton Runtimes, App Profiles and Steam are not changed."))
        self.trust = label()
        layout.addWidget(self.trust)
        self.owner = label()
        layout.addWidget(self.owner)
        self.take_over = QCheckBox("Replace the Lepton Runtime's leptron command (uninstalling Leptron restores it)")
        layout.addWidget(self.take_over)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        layout.addWidget(self.progress)
        self.message = label()
        layout.addWidget(self.message)
        row = QHBoxLayout()
        self.details = QPushButton("Details…")
        self.details.clicked.connect(self.diagnostic)
        row.addWidget(self.details)
        row.addStretch()
        self.install = QPushButton("Install Leptron")
        self.install.clicked.connect(self.confirm)
        row.addWidget(self.install)
        layout.addLayout(row)
        layout.addStretch()
        self.refresh()

    def refresh(self):
        owner = command_owner()
        self.trust.setText("This Launcher is signed. The installer verifies Leptron before installing it."
                           if self.release["signed"] else
                           "This is a development build without a release signature. It installs as a "
                           "development installation, which cannot update itself.")
        texts = {
            "lepton-runtime": "~/.local/bin/leptron is currently a Lepton Runtime's own older leptron "
                              "command. Leptron can replace it; uninstalling Leptron puts it back. If you "
                              "leave it, Leptron Launcher still works, but typing leptron in a terminal "
                              "runs the Runtime's command.",
            "dangling": "~/.local/bin/leptron is a broken link. Leptron can replace it.",
            "other": "~/.local/bin/leptron belongs to another program and is left as it is. "
                     "Leptron Launcher uses the installed program directly.",
        }
        self.owner.setText(texts.get(owner, ""))
        self.owner.setVisible(owner in texts)
        self.take_over.setVisible(owner in ("lepton-runtime", "dangling"))
        if owner == "dangling":
            self.take_over.setText("Replace the broken link")
        self.take_over.setChecked(False)
        self.controls(True)

    def controls(self, ready):
        self.progress.setVisible(self.phase == "execute")
        self.install.setEnabled(bool(ready and not self.phase))
        self.take_over.setEnabled(bool(ready and not self.phase))
        self.details.setVisible(bool(self.detail))

    def confirm(self):
        if self.phase:
            return
        replace = self.take_over.isVisible() and self.take_over.isChecked()
        box = QMessageBox(self)
        box.setWindowTitle("Install Leptron")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"Install Leptron {self.release['version']} for your user account?")
        box.setInformativeText(
            ("The Lepton Runtime's leptron command will be replaced. " if replace else "")
            + "Nothing outside Leptron's own folders and command is changed.")
        accept = box.addButton("Install", QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
        box.exec()
        if box.clickedButton() != accept:
            self.message.setText("Cancelled. Nothing was installed.")
            return
        self.phase = "execute"
        self.detail = ""
        self.message.setText("Installing Leptron. Please keep Leptron Launcher open.")
        self.host.management.controls()
        self.controls(False)
        self.job.start(self.release, replace)

    def received(self, reply, error):
        self.phase = None
        if self.host.closing:
            self.host.settled()
            return
        if error or reply.get("status") != "ok":
            text, self.detail = explain(reply or {}, error)
            self.message.setText(text)
            self.host.management.controls()
            self.controls(True)
            self.host.settled()
            return
        self.detail = reply.get("message", "")
        self.message.setText(f"Leptron {self.release['version']} is installed. Starting Leptron Launcher…")
        self.controls(False)
        self.host.installed()

    def diagnostic(self):
        box = QMessageBox(self)
        box.setWindowTitle("Installer details")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(self.detail)
        box.exec()
