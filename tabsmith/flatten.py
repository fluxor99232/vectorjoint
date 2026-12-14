"""Turn a 3D plate into 2D outline loops (lines + true arcs) in its own plane.

A loop is a closed list of vertices ``(x, y, bulge)``: the segment from vertex
k to k+1 is a straight line when bulge == 0, else an arc with
``bulge = tan(sweep / 4)`` (positive = counter-clockwise), the same convention
DXF LWPOLYLINE uses. Splines and ellipses are approximated by short lines."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeOffset
from OCP.BRepTools import BRepTools_WireExplorer
from OCP.GeomAbs import GeomAbs_Arc, GeomAbs_Circle, GeomAbs_Line
from OCP.TopAbs import TopAbs_REVERSED
from OCP.gp import gp_Pln

from .occ import (
    _static,
    area,
    common,
    curve_points,
    explore,
    faces,
    frame_trsf,
    pnt,
    transform,
    vdir,
)
from OCP.TopAbs import TopAbs_WIRE
from OCP.BRepTools import BRepTools
from .plates import Plate

_outer_wire = _static(BRepTools, "OuterWire")

Loop = list  # list[tuple[float, float, float]]


@dataclass
class Part2D:
    name: str
    plate_index: int
    thickness: float
    outer: Loop
    holes: list = field(default_factory=list)
    extra_outers: list = field(default_factory=list)   # if the part fell apart
    warnings: list = field(default_factory=list)
    copy: int = 1
    uncut: list = field(default_factory=list)          # CNC: loops of areas the tool can't reach

    def loops(self):
        yield self.outer
        yield from self.extra_outers
        yield from self.holes


# ---------------------------------------------------------------------------
# loop maths

def arc_points(p0, p1, bulge, max_seg_deg=10.0):
    """Points along a bulge arc from p0 to p1 (excluding p0, including p1)."""
    if abs(bulge) < 1e-12:
        return [p1]
    theta = 4 * math.atan(bulge)
    x0, y0 = p0
    x1, y1 = p1
    c = math.hypot(x1 - x0, y1 - y0)
    if c < 1e-12:
        return [p1]
    r = c / (2 * math.sin(abs(theta) / 2))
    # centre
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    h = r * math.cos(abs(theta) / 2)
    dx, dy = (x1 - x0) / c, (y1 - y0) / c
    # left normal of chord
    lx, ly = -dy, dx
    sgn = 1 if (theta > 0) == (abs(theta) < math.pi) else -1
    cx, cy = mx + sgn * lx * h, my + sgn * ly * h
    a0 = math.atan2(y0 - cy, x0 - cx)
    n = max(2, int(math.ceil(abs(math.degrees(theta)) / max_seg_deg)))
    out = []
    for k in range(1, n + 1):
        a = a0 + theta * k / n
        out.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    out[-1] = p1
    return out


def loop_polyline(loop: Loop, max_seg_deg=10.0):
    pts = []
    m = len(loop)
    for k in range(m):
        x, y, b = loop[k]
        nx, ny, _ = loop[(k + 1) % m]
        if k == 0:
            pts.append((x, y))
        pts.extend(arc_points((x, y), (nx, ny), b, max_seg_deg))
    return pts


def loop_area(loop: Loop) -> float:
    pts = loop_polyline(loop)
    a = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        a += x0 * y1 - x1 * y0
    return a / 2


def transform_loop(loop: Loop, angle: float, dx: float, dy: float, mirror=False) -> Loop:
    ca, sa = math.cos(angle), math.sin(angle)
    out = []
    for x, y, b in loop:
        if mirror:
            x, b = -x, -b
        out.append((ca * x - sa * y + dx, sa * x + ca * y + dy, b))
    return out


def loops_bounds(loops):
    xs, ys = [], []
    for lp in loops:
        for x, y in loop_polyline(lp, 15):
            xs.append(x)
            ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)


# ---------------------------------------------------------------------------
# OCC wire -> loop

def _sagitta_bulge(p0, pm, p1):
    cx, cy = p1[0] - p0[0], p1[1] - p0[1]
    c = math.hypot(cx, cy)
    if c < 1e-9:
        return 0.0
    # signed distance of pm from chord, positive to the right of p0->p1
    s = ((pm[0] - p0[0]) * cy - (pm[1] - p0[1]) * cx) / c
    return s / (c / 2)


def wire_to_loop(wire, face, deflection=0.02) -> Loop:
    loop: Loop = []
    ex = BRepTools_WireExplorer(wire, face)
    while ex.More():
        e = ex.Current()
        c = BRepAdaptor_Curve(e)
        f, l = c.FirstParameter(), c.LastParameter()
        rev = e.Orientation() == TopAbs_REVERSED
        t = c.GetType()
        if t == GeomAbs_Line:
            p = c.Value(l if rev else f)
            loop.append((p.X(), p.Y(), 0.0))
        elif t == GeomAbs_Circle:
            # split in two halves so every piece is < 360 deg
            ps = [c.Value(f + (l - f) * k / 4) for k in range(5)]
            if rev:
                ps.reverse()
            xy = [(q.X(), q.Y()) for q in ps]
            loop.append((xy[0][0], xy[0][1], _sagitta_bulge(xy[0], xy[1], xy[2])))
            loop.append((xy[2][0], xy[2][1], _sagitta_bulge(xy[2], xy[3], xy[4])))
        else:
            pts = curve_points(e, deflection)
            for x, y, _ in pts[:-1]:
                loop.append((x, y, 0.0))
        ex.Next()
    # drop zero-length segments
    clean: Loop = []
    for v in loop:
        if clean and math.hypot(v[0] - clean[-1][0], v[1] - clean[-1][1]) < 1e-7:
            clean[-1] = (clean[-1][0], clean[-1][1], v[2])
            continue
        clean.append(v)
    if len(clean) > 1 and math.hypot(clean[0][0] - clean[-1][0], clean[0][1] - clean[-1][1]) < 1e-7:
        clean.pop()
    # merge collinear straight segments (unify may leave split edges)
    merged: Loop = []
    m = len(clean)
    for k in range(m):
        x, y, b = clean[k]
        px, py, pb = clean[k - 1]
        nx, ny, _ = clean[(k + 1) % m]
        if b == 0 and pb == 0 and m > 3:
            cross = (x - px) * (ny - y) - (y - py) * (nx - x)
            if abs(cross) < 1e-9 * max(1.0, math.hypot(x - px, y - py) * math.hypot(nx - x, ny - y)) and \
                    (x - px) * (nx - x) + (y - py) * (ny - y) > 0:
                continue
        merged.append((x, y, b))
    return merged


def face_loops(face):
    outer = _outer_wire(face)
    loops = []
    outer_loop = None
    for w in explore(face, TopAbs_WIRE):
        lp = wire_to_loop(w, face)
        if len(lp) < 2:
            continue
        if w.IsSame(outer):
            outer_loop = lp
        else:
            loops.append(lp)
    return outer_loop, loops


# ---------------------------------------------------------------------------

def _orient(loop: Loop, ccw: bool) -> Loop:
    a = loop_area(loop)
    if (a > 0) == ccw:
        return loop
    m = len(loop)
    # reverse: vertex order reversed and each bulge moves to the previous segment, negated
    rev = []
    for k in range(m - 1, -1, -1):
        x, y, _ = loop[k]
        b = loop[k - 1][2]
        rev.append((x, y, -b))
    return rev


def section_faces(plate: Plate, shape=None):
    """Faces of the plate's cross section at mid thickness, in the XY plane."""
    shape = plate.shape if shape is None else shape
    cache = getattr(plate, "sections", None)
    if cache is not None and id(shape) in cache and cache[id(shape)][0] is shape:
        return list(cache[id(shape)][1])
    fs = _section_faces(plate, shape)
    remember_section(plate, shape, fs)
    return fs


def remember_section(plate: Plate, shape, fs):
    """Cache the section of ``shape`` (the cache keeps the shape alive, so its id
    stays unique; only the last few shapes are kept)."""
    cache = getattr(plate, "sections", None)
    if cache is None:
        return
    cache[id(shape)] = (shape, list(fs))
    while len(cache) > 3:
        del cache[next(iter(cache))]


def _section_faces(plate: Plate, shape):
    n = plate.normal
    origin = n * plate.mid
    ydir = np.cross(n, plate.xdir)
    trsf = frame_trsf(origin, plate.xdir, ydir, n)
    local = transform(shape, trsf)
    pln = gp_Pln()  # z = 0
    big = BRepBuilderAPI_MakeFace(pln, -1e5, 1e5, -1e5, 1e5).Face()
    sec = common(local, big)
    fs = [f for f in faces(sec) if area(f) > 1e-4]
    return fs


def offset_face(face, dist):
    """Kerf compensation: grow the material by dist (holes shrink)."""
    mk = BRepOffsetAPI_MakeOffset(face, GeomAbs_Arc)
    mk.Perform(dist)
    if not mk.IsDone():
        raise RuntimeError("offset failed")
    res = mk.Shape()
    wires = list(explore(res, TopAbs_WIRE))
    if not wires:
        raise RuntimeError("offset produced nothing")
    # build a face again so wire explorer has a context
    out = []
    for w in wires:
        mf = BRepBuilderAPI_MakeFace(w, True)
        f2 = mf.Face() if mf.IsDone() else None
        out.append((w, f2))
    return out


def flatten(plate: Plate, kerf: float = 0.0) -> Part2D:
    part = Part2D(plate.name, plate.index, plate.thickness, outer=[])
    fs = section_faces(plate)
    if not fs:
        part.warnings.append("nothing left to cut (empty cross section)")
        return part
    outers, holes = [], []
    for f in fs:
        loops = None
        if kerf > 0:
            try:
                loops = []
                for w, f2 in offset_face(f, kerf / 2):
                    lp = wire_to_loop(w, f2 if f2 is not None else f)
                    if len(lp) >= 2:
                        loops.append(lp)
                # classify: largest absolute area is the outer one of this face
                loops.sort(key=lambda lp: -abs(loop_area(lp)))
                o, hs = loops[0], loops[1:]
            except Exception as e:
                part.warnings.append(f"kerf offset failed, cut without it ({e})")
                loops = None
        if loops is None:
            o, hs = face_loops(f)
        if o is None:
            continue
        outers.append(_orient(o, True))
        holes.extend(_orient(h, False) for h in hs)
    outers.sort(key=lambda lp: -abs(loop_area(lp)))
    part.outer = outers[0]
    part.extra_outers = outers[1:]
    part.holes = holes
    if part.extra_outers:
        part.warnings.append(f"part is in {len(outers)} separate pieces")
    return part
