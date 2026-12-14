"""2D preview of the cut sheets."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QGraphicsItem, QGraphicsPathItem, QGraphicsRectItem, QGraphicsScene,
                               QGraphicsSimpleTextItem, QGraphicsView)

from ..flatten import loop_polyline
from ..export import layer_color, sheet_caption, sheet_numbers
from ..text import text_polylines
from .theme import is_dark

SHEET_GAP = 40.0


def loops_path(loops, y_flip_h: float, ox: float = 0.0) -> QPainterPath:
    path = QPainterPath()
    path.setFillRule(Qt.OddEvenFill)
    for lp in loops:
        pts = loop_polyline(lp, 6)
        if not pts:
            continue
        path.moveTo(pts[0][0] + ox, y_flip_h - pts[0][1])
        for x, y in pts[1:]:
            path.lineTo(x + ox, y_flip_h - y)
        path.closeSubpath()
    return path


class PartItem(QGraphicsPathItem):
    def __init__(self, path, index, name):
        super().__init__(path)
        self.index = index
        self.name = name
        self.setAcceptHoverEvents(True)
        self.setToolTip(name)


class SheetView(QGraphicsView):
    partClicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.BoundingRectViewportUpdate)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.items_by_plate: dict[int, list[PartItem]] = {}
        self.sheet_rects: dict[int, QRectF] = {}
        # Python references to every scene item. Without them PySide can delete an
        # item once a lookup like itemAt() has handed out (and dropped) a wrapper for
        # it: clicking a sheet made its background disappear.
        self._items = []
        self.selected = -1
        self._fitted = False
        self._sheets, self._settings, self._dark = [], None, None

    def restyle(self):
        """Redraw in the current light/dark colours, if they changed."""
        if self._settings is not None and is_dark() != self._dark:
            self.set_sheets(self._sheets, self._settings)

    def zoom_to_sheet(self, index):
        r = self.sheet_rects.get(index)
        if r is not None:
            self.fitInView(r.adjusted(-r.width() * 0.04 - 10, -r.height() * 0.08 - 20,
                                      r.width() * 0.04 + 10, r.height() * 0.04 + 10), Qt.KeepAspectRatio)
            self._fitted = True

    def set_sheets(self, sheets, settings, keep_view=True):
        self._sheets, self._settings = sheets, settings
        sc = self.scene()
        sc.clear()
        self._items = []
        self.items_by_plate = {}
        self.sheet_rects = {}
        dark = self._dark = is_dark()
        sheet_fill = QColor(58, 58, 62) if dark else QColor(255, 255, 255)
        sheet_pen = QPen(QColor(120, 120, 128), 0)

        def pen(color, width=1.2):
            p = QPen(QColor(color), 0)
            p.setCosmetic(True)
            p.setWidthF(width)
            return p
        self.setBackgroundBrush(QColor(38, 38, 41) if dark else QColor(232, 232, 236))
        ox = 0.0
        H = max((s.height for s in sheets), default=0)
        nums = sheet_numbers(sheets)
        for sh in sheets:
            ms = settings.machine(sh.process) if hasattr(settings, "machine") else settings
            # the preview uses the layer colours the files get
            cut_pen = pen(layer_color(ms, "cut_color"))
            inside = sh.process == "cnc" and getattr(ms, "inside_layer", False)
            inside_pen = pen(layer_color(ms, "inside_color"))
            eng_brush = QBrush(QColor(layer_color(ms, "engrave_color")))
            r = QGraphicsRectItem(ox, H - sh.height, sh.width, sh.height)
            r.setBrush(sheet_fill)
            r.setPen(pen(layer_color(ms, "outline_color"), 1.5) if getattr(ms, "draw_sheet_outline", False)
                     else sheet_pen)
            r.setZValue(-10)
            sc.addItem(r)
            self._items.append(r)
            self.sheet_rects[sh.index] = r.rect()
            cap = QGraphicsSimpleTextItem(sheet_caption(sh, *nums[sh.index]))
            cap.setBrush(QColor(layer_color(ms, "info_color")) if getattr(ms, "sheet_info", False)
                         else QColor(150, 150, 156) if dark else QColor(90, 90, 96))
            f = QFont()
            f.setPointSizeF(max(6.0, min(sh.width, 600) / 60))
            cap.setFont(f)
            cap.setPos(ox, H - sh.height - f.pointSizeF() * 2.0)
            sc.addItem(cap)
            self._items.append(cap)
            for pl in sh.parts:
                item = PartItem(loops_path(pl.loops, H, ox), pl.part.plate_index, pl.part.name)
                item.setPen(cut_pen)
                item.setBrush(QColor(255, 255, 255, 0))
                item.setZValue(1)
                sc.addItem(item)
                self._items.append(item)
                if inside and len(pl.loops) > pl.outer_count:
                    ins = sc.addPath(loops_path(pl.loops[pl.outer_count:], H, ox), inside_pen)
                    ins.setZValue(1.5)
                    self._items.append(ins)
                if pl.pockets:
                    pc = QColor(layer_color(ms, "pocket_color"))
                    fill = QColor(pc)
                    fill.setAlpha(45)
                    for pk in pl.pockets:
                        pp = pen(pc.name())
                        if pk.side == "B":
                            pp.setStyle(Qt.DashLine)
                        pi = sc.addPath(loops_path(pk.loops, H, ox), pp, QBrush(fill))
                        pi.setZValue(1.2)
                        pi.setToolTip(f"{pl.part.name}: pocket {pk.depth:g} mm deep, side {pk.side}"
                                      + (" (facing down)" if pk.side == "B" else ""))
                        self._items.append(pi)
                if pl.uncut:
                    # CNC: areas the tool can't reach (hatched, so it isn't mistaken for a layer colour)
                    bad = sc.addPath(loops_path(pl.uncut, H, ox), QPen(QColor(230, 120, 0), 0),
                                     QBrush(QColor(230, 120, 0), Qt.DiagCrossPattern))
                    bad.setZValue(3)
                    bad.setToolTip(f"{pl.part.name}: the tool can't reach this area (see Issues)")
                    self._items.append(bad)
                if pl.screws and getattr(ms, "screws", False):
                    r = ms.screw_diameter / 2
                    sp = QPainterPath()
                    for x, y in pl.screws:
                        sp.addEllipse(x + ox - r, H - y - r, 2 * r, 2 * r)
                    col = QColor(layer_color(ms, "drill_color"))
                    dr = sc.addPath(sp, QPen(col, 0), QBrush(col))
                    dr.setZValue(4)
                    dr.setToolTip(f"{pl.part.name}: {len(pl.screws)} screw holes, ⌀ {ms.screw_diameter:g} mm")
                    self._items.append(dr)
                self.items_by_plate.setdefault(pl.part.plate_index, []).append(item)
                if ms.labels and pl.label_size > 0:
                    polys = text_polylines(pl.part.name, pl.label_size, *pl.label_pos, angle=pl.label_angle)
                    if polys:
                        tp = QPainterPath()
                        tp.setFillRule(Qt.OddEvenFill)
                        for poly in polys:
                            tp.moveTo(poly[0][0] + ox, H - poly[0][1])
                            for x, y in poly[1:]:
                                tp.lineTo(x + ox, H - y)
                            tp.closeSubpath()
                        ti = sc.addPath(tp, QPen(Qt.NoPen), eng_brush)
                        ti.setZValue(2)
                        self._items.append(ti)
            ox += sh.width + SHEET_GAP
        sc.setSceneRect(sc.itemsBoundingRect().adjusted(-20, -20, 20, 20))
        self._apply_selection()
        if not keep_view or not self._fitted:
            self.fit()

    def fit(self):
        r = self.scene().itemsBoundingRect()
        if r.isEmpty():
            return
        self.fitInView(r.adjusted(-10, -10, 10, 10), Qt.KeepAspectRatio)
        self._fitted = True

    def set_selected(self, idx):
        self.selected = idx
        self._apply_selection()

    def _apply_selection(self):
        for i, items in self.items_by_plate.items():
            for it in items:
                if i == self.selected:
                    it.setBrush(QColor(10, 100, 230, 60))
                else:
                    it.setBrush(QColor(255, 255, 255, 0))

    def wheelEvent(self, e):
        if e.phase() != Qt.NoScrollPhase and not e.pixelDelta().isNull() and not (e.modifiers() & Qt.ControlModifier):
            # trackpad two-finger scroll pans
            d = e.pixelDelta()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - d.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - d.y())
            return
        f = 1.15 ** (e.angleDelta().y() / 120)
        self.scale(f, f)

    def event(self, e):
        from PySide6.QtCore import QEvent
        if e.type() == QEvent.NativeGesture:
            if e.gestureType() == Qt.ZoomNativeGesture:
                f = 1.0 + e.value()
                self.scale(f, f)
                return True
            if e.gestureType() == Qt.SmartZoomNativeGesture:
                self.fit()
                return True
        return super().event(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if e.button() == Qt.LeftButton and hasattr(self, "_press") and \
                (e.position() - self._press).manhattanLength() < 4:
            hit = [it for it in self.items(e.position().toPoint()) if isinstance(it, PartItem)]
            self.partClicked.emit(hit[0].index if hit else -1)

    def mousePressEvent(self, e):
        self._press = e.position()
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        self.fit()
