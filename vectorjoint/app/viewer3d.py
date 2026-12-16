"""OpenGL 3D preview of the jointed assembly (core profile 3.3 / macOS 4.1)."""
from __future__ import annotations

import math
import sys

import numpy as np
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMatrix4x4, QPainter, QSurfaceFormat, QVector3D, QVector4D
from PySide6.QtOpenGL import (QOpenGLBuffer, QOpenGLShader, QOpenGLShaderProgram,
                              QOpenGLVertexArrayObject)
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from ..mesh import Mesh, ray_hits

GL_FLOAT = 0x1406
GL_TRIANGLES = 0x0004
GL_LINES = 0x0001
GL_DEPTH_TEST = 0x0B71
GL_BLEND = 0x0BE2
GL_SRC_ALPHA = 0x0302
GL_ONE_MINUS_SRC_ALPHA = 0x0303
GL_COLOR_BUFFER_BIT = 0x4000
GL_DEPTH_BUFFER_BIT = 0x0100
GL_POLYGON_OFFSET_FILL = 0x8037
GL_MULTISAMPLE = 0x809D
GL_CULL_FACE = 0x0B44

MESH_VS = """
#version 330 core
layout(location = 0) in vec3 pos;
layout(location = 1) in vec3 nrm;
uniform mat4 mvp;
uniform mat4 view;
uniform vec3 offset;
out vec3 vn;
void main() {
    vn = mat3(view) * nrm;
    gl_Position = mvp * vec4(pos + offset, 1.0);
}
"""
MESH_FS = """
#version 330 core
in vec3 vn;
uniform vec4 color;
out vec4 frag;
void main() {
    vec3 n = normalize(vn);
    float key = abs(dot(n, normalize(vec3(0.3, 0.5, 1.0))));
    float fill = abs(dot(n, normalize(vec3(-0.6, -0.2, 0.4))));
    float s = 0.42 + 0.48 * key + 0.12 * fill;
    frag = vec4(color.rgb * s, color.a);
}
"""
LINE_VS = """
#version 330 core
layout(location = 0) in vec3 pos;
uniform mat4 mvp;
uniform vec3 offset;
void main() { gl_Position = mvp * vec4(pos + offset, 1.0); }
"""
LINE_FS = """
#version 330 core
uniform vec4 color;
out vec4 frag;
void main() { frag = color; }
"""

# The brand's colours: laser orange is the first part colour; navy and cream are its ink, so
# they draw the edges and labels (navy in light mode, cream in dark mode). Navy as a part colour
# would hide its edges and shading; cream would vanish on the light background.
BRAND_ORANGE, BRAND_NAVY, BRAND_CREAM = "#FF5A1F", "#17213B", "#F3ECDD"
PALETTE = [BRAND_ORANGE, "#6FA8DC", "#93C47D", "#B4A7D6", "#E8B04B", "#76A5AF", "#C27BA0",
           "#A2C4C9", "#E06666", "#FFD966", "#8E7CC3", "#D5A6BD"]


def configure_default_format():
    """Must run before the QApplication is created."""
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.CoreProfile)
    fmt.setDepthBufferSize(24)
    fmt.setSamples(4)
    QSurfaceFormat.setDefaultFormat(fmt)


class _Item:
    def __init__(self, name, mesh: Mesh, color: QColor):
        self.name = name
        self.mesh = mesh
        self.color = color
        self.center = (mesh.bounds[0] + mesh.bounds[1]) / 2
        self.tri_range = (0, 0)
        self.line_range = (0, 0)


class Viewer3D(QOpenGLWidget):
    partClicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items: list[_Item] = []
        self.highlight: list[tuple[Mesh, tuple]] = []   # (mesh, (a, b)) joint regions
        self.markers: list[tuple[int, Mesh, str]] = []  # (plate index, mesh, colour): screw holes
        self._mk_ranges = []
        self._hl_ranges = []
        self.selected = -1
        self.explode = 0.0
        self.show_labels = True
        self.yaw, self.pitch = -35.0, 25.0
        self.dist = 500.0
        self.target = np.zeros(3)
        self.center = np.zeros(3)
        self.radius = 100.0
        self._last = None
        self._dirty = False
        self._ready = False
        self.setMinimumSize(300, 200)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_AcceptTouchEvents, False)
        self.gl_error = None

    # ------------------------------------------------------------------ data
    def set_parts(self, parts: list[tuple[str, Mesh]], keep_view=True):
        first = not self.items
        self.items = [_Item(n, m, QColor(PALETTE[i % len(PALETTE)])) for i, (n, m) in enumerate(parts)]
        if self.items:
            lo = np.min([it.mesh.bounds[0] for it in self.items], axis=0)
            hi = np.max([it.mesh.bounds[1] for it in self.items], axis=0)
            self.center = (lo + hi) / 2
            self.radius = max(1.0, float(np.linalg.norm(hi - lo)) / 2)
        if first or not keep_view:
            self.fit()
        self._dirty = True
        self.update()

    def set_markers(self, markers: list[tuple[int, Mesh, str]]):
        self.markers = markers
        self._dirty = True
        self.update()

    def set_highlight(self, regions: list[tuple[Mesh, tuple]]):
        self.highlight = regions
        self._dirty = True
        self.update()

    def set_selected(self, idx: int):
        self.selected = idx
        self.update()

    def set_explode(self, f: float):
        self.explode = f
        self.update()

    def fit(self):
        self.target = self.center.copy()
        self.dist = self.radius / math.tan(math.radians(15)) * 1.15
        # the field of view is 30° high: in a pane narrower than tall (3D and Sheets side by
        # side) step back so the model fits across as well
        w, h = max(1, self.width()), max(1, self.height())
        if w < h:
            self.dist *= h / w
        self.update()

    def set_view(self, name):
        self.yaw, self.pitch = {"iso": (-35, 25), "front": (0, 0), "top": (0, 89.9), "right": (90, 0),
                                "back": (180, 0), "left": (-90, 0)}[name]
        self.fit()

    def offset_of(self, i: int) -> np.ndarray:
        if not self.explode or i < 0 or i >= len(self.items):
            return np.zeros(3)
        d = self.items[i].center - self.center
        return d * self.explode * 1.2

    # ------------------------------------------------------------------ camera
    def _eye(self):
        y, p = math.radians(self.yaw), math.radians(self.pitch)
        # Z up world; yaw around Z, front view looks along +Y
        d = np.array([math.sin(y) * math.cos(p), -math.cos(y) * math.cos(p), math.sin(p)])
        return self.target + d * self.dist

    def _matrices(self):
        w, h = max(1, self.width()), max(1, self.height())
        proj = QMatrix4x4()
        near = max(0.1, self.dist - self.radius * 3)
        far = self.dist + self.radius * 4
        proj.perspective(30.0, w / h, near, far)
        view = QMatrix4x4()
        eye = self._eye()
        up = QVector3D(0, 0, 1) if abs(self.pitch) < 89 else QVector3D(math.sin(math.radians(self.yaw)), -math.cos(math.radians(self.yaw)), 0) * -1
        view.lookAt(QVector3D(*eye), QVector3D(*self.target), up)
        return proj, view

    # ------------------------------------------------------------------ GL
    def initializeGL(self):
        try:
            self.f = self.context().functions()
            self.mesh_prog = self._program(MESH_VS, MESH_FS)
            self.line_prog = self._program(LINE_VS, LINE_FS)
            self.tri_vao = QOpenGLVertexArrayObject(self)
            self.tri_vao.create()
            self.tri_vbo = QOpenGLBuffer(QOpenGLBuffer.VertexBuffer)
            self.tri_vbo.create()
            self.line_vao = QOpenGLVertexArrayObject(self)
            self.line_vao.create()
            self.line_vbo = QOpenGLBuffer(QOpenGLBuffer.VertexBuffer)
            self.line_vbo.create()
            self._ready = True
            self._dirty = True
        except Exception as e:  # pragma: no cover - reported in the UI
            self.gl_error = str(e) or type(e).__name__
            if sys.platform == "win32":
                # use Qt's software OpenGL from the next start on (see main.py)
                from PySide6.QtCore import QSettings
                QSettings("VectorJoint", "VectorJoint").setValue("software_opengl", True)

    def _program(self, vs, fs):
        p = QOpenGLShaderProgram(self)
        if not p.addShaderFromSourceCode(QOpenGLShader.Vertex, vs):
            raise RuntimeError(p.log())
        if not p.addShaderFromSourceCode(QOpenGLShader.Fragment, fs):
            raise RuntimeError(p.log())
        if not p.link():
            raise RuntimeError(p.log())
        return p

    def _upload(self):
        tri_chunks, line_chunks = [], []
        t0 = l0 = 0
        for it in self.items:
            m = it.mesh
            if len(m.tris):
                nrm = np.repeat(m.normals[:, None, :], 3, axis=1)
                tri_chunks.append(np.concatenate([m.tris, nrm], axis=2).reshape(-1, 6))
            it.tri_range = (t0, len(m.tris) * 3)
            t0 += len(m.tris) * 3
            if len(m.lines):
                line_chunks.append(m.lines.reshape(-1, 3))
            it.line_range = (l0, len(m.lines) * 2)
            l0 += len(m.lines) * 2
        self._hl_ranges = []
        for mesh, pair in self.highlight:
            if len(mesh.tris):
                nrm = np.repeat(mesh.normals[:, None, :], 3, axis=1)
                tri_chunks.append(np.concatenate([mesh.tris, nrm], axis=2).reshape(-1, 6))
            self._hl_ranges.append((t0, len(mesh.tris) * 3, pair))
            t0 += len(mesh.tris) * 3
        self._mk_ranges = []
        for idx, mesh, color in self.markers:
            if len(mesh.tris):
                nrm = np.repeat(mesh.normals[:, None, :], 3, axis=1)
                tri_chunks.append(np.concatenate([mesh.tris, nrm], axis=2).reshape(-1, 6))
            self._mk_ranges.append((t0, len(mesh.tris) * 3, idx, QColor(color)))
            t0 += len(mesh.tris) * 3
        tri = np.concatenate(tri_chunks).astype(np.float32) if tri_chunks else np.zeros((0, 6), np.float32)
        lines = np.concatenate(line_chunks).astype(np.float32) if line_chunks else np.zeros((0, 3), np.float32)

        self.tri_vao.bind()
        self.tri_vbo.bind()
        data = tri.tobytes()
        self.tri_vbo.allocate(data, len(data))
        self.mesh_prog.bind()
        self.mesh_prog.enableAttributeArray(0)
        self.mesh_prog.setAttributeBuffer(0, GL_FLOAT, 0, 3, 24)
        self.mesh_prog.enableAttributeArray(1)
        self.mesh_prog.setAttributeBuffer(1, GL_FLOAT, 12, 3, 24)
        self.tri_vao.release()

        self.line_vao.bind()
        self.line_vbo.bind()
        data = lines.tobytes()
        self.line_vbo.allocate(data, len(data))
        self.line_prog.bind()
        self.line_prog.enableAttributeArray(0)
        self.line_prog.setAttributeBuffer(0, GL_FLOAT, 0, 3, 12)
        self.line_vao.release()
        self._dirty = False

    def paintGL(self):
        if not self._ready:
            if self.gl_error:
                self._paint_gl_error()
            return
        painter = QPainter(self)
        painter.beginNativePainting()
        try:
            self._paint_gl()
        finally:
            self.f.glDisable(GL_DEPTH_TEST)
            self.f.glDisable(GL_BLEND)
            painter.endNativePainting()
        if self.show_labels and self.items:
            self._draw_labels(painter, self._mvp, self._dark)
        painter.end()

    def _paint_gl_error(self):
        """The 3D view couldn't start (graphics driver without OpenGL 3.3): say so in its place."""
        text = ("The 3D view needs OpenGL 3.3, which this computer's graphics driver doesn't offer. "
                "The Sheets view and exports work as usual.")
        if sys.platform == "win32":
            text += "\n\nRestart VectorJoint: it will draw the 3D view in software (slower)."
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().color(self.backgroundRole()))
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(self.rect().adjusted(40, 40, -40, -40), Qt.AlignCenter | Qt.TextWordWrap, text)
        painter.end()

    def _paint_gl(self):
        f = self.f
        bg = self.palette().color(self.backgroundRole())
        dark = bg.lightness() < 128
        self._dark = dark
        self._mvp = None
        if dark:
            f.glClearColor(0.15, 0.15, 0.16, 1)
        else:
            f.glClearColor(0.93, 0.93, 0.94, 1)
        # the whole widget, in device pixels: after the widget was resized while hidden (3D and
        # Sheets shown together) the viewport could still be the old size
        dpr = self.devicePixelRatioF()
        f.glViewport(0, 0, round(self.width() * dpr), round(self.height() * dpr))
        f.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        if not self.items:
            return
        if self._dirty:
            self._upload()
        f.glEnable(GL_DEPTH_TEST)
        f.glEnable(GL_MULTISAMPLE)
        f.glDisable(GL_CULL_FACE)
        proj, view = self._matrices()
        mvp = proj * view
        self._mvp = mvp

        # solids
        f.glEnable(GL_POLYGON_OFFSET_FILL)
        f.glPolygonOffset(1.0, 1.0)
        self.mesh_prog.bind()
        self.mesh_prog.setUniformValue("mvp", mvp)
        self.mesh_prog.setUniformValue("view", view)
        self.tri_vao.bind()
        for i, it in enumerate(self.items):
            c = it.color
            if self.selected >= 0 and i != self.selected:
                col = QVector4D(c.redF() * 0.55 + 0.35, c.greenF() * 0.55 + 0.35, c.blueF() * 0.55 + 0.35, 1)
            else:
                col = QVector4D(c.redF(), c.greenF(), c.blueF(), 1)
            self.mesh_prog.setUniformValue("color", col)
            self.mesh_prog.setUniformValue("offset", QVector3D(*self.offset_of(i)))
            start, count = it.tri_range
            if count:
                f.glDrawArrays(GL_TRIANGLES, start, count)
        f.glDisable(GL_POLYGON_OFFSET_FILL)

        # screw holes
        for start, count, idx, c in self._mk_ranges:
            if count:
                self.mesh_prog.setUniformValue("color", QVector4D(c.redF(), c.greenF(), c.blueF(), 1))
                self.mesh_prog.setUniformValue("offset", QVector3D(*self.offset_of(idx)))
                f.glDrawArrays(GL_TRIANGLES, start, count)

        # joint highlight: translucent, always on top
        if self._hl_ranges:
            f.glEnable(GL_BLEND)
            f.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
            f.glDisable(GL_DEPTH_TEST)
            for start, count, (a, b) in self._hl_ranges:
                off = (self.offset_of(a) + self.offset_of(b)) / 2
                self.mesh_prog.setUniformValue("offset", QVector3D(*off))
                self.mesh_prog.setUniformValue("color", QVector4D(1.0, 0.15, 0.45, 0.45))
                if count:
                    f.glDrawArrays(GL_TRIANGLES, start, count)
            f.glEnable(GL_DEPTH_TEST)
            f.glDisable(GL_BLEND)
        self.tri_vao.release()

        # edges
        self.line_prog.bind()
        self.line_prog.setUniformValue("mvp", mvp)
        ink = QColor(BRAND_CREAM if dark else BRAND_NAVY)
        ec = QVector4D(ink.redF(), ink.greenF(), ink.blueF(), 0.9 if dark else 1)
        self.line_prog.setUniformValue("color", ec)
        self.line_vao.bind()
        for i, it in enumerate(self.items):
            self.line_prog.setUniformValue("offset", QVector3D(*self.offset_of(i)))
            start, count = it.line_range
            if count:
                f.glDrawArrays(GL_LINES, start, count)
        self.line_vao.release()
        self.line_prog.release()

    def _project(self, mvp: QMatrix4x4, p):
        v = mvp.map(QVector4D(float(p[0]), float(p[1]), float(p[2]), 1.0))
        if v.w() <= 0:
            return None
        x = (v.x() / v.w() * 0.5 + 0.5) * self.width()
        y = (1 - (v.y() / v.w() * 0.5 + 0.5)) * self.height()
        return QPointF(x, y)

    def _draw_labels(self, painter, mvp, dark):
        if mvp is None:
            return
        painter.setRenderHint(QPainter.Antialiasing)
        font = QFont()
        font.setPointSizeF(11)
        painter.setFont(font)
        fm = painter.fontMetrics()
        for i, it in enumerate(self.items):
            p = self._project(mvp, it.center + self.offset_of(i))
            if p is None:
                continue
            w = fm.horizontalAdvance(it.name) + 12
            h = fm.height() + 4
            r = painter.boundingRect(int(p.x() - w / 2), int(p.y() - h / 2), w, h, Qt.AlignCenter, it.name)
            r.adjust(-6, -2, 6, 2)
            # brand: navy on white (light), cream on navy (dark); the selected part navy on orange
            if i == self.selected:
                bgc, fg = QColor(BRAND_ORANGE), QColor(BRAND_NAVY)
            elif dark:
                bgc, fg = QColor(23, 33, 59, 200), QColor(BRAND_CREAM)
            else:
                bgc, fg = QColor(255, 255, 255, 200), QColor(BRAND_NAVY)
            painter.setPen(Qt.NoPen)
            painter.setBrush(bgc)
            painter.drawRoundedRect(r, 6, 6)
            painter.setPen(fg)
            painter.drawText(r, Qt.AlignCenter, it.name)

    # ------------------------------------------------------------------ input
    def mousePressEvent(self, e):
        self._last = e.position()
        self._press = e.position()

    def mouseMoveEvent(self, e):
        if self._last is None:
            return
        d = e.position() - self._last
        self._last = e.position()
        pan = e.buttons() & (Qt.RightButton | Qt.MiddleButton) or e.modifiers() & (Qt.ShiftModifier | Qt.AltModifier)
        if pan:
            self._pan(d.x(), d.y())
        elif e.buttons() & Qt.LeftButton:
            self._orbit(d.x(), d.y())
        self.update()

    def mouseReleaseEvent(self, e):
        if self._last is not None and (e.position() - self._press).manhattanLength() < 4 and e.button() == Qt.LeftButton:
            self.partClicked.emit(self.pick(e.position()))
        self._last = None

    def mouseDoubleClickEvent(self, e):
        self.fit()

    def _orbit(self, dx, dy):
        self.yaw += dx * 0.4
        self.pitch = max(-89.9, min(89.9, self.pitch + dy * 0.4))

    def _pan(self, dx, dy):
        scale = 2 * self.dist * math.tan(math.radians(15)) / max(1, self.height())
        eye = self._eye()
        fwd = self.target - eye
        fwd /= np.linalg.norm(fwd)
        right = np.cross(fwd, [0, 0, 1])
        if np.linalg.norm(right) < 1e-6:
            right = np.array([1.0, 0, 0])
        right /= np.linalg.norm(right)
        up = np.cross(right, fwd)
        self.target = self.target - right * dx * scale + up * dy * scale

    def _zoom(self, factor):
        self.dist = max(self.radius * 0.05, min(self.radius * 50, self.dist * factor))
        self.update()

    def wheelEvent(self, e):
        pd = e.pixelDelta()
        # macOS trackpads report a scroll phase; classic mouse wheels don't
        if e.phase() != Qt.NoScrollPhase and not pd.isNull():
            # trackpad: two-finger scroll orbits, with shift it pans
            if e.modifiers() & Qt.ShiftModifier:
                self._pan(pd.x(), pd.y())
            else:
                self._orbit(-pd.x() * 0.5, -pd.y() * 0.5)
            self.update()
        else:
            self._zoom(0.85 ** (e.angleDelta().y() / 120))

    def event(self, e):
        from PySide6.QtCore import QEvent
        if e.type() == QEvent.NativeGesture:
            if e.gestureType() == Qt.ZoomNativeGesture:
                self._zoom(1.0 / (1.0 + e.value()))
                return True
            if e.gestureType() == Qt.SmartZoomNativeGesture:
                self.fit()
                return True
        return super().event(e)

    def pick(self, pos) -> int:
        if not self.items:
            return -1
        proj, view = self._matrices()
        inv, ok = (proj * view).inverted()
        if not ok:
            return -1
        x = 2 * pos.x() / self.width() - 1
        y = 1 - 2 * pos.y() / self.height()
        a = inv.map(QVector4D(x, y, -1, 1))
        b = inv.map(QVector4D(x, y, 1, 1))
        a = np.array([a.x(), a.y(), a.z()]) / a.w()
        b = np.array([b.x(), b.y(), b.z()]) / b.w()
        d = (b - a) / np.linalg.norm(b - a)
        best, idx = None, -1
        for i, it in enumerate(self.items):
            t = ray_hits(it.mesh, a - self.offset_of(i), d)
            if t is not None and (best is None or t < best):
                best, idx = t, i
        return idx
