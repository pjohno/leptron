# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Isolated AppDir entry point. Never change PATH or LD_LIBRARY_PATH to load the GUI."""
import os
from pathlib import Path
import runpy
import sys

root = Path(__file__).resolve().parent
for key in ("APPIMAGE", "APPDIR", "ARGV0", "OWD", "APPIMAGE_EXTRACT_AND_RUN", "FUSERMOUNT_PROG",
            "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
    os.environ.pop(key, None)
sys.path[:0] = [str(root / "bindings"), str(root / "gui")]
runpy.run_path(str(root / "gui/leptron-gui"), run_name="__main__")
