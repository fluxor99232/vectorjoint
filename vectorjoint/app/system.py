"""What differs between macOS, Windows and Linux: menu locations, the file manager, revealing a file."""
from __future__ import annotations

import os
import subprocess
import sys

IS_MAC = sys.platform == "darwin"
IS_WINDOWS = sys.platform == "win32"

# Qt moves Settings… (PreferencesRole) into the app menu on macOS; elsewhere it stays in Edit
SETTINGS_MENU = "VectorJoint ▸ Settings…" if IS_MAC else "Edit ▸ Settings…"
REVEAL_TEXT = "Show in Finder" if IS_MAC else "Show in Explorer" if IS_WINDOWS else "Show Folder"


def reveal(path: str):
    """Show ``path`` in the file manager: selected on macOS and Windows, its folder elsewhere."""
    if IS_MAC:
        subprocess.Popen(["open", "-R", path])
    elif IS_WINDOWS:
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    else:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path) if os.path.isfile(path) else path))
