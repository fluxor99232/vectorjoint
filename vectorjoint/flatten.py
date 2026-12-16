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
from OCP.gp import gp_Dir, gp_Pln, gp_Pnt, gp_Trsf, gp_Vec

from .occ import (
    _static,
    area,
    common,
    curve_points,
    explore,
    faces,
    frame_trsf,
    fuse_many,
    plane_of,
    pnt,
    to_face,
    transform,
    unify,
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
    pockets: list = field(default_factory=list)        # CNC: pockets.Pocket list
    flipped: bool = False      # laid out bottom face up (its pockets are all on the bottom)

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


@dataclass
class Floor:
    """A pocket floor: a planar face inside the plate, parallel to its faces."""
    side: str            # "top" (open towards +normal) or "bottom"
    depth: float         # from that side's surface
    face: object         # the floor, moved to z = 0 of the plate frame


def section_faces(plate: Plate, shape=None):
    """Faces of the plate's through-cut profile, in the XY plane of the plate
    frame (z = mid thickness). Pockets don't count: where any material is left
    over the full thickness the part is solid (see ``pocket_floors``)."""
    return list(_analyse(plate, shape)[0])


def pocket_floors(plate: Plate, shape=None) -> list[Floor]:
    """Pocket floors of the plate (planar faces strictly between its faces)."""
    return list(_analyse(plate, shape)[1])


def _analyse(plate: Plate, shape):
    shape = plate.shape if shape is None else shape
    cache = getattr(plate, "sections", None)
    if cache is not None and id(shape) in cache and cache[id(shape)][0] is shape:
        return cache[id(shape)][1:]
    fs, floors = _section_faces(plate, shape)
    remember_section(plate, shape, fs, floors)
    return fs, floors


def remember_section(plate: Plate, shape, fs, floors=()):
    """Cache the section of ``shape`` (the cache keeps the shape alive, so its id
    stays unique; only the last few shapes are kept)."""
    cache = getattr(plate, "sections", None)
    if cache is None:
        return
    cache[id(shape)] = (shape, list(fs), list(floors))
    while len(cache) > 3:
        del cache[next(iter(cache))]


def _plane_section(local, z):
    pln = gp_Pln(gp_Pnt(0, 0, z), gp_Dir(0, 0, 1))
    big = BRepBuilderAPI_MakeFace(pln, -1e5, 1e5, -1e5, 1e5).Face()
    fs = [f for f in faces(common(local, big)) if area(f) > 1e-4]
    if abs(z) > 0 and fs:
        down = gp_Trsf()
        down.SetTranslation(gp_Vec(0, 0, -z))
        fs = [to_face(transform(f, down)) for f in fs]
    return fs


def _section_faces(plate: Plate, shape):
    n = plate.normal
    origin = n * plate.mid
    ydir = np.cross(n, plate.xdir)
    trsf = frame_trsf(origin, plate.xdir, ydir, n)
    local = transform(shape, trsf)
    half = plate.thickness / 2
    eps = min(0.02, plate.thickness / 20)
    floors = []
    for f in faces(local):
        pl = plane_of(f)
        if pl is None or abs(pl[1][2]) < 1 - 1e-6:
            continue
        z = float(pl[0][2])
        if -half + eps < z < half - eps and area(f) > 1e-4:
            top = pl[1][2] > 0
            down = gp_Trsf()
            down.SetTranslation(gp_Vec(0, 0, -z))
            floors.append(Floor("top" if top else "bottom", half - z if top else z + half,
                                to_face(transform(f, down))))
    if not floors:
        return _plane_section(local, 0.0), []
    # pockets: the through profile is wherever there's material at any depth.
    # Between two consecutive floor levels the section doesn't change, so one
    # section per slab covers it (two pockets on opposite faces that overlap
    # leave material between them, not a hole)
    zs = sorted({-half, half} | {round(half - f.depth if f.side == "top" else f.depth - half, 6) for f in floors})
    near = []
    for z0, z1 in zip(zs, zs[1:]):
        if z1 - z0 > 2 * eps:
            near += _plane_section(local, (z0 + z1) / 2)
    if not near:
        return [], floors
    fs = [f for f in faces(unify(fuse_many(near))) if area(f) > 1e-4]
    return fs, floors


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


def mirror_loop(lp: Loop, ccw: bool) -> Loop:
    return _orient(transform_loop(lp, 0, 0, 0, mirror=True), ccw)


def flatten(plate: Plate, kerf: float = 0.0, floors=None) -> Part2D:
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
    if floors:
        from .pockets import pockets_2d
        part.pockets, part.flipped = pockets_2d(floors)
        if part.flipped:
            part.outer = mirror_loop(part.outer, True)
            part.extra_outers = [mirror_loop(lp, True) for lp in part.extra_outers]
            part.holes = [mirror_loop(lp, False) for lp in part.holes]
            for pk in part.pockets:
                pk.loops = [mirror_loop(lp, k == 0) for k, lp in enumerate(pk.loops)]
    if part.extra_outers:
        part.warnings.append(f"part is in {len(outers)} separate pieces")
    return part
