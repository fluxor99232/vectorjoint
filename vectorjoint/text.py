"""Text to vector outlines (for engraved part labels), via Qt's font engine."""
from __future__ import annotations

import math
import os
import sys

_app = None


def _ensure_app():
    global _app
    from PySide6.QtGui import QGuiApplication
    if QGuiApplication.instance() is None:
        if sys.platform == "win32":
            # Windows' own platform works without a window and finds the system's fonts
            # (Helvetica -> Arial, as in the app). Qt's "offscreen" platform would look for
            # fonts in Qt's own folder, which has none, so the labels would come out empty.
            if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
                os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
        else:
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        _app = QGuiApplication([])
        import locale
        try:
            locale.setlocale(locale.LC_NUMERIC, "C")   # see stepio._c_numeric
        except locale.Error:  # pragma: no cover
            pass
    return True


def text_polylines(text: str, height: float, cx: float, cy: float, angle: float = 0.0):
    """Closed polylines of ``text`` with cap-height ``height`` mm, centred at (cx, cy).
    Coordinates are y-up (CAD convention)."""
    if not text:
        return []
    try:
        _ensure_app()
        from PySide6.QtGui import QFont, QFontMetricsF, QPainterPath
    except Exception:
        return []
    font = QFont("Helvetica")
    font.setStyleHint(QFont.SansSerif)
    font.setPointSizeF(100)
    path = QPainterPath()
    path.addText(0, 0, font, text)
    fm = QFontMetricsF(font)
    cap = fm.capHeight() or fm.ascent() * 0.7
    r = path.boundingRect()
    s = height / cap
    ox = r.x() + r.width() / 2
    oy = -cap / 2  # centre the cap height on the anchor
    ca, sa = math.cos(angle), math.sin(angle)
    out = []
    for poly in path.toSubpathPolygons():
        pts = []
        for i in range(poly.size()):
            p = poly.at(i)
            x = (p.x() - ox) * s
            y = -(p.y() - oy) * s  # Qt is y-down
            pts.append((cx + ca * x - sa * y, cy + sa * x + ca * y))
        if len(pts) >= 3:
            out.append(pts)
    return out
