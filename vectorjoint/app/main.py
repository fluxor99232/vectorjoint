"""App entry point."""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication

from .viewer3d import configure_default_format


class App(QApplication):
    """Handles Finder's 'Open With' / dropping files on the Dock icon."""

    def __init__(self, argv):
        super().__init__(argv)
        self.window = None
        self._pending = []

    def event(self, e):
        if e.type() == QEvent.FileOpen:
            path = e.file()
            if self.window:
                self.window.open_file(path)
            else:
                self._pending.append(path)
            return True
        return super().event(e)


def _windows_setup():
    """Before the QApplication exists: the taskbar shows VectorJoint's icon (not Python's) when
    run from source, and after the 3D view failed to start once (old graphics driver, remote
    desktop) Qt's software OpenGL is used."""
    from PySide6.QtCore import QCoreApplication, QSettings
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VectorJoint.VectorJoint")
    except Exception:  # pragma: no cover
        pass
    if os.environ.get("VECTORJOINT_SOFTWARE_OPENGL") == "1" or \
            QSettings("VectorJoint", "VectorJoint").value("software_opengl", False, type=bool):
        QCoreApplication.setAttribute(Qt.AA_UseSoftwareOpenGL)


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    if sys.platform == "darwin":
        # macOS: OpenGL 4.1 core is the newest available and what our shaders need
        os.environ.setdefault("QT_MAC_WANTS_LAYER", "1")
    if sys.platform == "win32":
        _windows_setup()
    configure_default_format()
    app = App(argv)
    app.setApplicationName("VectorJoint")
    app.setOrganizationName("VectorJoint")
    app.setApplicationDisplayName("VectorJoint")
    app.setDesktopFileName("vectorjoint")      # Linux: matches vectorjoint.desktop (taskbar icon)
    from PySide6.QtGui import QIcon
    from . import theme
    app.setWindowIcon(QIcon(theme.resource("app-icon.png")))   # macOS and Windows use the app's own icon; this when run from source and on Linux
    # Qt switches C number formatting to the system locale (decimal commas in German);
    # the geometry kernel's STEP parser needs decimal points
    import locale
    try:
        locale.setlocale(locale.LC_NUMERIC, "C")
    except locale.Error:  # pragma: no cover
        pass
    from .mainwindow import MainWindow
    w = MainWindow()
    app.window = w
    w.show()
    files = [a for a in argv[1:] if a.lower().endswith((".vectorjoint", ".step", ".stp")) and os.path.exists(a)]
    for p in files[:1] + app._pending[:1]:
        w.open_file(p)
        break
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
