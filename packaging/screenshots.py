"""Take the README's screenshots (default folder: docs):

    build/venv/bin/python packaging/screenshots.py [folder]

with the Python that has the app's requirements: build/venv once packaging/build_mac.sh
has run, or a .venv of your own (see docs/DEVELOPMENT.md).

Opens an example in a fresh window (your own settings are not touched), waits for it
to be ready and saves

  screenshot-main.png    the 3D view, parts pulled apart, one selected
  screenshot-sheets.png  the Sheets view with the Sheets list

Run it on a Mac for the real look (Retina: twice the size). Elsewhere it needs a
display with OpenGL 3.3, e.g. xvfb-run with Mesa; set QT_SCALE_FACTOR=2 for sharp
pictures.
"""
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

EXAMPLE = "dividers_raised"   # examples.EXAMPLES stem: many parts, crossing dividers, split joints
EXPLODE = 30                    # parts pulled apart a little, so their names don't overlap
PART = 0                        # the part selected in the main screenshot


def grab(w):
    """The window, with the 3D view's own picture painted in: some OpenGL drivers (Mesa
    under Xvfb) hand QWidget.grab an outdated frame of it."""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QPainter
    shot = w.grab()
    if w.viewer.isVisible():
        p = QPainter(shot)
        p.drawImage(w.viewer.mapTo(w, QPoint(0, 0)), w.viewer.grabFramebuffer())
        p.end()
    return shot


def main(out):
    from PySide6.QtCore import QSettings
    tmp = tempfile.mkdtemp(prefix="vectorjoint-shots-")
    for fmt in (QSettings.NativeFormat, QSettings.IniFormat):
        QSettings.setPath(fmt, QSettings.UserScope, os.path.join(tmp, "settings"))
    from vectorjoint.app.viewer3d import configure_default_format
    configure_default_format()
    from PySide6.QtWidgets import QApplication
    app = QApplication(sys.argv[:1])
    app.setApplicationName("VectorJoint")
    from vectorjoint import examples
    from vectorjoint.app import theme
    from vectorjoint.app.mainwindow import MainWindow
    examples.default_target = lambda: os.path.join(tmp, "Examples")
    w = MainWindow()
    w.resize(1440, 860)
    w.show()
    theme.apply()

    def settle(seconds=1.0):
        end = time.time() + seconds
        while time.time() < end:
            app.processEvents()
            time.sleep(0.02)

    w.open_example(next(e for e in examples.EXAMPLES if e.stem == EXAMPLE))
    end = time.time() + 300
    while time.time() < end and (w.payload is None or w._busy):
        settle(0.1)
    if w.payload is None:
        sys.exit("the example didn't load")
    os.makedirs(out, exist_ok=True)

    w.split.setSizes([400, 700, 340])
    w.show_view("3d")
    w.explode.setValue(EXPLODE)
    w.left.setCurrentWidget(w.parts_table)
    w.parts_table.selectRow(PART)
    settle()
    w.viewer.set_view("iso")
    w.sheets.fit()
    settle()
    grab(w).save(os.path.join(out, "screenshot-main.png"))

    w.explode.setValue(0)
    w.parts_table.clearSelection()
    w._select_part(-1)
    w.show_view("sheets")
    w.left.setCurrentWidget(w.sheets_table)
    w.panel.show_machine("laser")
    settle()
    w.sheets.fit()
    settle()
    grab(w).save(os.path.join(out, "screenshot-sheets.png"))
    print("saved to", os.path.abspath(out))
    w.thread.quit()
    w.thread.wait(3000)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs"))
