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


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    if sys.platform == "darwin":
        # macOS: OpenGL 4.1 core is the newest available and what our shaders need
        os.environ.setdefault("QT_MAC_WANTS_LAYER", "1")
    configure_default_format()
    app = App(argv)
    app.setApplicationName("Tabsmith")
    app.setOrganizationName("Tabsmith")
    app.setApplicationDisplayName("Tabsmith")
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
    files = [a for a in argv[1:] if a.lower().endswith((".tabsmith", ".step", ".stp")) and os.path.exists(a)]
    for p in files[:1] + app._pending[:1]:
        w.open_file(p)
        break
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
