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


def resource(name: str) -> str:
    """A picture shipped with the app (the logo kit's, see docs/brand)."""
    import os
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", name)


def logo(kind: str = "lockup", height: int = 56):
    """The logo for the current light/dark mode, ``height`` points tall (sharp on Retina)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap
    pm = QPixmap(resource(f"{kind}-on-dark.png" if is_dark() else f"{kind}.png"))
    pm = pm.scaledToHeight(height * 2, Qt.SmoothTransformation)
    pm.setDevicePixelRatio(2)
    return pm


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
    pressed = _mix(window, text, 0.2)
    bezel = _mix(window, text, 0.05)        # toolbar buttons: a filled, outlined shape (they run actions)
    edge = _mix(window, text, 0.22)
    disabled = _mix(text, window, 0.6)
    return f"""
        QLabel[role="secondary"] {{ color: {sec}; }}
        QLabel[role="heading"] {{ color: {sec}; font-weight: 600; font-size: 11px; margin-top: 10px; }}
        QToolButton[role="heading"] {{ color: {sec}; font-weight: 600; font-size: 11px; border: none;
                                       padding: 8px 0 4px 0; background: transparent; }}
        QToolButton[role="heading"]:hover {{ color: {text.name()}; }}
        QToolBar#main {{ spacing: 10px; padding: 7px 12px 8px 12px; }}
        QToolBar#main QToolButton {{ font-size: 13px; padding: 4px 14px; border-radius: 6px;
                                     color: {text.name()}; background: {bezel}; border: 1px solid {edge}; }}
        QToolBar#main QToolButton:hover {{ background: {hover}; }}
        QToolBar#main QToolButton:pressed, QToolBar#main QToolButton:open {{ background: {pressed}; }}
        QToolBar#main QToolButton:disabled {{ color: {disabled}; }}
        QToolBar#main QToolButton[side="left"] {{ border-top-right-radius: 0; border-bottom-right-radius: 0; }}
        QToolBar#main QToolButton[side="right"] {{ border-top-left-radius: 0; border-bottom-left-radius: 0;
                                                   border-left: none; }}
        QToolBar#main QToolButton#export {{ font-weight: 600; }}
        QToolBar#main QToolButton#exportmenu {{ padding: 4px 8px; }}
        QToolBar#main QToolButton#exportmenu::menu-indicator {{ image: none; width: 0; }}
        QToolBar#main QCheckBox#toggle {{ font-size: 13px; color: {text.name()}; spacing: 6px; }}
        QToolBar#main QCheckBox#toggle:disabled {{ color: {disabled}; }}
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
