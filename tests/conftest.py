import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def pytest_configure(config):
    # One QApplication for the whole run. Label text (vectorjoint/text.py) would
    # otherwise create a bare QGuiApplication first, and the app tests can't
    # make widgets under that.
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:  # Qt system libraries missing: text.py reports it
        return
    global _app
    _app = QApplication.instance() or QApplication([])
