"""Light/dark colours that follow the system, including a switch while the app runs.

Secondary text (section headings, notes) and the toolbar are styled by one
application style sheet whose colours are computed from the current palette.
Qt's ``palette(mid)`` can't be used for text: in macOS dark mode it is nearly
black. Widgets opt in with a property::

    label.setProperty("role", "heading")    # small caps section heading
    label.setProperty("role", "secondary")  # dimmed note
"""
from __future__ import annotations

from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication


def is_dark() -> bool:
    return QGuiApplication.palette().color(QPalette.Window).lightness() < 128


def _mix(a: QColor, b: QColor, t: float) -> str:
    return QColor(round(a.red() + (b.red() - a.red()) * t),
                  round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t)).name()


def secondary_text() -> str:
    """Text colour for notes and headings: half way between text and background."""
    pal = QGuiApplication.palette()
    return _mix(pal.color(QPalette.WindowText), pal.color(QPalette.Window), 0.45)


def style_sheet() -> str:
    pal = QGuiApplication.palette()
    text, window = pal.color(QPalette.WindowText), pal.color(QPalette.Window)
    sec = secondary_text()
    hover = _mix(window, text, 0.12)
    disabled = _mix(text, window, 0.6)
    return f"""
        QLabel[role="secondary"] {{ color: {sec}; }}
        QLabel[role="heading"] {{ color: {sec}; font-weight: 600; font-size: 11px; margin-top: 10px; }}
        QToolBar#main QToolButton {{ padding: 3px 10px; border-radius: 6px; color: {text.name()}; }}
        QToolBar#main QToolButton:hover:!checked {{ background: {hover}; }}
        QToolBar#main QToolButton:checked {{ background: palette(highlight); color: palette(highlighted-text); }}
        QToolBar#main QToolButton:disabled {{ color: {disabled}; }}
        QToolBar#main QToolButton#export {{ font-weight: 600; padding: 3px 12px; }}
    """


def apply() -> bool:
    """(Re)style the app for the current palette. True if anything changed."""
    app = QApplication.instance()
    if app is None:
        return False
    css = style_sheet()
    if app.styleSheet() == css:
        return False
    app.setStyleSheet(css)
    return True
