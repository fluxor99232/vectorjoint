"""Draw the app icon and write a macOS .iconset folder (turn into .icns with iconutil)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (QColor, QGuiApplication, QImage, QLinearGradient, QPainter,  # noqa: E402
                           QPainterPath, QPen)


def finger_plate(x, y, w, h, n, side, depth):
    """Rectangle path with n fingers cut along one side ('top' or 'right')."""
    p = QPainterPath()
    if side == "top":
        seg = w / n
        p.moveTo(x, y + h)
        p.lineTo(x, y + depth)
        for k in range(n):
            yy = y if k % 2 == 0 else y + depth
            p.lineTo(x + k * seg, yy)
            p.lineTo(x + (k + 1) * seg, yy)
        p.lineTo(x + w, y + h)
    else:
        seg = h / n
        p.moveTo(x, y)
        for k in range(n):
            xx = x + w if k % 2 == 1 else x + w - depth
            p.lineTo(xx, y + k * seg)
            p.lineTo(xx, y + (k + 1) * seg)
        p.lineTo(x, y + h)
    p.closeSubpath()
    return p


def draw(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 1024.0
    p.scale(s, s)
    # macOS icon grid: 824 px body centred in 1024
    body = QRectF(100, 100, 824, 824)
    g = QLinearGradient(body.topLeft(), body.bottomLeft())
    g.setColorAt(0, QColor("#2B3440"))
    g.setColorAt(1, QColor("#161B22"))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(body, 185, 185)

    # two plates meeting at a finger-jointed seam
    top, bot, n = 250.0, 774.0, 5
    seg = (bot - top) / n
    x0, s0, s1, x1 = 232.0, 482.0, 562.0, 792.0
    left = QPainterPath()
    left.moveTo(x0, top)
    for k in range(n):
        xx = s1 if k % 2 == 0 else s0
        left.lineTo(xx, top + k * seg)
        left.lineTo(xx, top + (k + 1) * seg)
    left.lineTo(x0, bot)
    left.closeSubpath()
    right = QPainterPath()
    right.moveTo(x1, top)
    for k in range(n):
        xx = s1 if k % 2 == 0 else s0
        right.lineTo(xx, top + k * seg)
        right.lineTo(xx, top + (k + 1) * seg)
    right.lineTo(x1, bot)
    right.closeSubpath()
    pen = QPen(QColor("#7A5124"), 8)
    pen.setJoinStyle(Qt.MiterJoin)
    p.setPen(pen)
    gl = QLinearGradient(QPointF(0, top), QPointF(0, bot))
    gl.setColorAt(0, QColor("#F2C98A"))
    gl.setColorAt(1, QColor("#E0AE66"))
    p.setBrush(gl)
    p.drawPath(left)
    gr = QLinearGradient(QPointF(0, top), QPointF(0, bot))
    gr.setColorAt(0, QColor("#D69E55"))
    gr.setColorAt(1, QColor("#C08640"))
    p.setBrush(gr)
    p.drawPath(right)
    # laser beam hitting the seam
    hit = QPointF(s1, top + seg * 0.5)
    glow = QPen(QColor(255, 59, 48, 70), 46)
    glow.setCapStyle(Qt.RoundCap)
    p.setPen(glow)
    p.drawLine(QPointF(s1, 165), hit)
    beam = QPen(QColor("#FF3B30"), 14)
    beam.setCapStyle(Qt.RoundCap)
    p.setPen(beam)
    p.drawLine(QPointF(s1, 165), hit)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 120, 90, 120))
    p.drawEllipse(hit, 40, 40)
    p.setBrush(QColor("#FFF1EC"))
    p.drawEllipse(hit, 15, 15)
    p.end()
    return img


def main(out_dir):
    QGuiApplication.instance() or QGuiApplication([])
    os.makedirs(out_dir, exist_ok=True)
    for base in (16, 32, 128, 256, 512):
        draw(base).save(os.path.join(out_dir, f"icon_{base}x{base}.png"))
        draw(base * 2).save(os.path.join(out_dir, f"icon_{base}x{base}@2x.png"))
    draw(1024).save(os.path.join(os.path.dirname(out_dir.rstrip("/")) or ".", "icon_1024.png"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "Tabsmith.iconset")
