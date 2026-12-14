"""Corner reliefs (dogbones) for parts cut on the CNC router, and a check for
places the tool can't reach.

A round end mill can't cut a sharp inside corner: it leaves a fillet of the
tool's radius, and a mating finger or tab won't seat. A relief removes a
circle of the tool's radius at the corner so the corner itself is cleared:

* **Dogbone**: circle centred on the corner's bisector, one radius into the
  cutout. Small, symmetric, eats a little into both walls.
* **T-bone**: circle centred one radius along the corner's *shorter* edge, so
  the *longer* wall stays straight (the relief extends the longer wall past the
  corner). Looks cleaner on slots and long finger sides.

Reliefs are cut through the 3D plate (so the 3D preview shows them: in 2D
and re-extruded for plain plates, which is fast, else as a 3D boolean); the
corners are found in the plate's 2D cross section, where every loop is
oriented with material on its left.

Edge cases:

* **Too narrow for the tool.** A notch or slot narrower than the tool (say a
  3 mm slot for a 3 mm tab, cut with a 6 mm tool) can't be cut at all, with or
  without reliefs: the tool doesn't fit in. Those corners get no relief, and
  ``unreachable`` reports the area so the user can pick a smaller tool or move
  that material to the laser.
* **Shallow corners** (less than ``MIN_TURN`` degrees off straight) leave a
  negligible sliver and get no relief.
* **Arcs**: corners between arcs and lines use the tangents at the corner.
  Arcs themselves never get reliefs; an arc tighter than the tool shows up in
  ``unreachable``.
* Joint corners only (default): a corner gets a relief if it lies on or near a
  joint region or a 3-way corner region. Decorative cutouts keep their rounded
  inside corners.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeVertex,
                                BRepBuilderAPI_MakeWire, BRepBuilderAPI_Transform)
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeOffset
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
from OCP.GeomAbs import GeomAbs_Arc
from OCP.TopAbs import TopAbs_REVERSED, TopAbs_WIRE
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

from .flatten import _orient, face_loops, loop_area, loop_polyline, remember_section, section_faces
from .occ import area, bbox, common, compound, cut_many, explore, faces, frame_trsf, point_in_or_on, solids, transform, \
    unify, volume

MIN_TURN = 15.0         # degrees: shallower inside corners get no relief


@dataclass
class Corner2D:
    x: float
    y: float
    a: tuple            # unit tangent arriving at the corner
    b: tuple            # unit tangent leaving the corner
    len_a: float        # length (chord) of the edge arriving
    len_b: float
    straight_a: bool
    straight_b: bool
    turn: float         # signed turn in degrees; inside corners turn right (< 0)


# ---------------------------------------------------------------------------
# 2D geometry

def _unit(x, y):
    n = math.hypot(x, y)
    return (x / n, y / n) if n > 1e-12 else (0.0, 0.0)


def _rot(v, ang):
    c, s = math.cos(ang), math.sin(ang)
    return (v[0] * c - v[1] * s, v[0] * s + v[1] * c)


def _seg_tangents(p0, p1, bulge):
    """Unit tangents at the start and end of a segment (line or bulge arc)."""
    chord = _unit(p1[0] - p0[0], p1[1] - p0[1])
    if abs(bulge) < 1e-12:
        return chord, chord
    theta = 4 * math.atan(bulge)
    return _rot(chord, -theta / 2), _rot(chord, theta / 2)


def loop_corners(loop) -> list[Corner2D]:
    """Every vertex of a loop (material on the left) as a corner."""
    m = len(loop)
    out = []
    for k in range(m):
        px, py, pb = loop[k - 1]
        x, y, b = loop[k]
        nx, ny, _ = loop[(k + 1) % m]
        _, a = _seg_tangents((px, py), (x, y), pb)
        bt, _ = _seg_tangents((x, y), (nx, ny), b)
        cross = a[0] * bt[1] - a[1] * bt[0]
        dot = a[0] * bt[0] + a[1] * bt[1]
        out.append(Corner2D(x, y, a, bt, math.hypot(x - px, y - py), math.hypot(nx - x, ny - y),
                            abs(pb) < 1e-12, abs(b) < 1e-12, math.degrees(math.atan2(cross, dot))))
    return out


def _right(v):
    return (v[1], -v[0])


def relief_center(c: Corner2D, r: float, style: str):
    """Centre of the relief circle (radius r) for an inside corner."""
    if style == "tbone":
        # keep the longer wall straight: move along the shorter edge, away from the corner
        wall = c.a if c.len_a >= c.len_b else c.b
        n = _right(wall)                 # points into the cutout (air is on the right)
    else:
        n = _unit(*np.add(_right(c.a), _right(c.b)))
    return (c.x + r * n[0], c.y + r * n[1])


def plan_reliefs(loops, tool: float, style: str, is_joint_corner=None):
    """Relief circle centres for the loops of one cross-section face.

    Returns ``(centres, skipped)``; ``skipped`` counts inside corners left out
    because the notch or slot they belong to is narrower than the tool."""
    r = tool / 2
    centres, skipped = [], 0
    for loop in loops:
        cs = loop_corners(loop)
        m = len(cs)
        inside = [c.turn < -MIN_TURN for c in cs]
        narrow = [False] * m
        # an edge between two inside corners is the floor of a notch or slot:
        # narrower than the tool, the tool can't get in, so no reliefs there
        for k in range(m):
            k1 = (k + 1) % m
            if inside[k] and inside[k1] and cs[k].straight_b and cs[k].len_b < tool - 1e-6:
                narrow[k] = narrow[k1] = True
        for k, c in enumerate(cs):
            if not inside[k]:
                continue
            if narrow[k]:
                skipped += 1
                continue
            if is_joint_corner is not None and not is_joint_corner(c.x, c.y):
                continue
            centres.append(relief_center(c, r, style))
    return centres, skipped


# ---------------------------------------------------------------------------
# 3D

def _frame(plate):
    n = plate.normal
    origin = n * plate.mid
    ydir = np.cross(n, plate.xdir)
    return origin, plate.xdir, ydir, n


def local_to_world(plate, x, y, z=0.0):
    origin, xd, yd, n = _frame(plate)
    return origin + x * xd + y * yd + z * n


def _point_near(shape, p, tol) -> bool:
    lo, hi = bbox(shape)
    if np.any(p < lo - tol) or np.any(p > hi + tol):
        return False
    if point_in_or_on(shape, p, 1e-4):
        return True
    v = BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float, p))).Vertex()
    d = BRepExtrema_DistShapeShape(v, shape)
    return d.IsDone() and d.Value() <= tol


def add_reliefs(plate, regions, tool: float, style: str, corners: str, tol: float = 0.3, pockets=(),
                no_relief=()):
    """Cut corner reliefs into ``plate.shape``. Returns (new shape, notes).

    ``regions``: joint and 3-way corner regions (solids) near which a corner
    counts as a joint corner, when ``corners == "joints"``.
    ``pockets``: supported pocket floors (flatten.Floor). Their inside corners
    follow ``corners`` like any other (pockets aren't joints: reliefs only
    with "all"). Corners on the part's outline need none. Pocket reliefs are
    cut from the pocket's floor to the face it opens to.
    ``no_relief``: regions (of the ``regions``) whose corners get no relief
    wherever they are: hidden dados, whose groove is overcut at both ends
    instead, under the inserted part's shoulders. A corner also near another
    region still gets one."""
    notes = []
    if tool <= 0 or style == "none":
        return plate.shape, notes
    fs = section_faces(plate)
    if not fs:
        return plate.shape, notes
    skip_ids = {id(rg) for rg in no_relief}
    others = [rg for rg in regions if id(rg) not in skip_ids]

    def near(rgs, x, y):
        p = local_to_world(plate, x, y)
        return any(_point_near(rg, p, tol) for rg in rgs)

    is_joint = None
    if corners != "all" or no_relief:
        def is_joint(x, y):
            if no_relief and near(no_relief, x, y) and not near(others, x, y):
                return False
            return corners == "all" or near(others, x, y)

    centres, skipped = [], 0
    for f in fs:
        outer, holes = face_loops(f)
        loops = ([_orient(outer, True)] if outer else []) + [_orient(h, False) for h in holes]
        c, s = plan_reliefs(loops, tool, style, is_joint)
        centres += c
        skipped += s
    if skipped:
        notes.append(f"{skipped} inside corner{'s' if skipped != 1 else ''} in slots or notches narrower "
                     f"than the {tool:g} mm tool got no relief")
    # pockets: the pocket is the air, so reverse its loops to keep material on the left
    half = plate.thickness / 2
    pocket_centres, pskipped = [], 0
    pa, pb = _profile_segments(fs) if pockets else (None, None)

    def pocket_corner(x, y):
        if _min_dist(np.array([[x, y]]), pa, pb) < 0.05:
            return False                # on the outline: the groove runs out there
        return is_joint is None or is_joint(x, y)

    for fl in pockets:
        outer, islands = face_loops(fl.face)
        if not outer:
            continue
        loops = [_orient(outer, False)] + [_orient(h, True) for h in islands]
        c, sk = plan_reliefs(loops, tool, style, pocket_corner)
        z = half - fl.depth if fl.side == "top" else fl.depth - half
        z0, z1 = (z, half + 1.0) if fl.side == "top" else (-half - 1.0, z)
        pocket_centres += [(x, y, z0, z1) for x, y in c]
        pskipped += sk
    if pskipped:
        notes.append(f"{pskipped} inside corner{'s' if pskipped != 1 else ''} of pockets narrower than the "
                     f"{tool:g} mm tool got no relief")
    if not centres and not pocket_centres:
        return plate.shape, notes
    shape = _cut_2d(plate, fs, centres, tool / 2) if not pocket_centres else None
    if shape is None:
        shape = _cut_3d(plate, [(x, y, -half - 1.0, half + 1.0) for x, y in centres] + pocket_centres, tool / 2)
    if shape is _SPLIT:
        notes.append("corner reliefs would cut the part in pieces; left them out")
        return plate.shape, notes
    return shape, notes


def _profile_segments(fs):
    from .pockets import _segments
    loops = []
    for f in fs:
        o, h = face_loops(f)
        loops += ([o] if o else []) + h
    return _segments(loops)


def _min_dist(points, a, b):
    from .pockets import _min_dist as md
    return md(points, a, b)


_SPLIT = object()    # reliefs would cut the part in pieces


def _disk(x, y, r):
    circ = gp_Circ(gp_Ax2(gp_Pnt(x, y, 0), gp_Dir(0, 0, 1)), r)
    return BRepBuilderAPI_MakeFace(BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(circ).Edge()).Wire()).Face()


def _cut_2d(plate, fs, centres, r):
    """Fast path for plain plates (a prism of their cross section, which is what
    the joint engine produces): cut the reliefs out of the 2D section and
    extrude it again. A 2D boolean is several times faster than a 3D one.
    Returns None when the plate isn't a plain prism (falls back to 3D), and
    _SPLIT when the reliefs would cut the part in pieces."""
    t = plate.thickness
    vol = volume(plate.shape)
    if vol <= 0 or abs(sum(area(f) for f in fs) * t - vol) > 0.002 * vol:
        return None
    # separate tools, not one compound: overlapping circles in a compound (two
    # reliefs at the ends of a slot as wide as the tool) confuse the boolean cut
    sec = unify(cut_many(compound(fs), [_disk(x, y, r) for x, y in centres]))
    new = [f for f in faces(sec) if area(f) > 0.005 * sum(area(g) for g in fs)]
    if len(new) > len(fs):
        return _SPLIT
    origin, xd, yd, n = _frame(plate)
    to_world = frame_trsf(origin, xd, yd, n).Inverted()
    lift = gp_Trsf()
    lift.SetTranslation(gp_Vec(0, 0, -t / 2))
    prisms = [BRepPrimAPI_MakePrism(BRepBuilderAPI_Transform(f, lift, True).Shape(), gp_Vec(0, 0, t)).Shape()
              for f in new]
    out = transform(prisms[0] if len(prisms) == 1 else compound(prisms), to_world)
    remember_section(plate, out, new)
    return out


def _cut_3d(plate, centres, r):
    """centres: (x, y, z0, z1) in the plate frame; each relief is a cylinder from z0 to z1."""
    cyl = [BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(cx, cy, z0), gp_Dir(0, 0, 1)), r, z1 - z0).Shape()
           for cx, cy, z0, z1 in centres]
    origin, xd, yd, n = _frame(plate)
    to_world = frame_trsf(origin, xd, yd, n).Inverted()
    tools = [transform(c, to_world) for c in cyl]
    before = solids(plate.shape)
    shape = unify(cut_many(plate.shape, tools))
    after = solids(shape)
    if len(after) > len(before):
        total = sum(volume(x) for x in after)
        big = [x for x in after if volume(x) > 0.005 * total]
        if len(big) > len(before):
            return _SPLIT
        shape = big[0] if len(big) == 1 else compound(big)     # drop numerical slivers
    return shape


# ---------------------------------------------------------------------------
# what the tool can't reach

def _face_from_wire(w):
    f = BRepBuilderAPI_MakeFace(w, True).Face()
    s = BRepAdaptor_Surface(f)
    nz = s.Plane().Axis().Direction().Z()
    if f.Orientation() == TopAbs_REVERSED:
        nz = -nz
    return f.Reversed() if nz < 0 else f


def _offset(face, d):
    """Grow a planar face (with holes) by d; returns a list of faces."""
    mk = BRepOffsetAPI_MakeOffset(face, GeomAbs_Arc)
    mk.Perform(d)
    if not mk.IsDone():
        raise RuntimeError("offset failed")
    fs = [_face_from_wire(w) for w in explore(mk.Shape(), TopAbs_WIRE)]
    fs = [f for f in fs if area(f) > 1e-6]
    if not fs:
        return []
    fs.sort(key=lambda f: -area(f))
    outer, holes = fs[0], fs[1:]
    res = cut_many(outer, holes) if holes else outer
    return [f for f in faces(res) if area(f) > 1e-6]


def _rect(x0, y0, x1, y1):
    from OCP.gp import gp_Pln
    return BRepBuilderAPI_MakeFace(gp_Pln(), x0, x1, y0, y1).Face()


def unreachable(part_faces, tool: float, min_area: float | None = None):
    """Areas of cutouts the tool can't reach, as faces in the section's plane.

    Morphological closing of the part by the tool radius: grow the part by r,
    the rest is where the tool's centre can go; grow that by r, the rest of
    the air is what the tool can't cut. The radius is checked 1 % small, so a
    slot exactly as wide as the tool counts as cuttable."""
    r = tool / 2 * 0.99 - 0.005
    if r <= 0 or not part_faces:
        return []
    min_area = 0.25 * r * r if min_area is None else min_area
    grown = []
    for f in part_faces:
        grown += _offset(f, r)
    xs, ys = [], []
    for f in part_faces:
        lo, hi = bbox(f)
        xs += [lo[0], hi[0]]
        ys += [lo[1], hi[1]]
    m = 3 * r + 1
    big = _rect(min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m)
    centres = faces(cut_many(big, grown))           # where the tool's centre can be
    swept = []
    for f in centres:
        if area(f) > 1e-6:
            swept += _offset(f, r)
    left = cut_many(big, swept + list(part_faces))  # air the tool never touches
    return [f for f in faces(left) if area(f) > min_area]


def unreachable_in(region, tool: float, part_faces=()):
    """Areas of a pocket (``region``: its floor face) the tool can't reach.

    ``part_faces``: the part's through profile. Where the pocket runs out of
    the part's edge (a groove or rabbet) the tool comes in from outside, so
    the material is the profile minus the pocket; without it the pocket is
    taken as enclosed."""
    lo, hi = bbox(region)
    m = tool + 2
    if part_faces:
        material = [f for f in faces(cut_many(compound(list(part_faces)), [region])) if area(f) > 1e-6]
        out = []
        for f in unreachable(material, tool):
            out += [g for g in faces(common(f, region)) if area(g) > 0.25 * (tool / 2) ** 2 * 0.98]
        return out
    around = cut_many(_rect(lo[0] - m, lo[1] - m, hi[0] + m, hi[1] + m), [region])
    return unreachable(faces(around), tool)


def describe_unreachable_pocket(face, floor, tool: float) -> str:
    lp = face_loop(face)
    pts = loop_polyline(lp, 10) if lp else []
    w = h = 0.0
    if pts:
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
    return (f"the {tool:g} mm tool can't reach a {min(w, h):.1f} × {max(w, h):.1f} mm area of the "
            f"{floor.depth:g} mm deep pocket on the {floor.side} face. Use a tool of at most "
            f"{math.floor(min(w, h) * 10) / 10:g} mm.")


def face_loop(face):
    outer, _ = face_loops(face)
    return _orient(outer, True) if outer else None


def describe_unreachable(face, plate, joints, plates, tool: float) -> str:
    """'a 3 × 20 mm area (the slot for Divider) ...'"""
    lp = face_loop(face)
    pts = loop_polyline(lp, 10) if lp else []
    if pts:
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    else:
        w = h = cx = cy = 0.0
    mate = ""
    p = local_to_world(plate, cx, cy)
    for j in joints:
        if plate.index not in (j.a, j.b, getattr(j, "partner", -1)):
            continue
        if _point_near(j.region, p, 0.5):
            other = j.b if j.a == plate.index else j.a
            if 0 <= other < len(plates):
                mate = f" at the joint with '{plates[other].name}'"
            break
    narrow = min(w, h)
    return (f"the {tool:g} mm tool can't reach a {min(w, h):.1f} × {max(w, h):.1f} mm area{mate}. "
            f"Use a tool of at most {math.floor(narrow * 10) / 10:g} mm, or cut this material on the laser.")


def loops_of(faces_):
    out = []
    for f in faces_:
        lp = face_loop(f)
        if lp and abs(loop_area(lp)) > 1e-6:
            out.append(lp)
    return out
