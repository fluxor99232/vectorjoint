"""Joint detection and generation.

Model rule: where two plates meet they either overlap (both run to the outer
edge) or touch (one plate stops at the face of the other, which is how most
people model). Touching joints are first
turned into overlapping ones by extending the plate that stops.

Every region of space that belongs to two or more plates is then given to
exactly one of them:

* a region shared by 3+ plates (a box corner) goes to one "corner owner";
* the remaining two-plate region of each joint is cut into segments along the
  joint line and the segments alternate between the two plates.

Whether a joint becomes finger joint, tab-and-slot or cross-halving depends on
whether each plate has material on one side of the overlap (its edge is in the
joint) or on both sides (the other plate goes through it).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .occ import (
    translate,
    bbox,
    bbox_overlap,
    centroid,
    common,
    cut_many,
    faces,
    fuse_many,
    oriented_box,
    plane_of,
    point_in_solid,
    prism,
    solids,
    unify,
    unit,
    volume,
)
from .plates import Plate
from .settings import JointOverride, Settings

from OCP.TopAbs import TopAbs_VERTEX
from OCP.TopExp import TopExp_Explorer
from OCP.BRep import BRep_Tool
from .occ import _static
from OCP.TopoDS import TopoDS

_to_vertex = _static(TopoDS, "Vertex")
_pnt = _static(BRep_Tool, "Pnt")

MIN_VOL = 1e-3   # mm^3
MIN_DADO_WALL = 2.0   # mm of material kept between a hidden dado's groove and an edge

KINDS = ("fingers", "tabs", "dado", "halving", "split", "split_shared", "dovetail", "butt", "none")
SPLIT_STYLES = ("alternate", "shared")   # split joints: tabs alternate between the halves | every
                                         # slot holds a tab of each half, reaching to the middle
                                         # (settings.split_style "auto": alternate when each half
                                         # gets MIN_ALTERNATING_TABS, else shared)
KIND_LABELS = {"fingers": "fingers", "tabs": "tabs and slots", "halving": "a halving joint",
               "split": "a split joint", "butt": "a butt joint"}


def vertices(shape) -> np.ndarray:
    pts = []
    exp = TopExp_Explorer(shape, TopAbs_VERTEX)
    while exp.More():
        p = _pnt(_to_vertex(exp.Current()))
        pts.append((p.X(), p.Y(), p.Z()))
        exp.Next()
    return np.array(pts) if pts else np.zeros((0, 3))


@dataclass
class Segment:
    s0: float
    s1: float
    owner: int   # plate index that keeps this piece
    side: int = 0  # split joints: which half of the split plate this tab belongs to (+1 / -1)
    shared: bool = False   # split joints, shared style: a tab of both halves, each to the middle


@dataclass
class Joint:
    key: str
    a: int
    b: int
    region: object                 # the two-plate overlap (solid)
    direction: np.ndarray          # unit vector along the joint line
    s0: float
    s1: float
    center: np.ndarray
    edge_a: bool                   # plate a has its edge in the joint
    edge_b: bool
    auto_kind: str
    kind: str = ""
    segments: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    end_owner: tuple = (None, None)   # corner owner constraint at s0 / s1 (plate index or None)
    open_a: tuple = (True, True)       # plate a has no material beyond s0 / s1
    open_b: tuple = (True, True)
    split: int = -1                    # split joints: index of the plate that is cut in two
    partner: int = -1                  # pre-split joints: second half (coplanar with a), b is crossed
    split_style: str = ""              # split joints: "alternate" | "shared"
    dado: tuple = ()                   # dado joints: (grooved, inserted, depth, side, setback)
    blocked: list = field(default_factory=list)   # angled joints: [(plate, (q0, q1), core piece)] square
                                                  # plates the joint runs into, which take the crossing

    @property
    def length(self) -> float:
        return self.s1 - self.s0

    def describe(self, plates) -> str:
        return f"{plates[self.a].name} ↔ {plates[self.b].name}"


@dataclass
class Corner:
    plates: frozenset
    region: object
    owner: int
    center: np.ndarray


@dataclass
class JointResult:
    joints: list
    corners: list
    warnings: list
    info: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# 1. butt joints -> overlapping joints

def extend_butt_joints(plates: list[Plate], tol: float = 0.02) -> list[str]:
    msgs = []
    for A in plates:
        pieces = []
        boxA = bbox(A.original)
        for B in plates:
            if B is A or A.parallel_to(B):
                continue
            if not bbox_overlap(boxA, bbox(B.original), tol=max(B.thickness, 0.5)):
                continue
            for f in faces(A.original):
                pl = plane_of(f)
                if pl is None:
                    continue
                o, nf = pl
                dot = float(np.dot(nf, B.normal))
                if abs(abs(dot) - 1) > 1e-4:
                    piece = _edge_contact(A, B, f, nf, dot, tol, plates)
                    if piece is not None:
                        pieces.append(piece)
                        msgs.append(f"extended '{A.name}' into '{B.name}' (it only touched along an edge)")
                    continue
                off = float(np.dot(B.normal, o))
                # face touches B's bottom plane from below, pointing up into B
                if dot > 0 and abs(off - B.bottom) < tol:
                    vec = nf * B.thickness
                elif dot < 0 and abs(off - B.top) < tol:
                    vec = nf * B.thickness
                else:
                    continue
                piece = common(prism(f, vec), B.original)
                if volume(piece) > MIN_VOL:
                    pieces.append(piece)
                    msgs.append(f"extended '{A.name}' into '{B.name}'")
        if pieces:
            try:
                A.extended = unify(fuse_many([A.original] + pieces))
                ss = solids(A.extended)
                if len(ss) == 1:
                    A.extended = ss[0]
            except Exception as e:  # pragma: no cover
                A.warnings.append(f"could not extend butt joints: {e}")
                A.extended = A.original
        else:
            A.extended = A.original
    return msgs


EDGE_CONTACT_MAX_ANGLE = 45.0   # degrees between an end face and the face it rests on


def _edge_contact(A: Plate, B: Plate, f, nf, dot: float, tol: float, plates=()):
    """A's end face rests on B's face at an angle, touching it along an edge only
    (a part tilted a little, its square end standing on another): extend A along
    its own plane through B, ending in B's far face, so that the two overlap like a
    bevelled butt joint. Returns the added piece, or None."""
    nb = np.asarray(B.normal, float)
    if abs(float(np.dot(nf, A.normal))) > PERP_TOL:
        return None                         # not an end face (a face of A's own sides)
    if abs(dot) < math.cos(math.radians(EDGE_CONTACT_MAX_ANGLE)):
        return None
    pts = _shape_points(f)
    if not len(pts):
        return None
    # distance of the face's points outside B's near face (A approaches from that side)
    h = (B.bottom - pts @ nb) if dot > 0 else (pts @ nb - B.top)
    if abs(float(h.min())) > max(tol, 0.05) or float(h.max()) > B.thickness:
        return None
    hmax = float(h.max())
    if hmax < tol:
        return None
    length = (hmax + B.thickness) / abs(dot) + 1.0
    out = -nb if dot > 0 else nb            # from B towards A
    zone = fuse_many([B.original, translate(B.original, out * (hmax + tol))])
    piece = common(prism(f, np.asarray(nf, float) * length), zone)
    if volume(piece) <= MIN_VOL:
        return None
    # where A passes through the middle of another part (a tab through a wall), that
    # joint holds it: no extension there, or that part would get a sliver of a notch
    lo, hi = bbox(piece)
    size = 4 * float(np.linalg.norm(np.asarray(hi) - np.asarray(lo))) + 100
    mid = (np.asarray(lo, float) + np.asarray(hi, float)) / 2
    slabs = []
    for C in plates:
        if C is A or C is B or C.parallel_to(A) or C.parallel_to(B):
            continue
        if not bbox_overlap(bbox(C.original), bbox(A.original)) or \
                volume(common(C.original, A.original)) <= MIN_VOL:
            continue
        hc = _shape_points(C.original) @ np.asarray(A.normal, float)
        if not (hc.min() < A.bottom - 0.05 and hc.max() > A.top + 0.05):
            continue                        # C ends at A: a corner, extend A into it
        n = np.asarray(C.normal, float)
        x = unit(np.cross(n, [1.0, 0, 0] if abs(n[0]) < 0.9 else [0, 1.0, 0]))
        y = np.cross(n, x)
        o = mid + n * (C.bottom - float(mid @ n)) - x * size / 2 - y * size / 2
        slabs.append(oriented_box(o, x, n, size, size, C.thickness))
    if slabs:
        piece = cut_many(piece, slabs)
    return piece if volume(piece) > MIN_VOL else None


# ---------------------------------------------------------------------------
# angled joints
#
# Lasers and routers cut square to the sheet. Where two plates meet at an angle,
# every cut on a plate is therefore made square to that plate: a plate that
# gives way to another loses the whole footprint of the other's material
# through its own thickness (``_sweep``), so slots come out wider than the
# sheet and shoulders are set back; and a finger or tab of a plate that has its
# edge in the joint is a box in its own plane, cut square at its end
# (``_angled_cuts``). The end is either flush (nothing sticks out past the other
# plate's far face) or full (the finger fills its slot, a corner sticks out).

PERP_TOL = 1e-3


def perpendicular(A: Plate, B: Plate) -> bool:
    return abs(float(np.dot(A.normal, B.normal))) < PERP_TOL


def _frame_box(axes, ranges):
    """Box spanning ``ranges[i]`` (absolute coordinates x . axes[i]) along three
    orthonormal axes."""
    e = [np.asarray(a, float) for a in axes]
    r = [tuple(map(float, x)) for x in ranges]
    if float(np.dot(np.cross(e[0], e[1]), e[2])) < 0:
        e[1] = -e[1]
        r[1] = (-r[1][1], -r[1][0])
    origin = sum(ax * rr[0] for ax, rr in zip(e, r))
    return oriented_box(origin, e[0], e[2], r[0][1] - r[0][0], r[1][1] - r[1][0], r[2][1] - r[2][0])


def _in_plane(P: Plate, d) -> np.ndarray:
    """The direction in P's plane square to the joint line d."""
    return unit(np.cross(P.normal, d))


def _crossings(P: Plate, Q: Plate, u) -> list:
    """Where Q's faces cross P's faces, as coordinates along u (in P's plane, square
    to the joint line): [(P face, Q face, x . u)]."""
    n, m = np.asarray(P.normal, float), np.asarray(Q.normal, float)
    c = float(n @ m)
    out = []
    for hp in (P.bottom, P.top):
        for hq in (Q.bottom, Q.top):
            beta = (hq - c * hp) / (1 - c * c)
            out.append((hp, hq, beta * float(m @ u)))
    return out


@dataclass
class Reach:
    """How an edge of plate P (direction u: from P's body towards the joint) passes
    through plate Q: shoulder ``lo`` (P must stop here not to dig into Q), ``flush``
    (furthest an end square to P can go without sticking out of Q's far face) and
    ``full`` (where it fills Q's thickness, a corner sticking out)."""
    u: np.ndarray
    lo: float
    flush: float
    full: float
    mid: float          # where Q's mid plane crosses P's mid plane


def reach(P: Plate, Q: Plate, d, hint) -> Reach:
    """``hint``: a direction from P's body towards Q."""
    u = _in_plane(P, d)
    if float(np.asarray(hint, float) @ u) < 0:
        u = -u
    xs = _crossings(P, Q, u)
    near, far = [], []
    for hp in (P.bottom, P.top):
        here = sorted(x for a, _, x in xs if a == hp)
        near.append(here[0])
        far.append(here[1])
    n, m = np.asarray(P.normal, float), np.asarray(Q.normal, float)
    c = float(n @ m)
    mid = (Q.mid - c * P.mid) / (1 - c * c) * float(m @ u)
    return Reach(u, min(near), min(far), max(far), mid)


def _plate_box(P: Plate, d, s, urange, u, pad=0.0):
    """Box of P's thickness (plus ``pad``), over s = (s0, s1) along d and urange along u."""
    return _frame_box([u, d, P.normal], [urange, s, (P.bottom - pad, P.top + pad)])


def _hull2d(pts: np.ndarray) -> np.ndarray:
    pts = np.unique(np.round(pts, 9), axis=0)
    if len(pts) < 3:
        return pts
    pts = pts[np.lexsort((pts[:, 1], pts[:, 0]))]

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def half(ps):
        h = []
        for p in ps:
            while len(h) >= 2 and cross(h[-2], h[-1], p) <= 1e-12:
                h.pop()
            h.append(p)
        return h
    lower, upper = half(pts), half(pts[::-1])
    return np.array(lower[:-1] + upper[:-1])


def _shape_points(shape) -> np.ndarray:
    from .occ import curve_points, edges as _edges
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAbs import GeomAbs_Line
    pts = [vertices(shape)]
    for e in _edges(shape):
        if BRepAdaptor_Curve(e).GetType() != GeomAbs_Line:
            pts.append(np.array(curve_points(e, 0.02)))
    pts = [p for p in pts if len(p)]
    return np.vstack(pts) if pts else np.zeros((0, 3))


def _sweep(shape, P: Plate, pad: float = 1.0):
    """What P has to give up so that ``shape`` fits with every cut square to P: the
    part of ``shape`` inside P's thickness, swept through it (convex hull of its
    footprint on P's plane). None if nothing is left."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    if shape is None:
        return None
    n = np.asarray(P.normal, float)
    lo, hi = bbox(shape)
    span = float(np.linalg.norm(hi - lo)) + 4 * P.thickness + 10
    c = (lo + hi) / 2
    e1 = unit(np.cross(n, [1.0, 0, 0] if abs(n[0]) < 0.9 else [0, 1.0, 0]))
    e2 = np.cross(n, e1)
    slab = _frame_box([e1, e2, n], [(c @ e1 - span, c @ e1 + span), (c @ e2 - span, c @ e2 + span),
                                    (P.bottom, P.top)])
    inside = common(shape, slab)
    if volume(inside) <= MIN_VOL:
        return None
    pts = _shape_points(inside)
    hull = _hull2d(np.column_stack([pts @ e1, pts @ e2]))
    if len(hull) < 3:
        return None
    z0 = P.bottom - pad
    poly = BRepBuilderAPI_MakePolygon()
    from .occ import pnt
    for x, y in hull:
        poly.Add(pnt(e1 * x + e2 * y + n * z0))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
    return prism(face, n * (P.thickness + 2 * pad))


def _para(A: Plate, B: Plate, d, s):
    """A box in A's thickness, over s = (s0, s1) along d, spanning where B crosses
    it: inside B's thickness it is exactly the crossing of the two plates."""
    u = _in_plane(A, d)
    xs = [x for _, _, x in _crossings(A, B, u)]
    return _plate_box(A, d, s, (min(xs), max(xs)), u)


# ---------------------------------------------------------------------------
# 2. overlap analysis

def _corner_owner(group, plates: list[Plate], settings: Settings) -> int:
    # a corner with plates meeting at an angle goes to a plate square to the others:
    # only that one can keep it with square cuts
    square = [i for i in group if all(perpendicular(plates[i], plates[j]) for j in group if j != i)]
    if square and len(square) < len(group):
        group = square

    def key(i):
        p = plates[i]
        pr = settings.part(p.name).priority if settings.corner_owner == "priority" else 0
        return (pr, round(p.face_area, 1), -i)
    return max(group, key=key)


def find_joints(plates: list[Plate], settings: Settings) -> JointResult:
    warnings: list[str] = []
    shapes = {p.index: p.extended for p in plates}
    boxes = {p.index: bbox(shapes[p.index]) for p in plates}
    raw_pairs = []   # (i, j, piece)
    cop_pairs = []   # (i, j, piece) of coplanar plates

    n = len(plates)
    for ii in range(n):
        for jj in range(ii + 1, n):
            A, B = plates[ii], plates[jj]
            if not bbox_overlap(boxes[A.index], boxes[B.index]):
                continue
            inter = common(shapes[A.index], shapes[B.index])
            pieces = [s for s in solids(inter) if volume(s) > MIN_VOL]
            if not pieces:
                continue
            if A.parallel_to(B):
                if _coplanar(A, B):
                    # two halves of one plate, modelled separately, butting into the same
                    # plate from both sides: handled below as a split joint
                    for pc in pieces:
                        cop_pairs.append((A.index, B.index, pc))
                    continue
                warnings.append(f"'{A.name}' and '{B.name}' are parallel and overlap - "
                                "they will both be cut as drawn")
                continue
            for pc in pieces:
                raw_pairs.append((A.index, B.index, pc))

    # 3+-plate regions
    corners: list[Corner] = []
    cores = []
    for i, j, pc in raw_pairs:
        others = []
        pbox = bbox(pc)
        for p in plates:
            if p.index in (i, j) or not bbox_overlap(pbox, boxes[p.index]):
                continue
            c = common(pc, shapes[p.index])
            if volume(c) > MIN_VOL:
                others.append(p.index)
                for cs in solids(c):
                    if volume(cs) <= MIN_VOL:
                        continue
                    group = frozenset((i, j, p.index))
                    if any(frozenset((x, y)) <= group for x, y, _ in cop_pairs):
                        continue    # belongs to a pre-split joint
                    cen = centroid(cs)
                    if not any(k.plates == group and np.linalg.norm(k.center - cen) < 1e-3 for k in corners):
                        corners.append(Corner(group, cs, _corner_owner(group, plates, settings), cen))
        core = cut_many(pc, [shapes[k] for k in others]) if others else pc
        for cs in solids(core):
            if volume(cs) > MIN_VOL:
                cores.append((i, j, cs))

    # merge corner regions shared by 4+ plates is not needed: each triple keeps one owner,
    # and overlapping corner regions with different owners are reconciled when applying.

    joints = []
    counts: dict[tuple, int] = {}
    for i, j, core in cores:
        counts[(i, j)] = counts.get((i, j), 0) + 1
    seen: dict[tuple, int] = {}
    for i, j, core in cores:
        A, B = plates[i], plates[j]
        seen[(i, j)] = seen.get((i, j), 0) + 1
        names = sorted([A.name, B.name])
        key = f"{names[0]} | {names[1]}"
        if counts[(i, j)] > 1:
            key += f" #{seen[(i, j)]}"
        jt = _analyse(key, A, B, core, shapes, plates, corners)
        joints.append(jt)

    # halves of a plate meeting inside a crossing plate
    pcount: dict[tuple, int] = {}
    pending = []
    for i, j, pc in cop_pairs:
        pbox = bbox(pc)
        for Q in plates:
            if Q.index in (i, j) or Q.parallel_to(plates[i]) or not bbox_overlap(pbox, boxes[Q.index]):
                continue
            region = common(pc, shapes[Q.index])
            if volume(region) <= MIN_VOL:
                continue
            others = [shapes[p.index] for p in plates if p.index not in (i, j, Q.index)
                      and bbox_overlap(pbox, boxes[p.index])]
            core = cut_many(region, others) if others else region
            for cs in solids(core):
                if volume(cs) > MIN_VOL:
                    pending.append((i, j, Q.index, cs))
                    pcount[(i, j, Q.index)] = pcount.get((i, j, Q.index), 0) + 1
    pseen: dict[tuple, int] = {}
    for i, j, q, cs in pending:
        A1, A2, Q = plates[i], plates[j], plates[q]
        pseen[(i, j, q)] = pseen.get((i, j, q), 0) + 1
        n1, n2 = sorted([A1.name, A2.name])
        key = f"{n1} + {n2} | {Q.name}"
        if pcount[(i, j, q)] > 1:
            key += f" #{pseen[(i, j, q)]}"
        d = unit(np.cross(A1.normal, Q.normal))
        vs = vertices(cs)
        proj = vs @ d
        s0, s1 = float(proj.min()), float(proj.max())
        c = centroid(cs)
        c = c + d * ((s0 + s1) / 2 - float(c @ d))
        joints.append(Joint(key=key, a=i, b=q, region=cs, direction=d, s0=s0, s1=s1, center=c,
                            edge_a=True, edge_b=False, auto_kind="split", partner=j))
    return JointResult(joints, corners, warnings)


def _coplanar(A: Plate, B: Plate, tol: float = 0.05) -> bool:
    if abs(A.thickness - B.thickness) > tol:
        return False
    sa = 1.0 if float(np.dot(A.normal, B.normal)) > 0 else -1.0
    return abs(A.mid - sa * B.mid) < tol


def _halving_options(jt: Joint) -> tuple[bool, bool]:
    """(option A works, option B works): can each plate slide in from an open end?"""
    return (jt.open_b[0] and jt.open_a[1]), (jt.open_a[0] and jt.open_b[1])


def promote_splits(joints: list[Joint]) -> None:
    """Two plates that pass right through each other where no halving slot can open to
    an edge (a raised bottom through a divider) can't both stay in one piece.
    Mark every crossing of such a pair as a split joint."""
    bad = {(j.a, j.b) for j in joints if j.auto_kind == "halving" and not any(_halving_options(j))}
    for j in joints:
        if (j.a, j.b) in bad and j.auto_kind == "halving":
            j.auto_kind = "split"


def _ends_in_square_plates(A: Plate, B: Plate, d, core, s0, s1, shapes, plates):
    """An angled joint that runs into a plate square to the joint line (a side wall
    next to a slanted front and bottom) stops at that plate's face: inside its
    thickness, the crossing of A and B goes to that plate (``build``), which can
    keep it with square cuts. Returns (s0, s1, [(plate, (q0, q1), core piece)])."""
    blocked = []
    for Q in plates:
        if Q.index in (A.index, B.index):
            continue
        nd = float(np.dot(Q.normal, d))
        if abs(abs(nd) - 1) > PERP_TOL:
            continue
        q0, q1 = (Q.bottom, Q.top) if nd > 0 else (-Q.top, -Q.bottom)
        if q1 <= s0 + 1e-6 or q0 >= s1 - 1e-6:
            continue
        crossing = _para(A, B, d, (q0, q1))
        if volume(common(crossing, shapes[Q.index])) <= MIN_VOL:
            continue        # Q doesn't reach the joint
        blocked.append((Q.index, (q0, q1), None))
    if not blocked:
        return s0, s1, []
    mid = (s0 + s1) / 2
    for _, (q0, q1), _ in blocked:
        if (q0 + q1) / 2 < mid:
            s0 = max(s0, q1)
        else:
            s1 = min(s1, q0)
    out = []
    for i, (q0, q1), _ in blocked:
        piece = common(core, _frame_box(*_line_frame(d, core, (q0, q1))))
        out.append((i, (q0, q1), piece if volume(piece) > MIN_VOL else None))
    return s0, s1, out


def _line_frame(d, shape, s):
    """Axes and ranges of a box over s along d, large enough to hold ``shape`` across."""
    d = np.asarray(d, float)
    lo, hi = bbox(shape)
    span = float(np.linalg.norm(hi - lo)) + 10
    c = (lo + hi) / 2
    x = unit(np.cross(d, [1.0, 0, 0] if abs(d[0]) < 0.9 else [0, 1.0, 0]))
    y = np.cross(d, x)
    return [x, y, d], [(c @ x - span, c @ x + span), (c @ y - span, c @ y + span), s]


def _analyse(key, A: Plate, B: Plate, core, shapes, plates, corners) -> Joint:
    d = unit(np.cross(A.normal, B.normal))
    vs = vertices(core)
    proj = vs @ d
    s0, s1 = float(proj.min()), float(proj.max())
    blocked = []
    if not perpendicular(A, B):
        n0, n1, blocked = _ends_in_square_plates(A, B, d, core, s0, s1, shapes, plates)
        if blocked and n1 - n0 > 1e-3:
            core = common(core, _frame_box(*_line_frame(d, core, (n0, n1))))
            vs = vertices(core)
            s0, s1 = n0, n1
    c = centroid(core)
    c = c + d * ((s0 + s1) / 2 - float(c @ d))
    notes = []

    def across_extent(u):
        pu = vs @ u
        return float(pu.min()), float(pu.max())

    def is_edge(P: Plate):
        u = unit(np.cross(P.normal, d))
        lo, hi = across_extent(u)
        eps = min(0.5, P.thickness / 2, max((s1 - s0) / 4, 0.05))
        inside_both = 0
        tries = 0
        for f in (0.2, 0.5, 0.8):
            base = c + d * ((s0 + (s1 - s0) * f) - float(c @ d))
            cu = float(base @ u)
            p_lo = base + u * (lo - eps - cu)
            p_hi = base + u * (hi + eps - cu)
            tries += 1
            if point_in_solid(shapes[P.index], p_lo) and point_in_solid(shapes[P.index], p_hi):
                inside_both += 1
        return inside_both * 2 <= tries   # edge-type if material on one side only

    edge_a = is_edge(A)
    edge_b = is_edge(B)

    # what is beyond each end of the joint line
    eps = 0.3
    ends = []
    for s, sign in ((s0, -1), (s1, 1)):
        p = c + d * (s + sign * eps - float(c @ d))
        in_a = point_in_solid(shapes[A.index], p)
        in_b = point_in_solid(shapes[B.index], p)
        owner = None
        for k in corners:
            if A.index in k.plates and B.index in k.plates and point_in_solid(k.region, p):
                owner = k.owner
        if owner is not None:
            # material in a shared corner only stays with its owner
            in_a, in_b = owner == A.index, owner == B.index
            if owner not in (A.index, B.index) and not perpendicular(A, B):
                # an angled pair's corner goes to a third plate square to both (``_corner_owner``):
                # that plate closes the end for both
                in_a = in_b = True
        ends.append((in_a, in_b, owner))

    # sanity: overlap should go through both plates
    for P in (A, B):
        lo, hi = across_extent(P.normal)
        if abs((hi - lo) - P.thickness) > 0.05 and abs(float(np.dot(A.normal, B.normal))) < 1e-3:
            notes.append(f"'{P.name}' is only partly overlapped ({hi - lo:.2f} of {P.thickness:g} mm) - "
                         "a blind joint can't be laser cut")
    if abs(float(np.dot(A.normal, B.normal))) > 1e-3:
        ang = math.degrees(math.acos(min(1, abs(float(np.dot(A.normal, B.normal))))))
        notes.append(f"plates meet at {ang:.0f}°: cut square, so the slots are wider than the "
                     "sheet and leave small gaps (glue it)")

    if edge_a and edge_b:
        kind = "fingers"
    elif edge_a or edge_b:
        kind = "tabs"
    else:
        kind = "halving"

    return Joint(key=key, a=A.index, b=B.index, region=core, direction=d, s0=s0, s1=s1, center=c,
                 edge_a=edge_a, edge_b=edge_b, auto_kind=kind, notes=notes, blocked=blocked,
                 end_owner=(ends[0][2], ends[1][2]),
                 open_a=(not ends[0][0], not ends[1][0]), open_b=(not ends[0][1], not ends[1][1]))



# ---------------------------------------------------------------------------
# 3. segmentation

def _pattern(n: int, first: int, other: int):
    return [first if k % 2 == 0 else other for k in range(n)]


def _wants_dado(jt: Joint, plates, settings: Settings) -> bool:
    """A T-joint into a CNC part, with dados chosen for those."""
    if jt.auto_kind != "tabs" or jt.partner >= 0:
        return False
    slot = jt.b if jt.edge_a else jt.a
    return settings.cnc.t_joints == "dado" and settings.process_for(plates[slot].thickness) == "cnc"


def _dado_plan(jt: Joint, plates, settings: Settings) -> str:
    """Set jt.dado, or say why this joint can't be a dado."""
    if jt.partner >= 0 or jt.edge_a == jt.edge_b:
        return "a dado needs one part ending on the face of the other (a T-joint)"
    ins, grooved = (jt.a, jt.b) if jt.edge_a else (jt.b, jt.a)
    G, I = plates[grooved], plates[ins]
    if not perpendicular(G, I):
        return "the parts meet at an angle"
    if settings.process_for(G.thickness) != "cnc":
        return f"'{G.name}' is cut on the laser, which can't cut a groove"
    tool = settings.cnc.tool_diameter
    width = I.thickness + max(0.0, settings.clearance)
    if tool > width + 1e-6:
        return f"the groove ({width:g} mm) is narrower than the {tool:g} mm tool"
    # hidden dado: tongue and groove stop `setback` short of both ends of the joint;
    # the groove's corners get the usual corner reliefs (a T-bone reaches a tool
    # radius past the groove's end), so keep that much plus a wall
    r = tool / 2
    setback = max(settings.cnc.dado_setback, r + MIN_DADO_WALL)
    need = 2 * setback + 2 * tool
    if jt.length < need - 1e-6:
        return f"the joint ({jt.length:.0f} mm) is too short for a hidden dado (needs {need:.0f} mm)"
    depth = G.thickness * min(90.0, max(5.0, settings.cnc.dado_depth)) / 100
    side = 1 if float(centroid(I.original) @ G.normal) > G.mid else -1
    ends = _dado_ends(jt, G, I, plates, depth, side, width, r, setback, tool)
    if ends is None:
        return (f"the joint is too short for a hidden dado once it keeps {setback:g} mm and the "
                "tool's reach from the edges and other joints")
    t0, t1 = ends
    # material on both sides of the groove (not a groove along an edge)
    d = jt.direction
    u = unit(np.cross(G.normal, d))
    h = G.mid + side * (G.thickness / 2 - depth / 2)          # half way down the groove
    for f in (0.25, 0.5, 0.75):
        s = t0 + (t1 - t0) * f
        base = jt.center + d * (s - float(jt.center @ d))
        base = base + np.asarray(G.normal, float) * (h - float(base @ G.normal))
        for sgn in (1, -1):
            if not point_in_solid(G.extended, base + u * sgn * (width / 2 + MIN_DADO_WALL)):
                return f"the groove would run along an edge of '{G.name}'"
    jt.dado = (grooved, ins, depth, side, setback, t0, t1)
    return ""


def _dado_ends(jt: Joint, G: Plate, I: Plate, plates, depth, side, width, r, setback, tool):
    """Where a hidden dado's groove can start and stop: ``setback`` from where the
    joint really ends across the whole groove (a joint end that crosses the groove
    at a slant, like a slanted divider meeting a wall's top edge, ends sooner on
    one side of it), then further in, if needed, until the groove's end with the
    tool's reach for the corner reliefs plus ``MIN_DADO_WALL`` lies inside G and
    clear of every other part. None if no groove of two tool widths is left."""
    d = np.asarray(jt.direction, float)
    nG = np.asarray(G.normal, float)
    u = unit(np.cross(nG, d))
    face = G.mid + side * G.thickness / 2
    zr = sorted((face - side * depth, face))                  # the groove's depth, along nG
    vs = vertices(jt.region)
    us = vs @ u
    ua, ub = float(us.min()), float(us.max())
    big = (jt.s0 - 1, jt.s1 + 1)

    def d_range(u0, u1):
        piece = common(jt.region, _frame_box([u, d, nG], [(u0, u1), big, (zr[0] - 1e-3, zr[1] + 1e-3)]))
        if volume(piece) <= 1e-6:
            return None
        p = vertices(piece) @ d
        return float(p.min()), float(p.max())
    edge = 0.05
    rs = [x for x in (d_range(ua, ua + edge), d_range(ub - edge, ub)) if x]
    if not rs:
        return None
    s0 = max(x[0] for x in rs)
    s1 = min(x[1] for x in rs)
    reach = r + MIN_DADO_WALL                                    # relief past the groove, plus a wall
    others = [p for p in plates if p.index not in (G.index, I.index)]
    gb = bbox(G.extended)
    others = [p for p in others if bbox_overlap(gb, bbox(p.extended))]

    def clear(t, sign):
        """Is the groove's end at t (sign: +1 = the end towards s1) far enough from everything?"""
        dd = (t - reach, t + reach)
        zone = _frame_box([u, d, nG], [(ua - reach, ub + reach), dd, zr])
        if volume(zone) - volume(common(zone, G.extended)) > 1e-3:
            return False                                         # it would break through an edge
        zb = bbox(zone)
        return not any(bbox_overlap(zb, bbox(p.extended)) and volume(common(zone, p.extended)) > 1e-3
                       for p in others)

    step = max(1.0, r / 2)
    t0, t1 = s0 + setback, s1 - setback
    while t1 - t0 >= 2 * tool and not clear(t0, -1):
        t0 += step
    while t1 - t0 >= 2 * tool and not clear(t1, 1):
        t1 -= step
    if t1 - t0 < 2 * tool - 1e-6:
        return None
    return t0, t1


def _dado_slab(jt: Joint, plates, size: float):
    """The part of space within the dado depth of the grooved plate's face (and beyond it)."""
    grooved, _, depth, side = jt.dado[:4]
    G = plates[grooved]
    z = np.asarray(G.normal, float) * side                  # out of the face the groove opens to
    h0 = G.mid + side * (G.thickness / 2 - depth)            # groove floor, along G.normal
    p0 = jt.center + np.asarray(G.normal, float) * (h0 - float(jt.center @ G.normal))
    ref = np.array([1.0, 0, 0]) if abs(z[0]) < 0.9 else np.array([0, 1.0, 0])
    x = unit(np.cross(z, ref))
    y = np.cross(z, x)
    return oriented_box(p0 - x * size / 2 - y * size / 2, x, z, size, size, size / 2)


def segment_joint(jt: Joint, plates: list[Plate], settings: Settings) -> None:
    ov: JointOverride = settings.joint(jt.key)
    kind = jt.auto_kind if ov.kind == "auto" else ov.kind
    if ov.kind == "auto" and _wants_dado(jt, plates, settings):
        kind = "dado"
    jt.split_style = ""
    if kind in ("split", "split_shared"):
        style = settings.split_style if ov.kind == "auto" else "alternate"
        if kind == "split_shared":
            style = "shared"
        elif style not in SPLIT_STYLES:          # auto
            style = "alternate" if _alternating_tabs(jt, plates, settings, ov) >= MIN_ALTERNATING_TABS \
                else "shared"
        jt.split_style = style
        kind = "split"
    segment_joint_kind(jt, plates, settings, kind, ov)


MIN_ALTERNATING_TABS = 2   # automatic split style: alternating tabs only when each half gets this many


def _split_widths(jt: Joint, plates, settings: Settings):
    a, b = jt.a, jt.b
    tmin = min(plates[a].thickness, plates[b].thickness)
    tmax = max(plates[a].thickness, plates[b].thickness)
    if jt.partner >= 0:
        tmax = max(tmax, plates[jt.partner].thickness)
    return settings.tab_for(tmax), max(2.0, 0.8 * tmin)


def _alternating_tabs(jt: Joint, plates, settings: Settings, ov) -> int:
    """How many tabs each half of a split part gets with alternating tabs."""
    w, min_seg = _split_widths(jt, plates, settings)
    n = ov.count if ov.count > 0 else max(1, round(jt.length / w))
    return (_split_count(n, jt.length, min_seg, "alternate") - 1) // 4


def _split_count(n: int, L: float, min_seg: float, style: str) -> int:
    """Segments of a split joint: whole, tab, whole, ..., whole. Alternating
    tabs need 4k+1 (as many tabs for each half); shared ones 2k+1."""
    k = 4 if style == "alternate" else 2
    lo = 5 if style == "alternate" else 3
    n = max(lo, k * round((n - 1) / k) + 1)
    while n > lo and L / n < min_seg:
        n -= k
    return n


def segment_joint_kind(jt: Joint, plates: list[Plate], settings: Settings, kind: str, ov) -> None:
    jt.kind = kind
    jt.dado = ()
    a, b = jt.a, jt.b
    L = jt.length
    tmin = min(plates[a].thickness, plates[b].thickness)
    tmax = max(plates[a].thickness, plates[b].thickness)
    jt.segments = []

    if kind == "none":
        return

    if kind == "dado":
        why = _dado_plan(jt, plates, settings)
        if why:
            kind = jt.kind = "tabs" if (jt.edge_a != jt.edge_b) else jt.auto_kind
            if ov.kind == "dado":
                jt.notes.append(f"no dado here: {why}; made {KIND_LABELS.get(kind, kind)} instead")
            if kind != "tabs":
                return segment_joint_kind(jt, plates, settings, kind, ov)
        else:
            grooved, ins, _, _, _, t0, t1 = jt.dado
            jt.segments = [Segment(jt.s0, t0, grooved),
                           Segment(t0, t1, ins),
                           Segment(t1, jt.s1, grooved)]
            return

    if kind == "butt":
        # whole overlap to one plate: the one that is pierced (T) or the larger one
        if jt.edge_a and not jt.edge_b:
            owner = b
        elif jt.edge_b and not jt.edge_a:
            owner = a
        else:
            owner = max((a, b), key=lambda i: plates[i].face_area)
        if ov.flip:
            owner = b if owner == a else a
        jt.segments = [Segment(jt.s0, jt.s1, owner)]
        return

    if jt.partner >= 0:
        # a, partner: the two halves; b: the plate they meet in
        jt.segments = []
        if kind == "none":
            return
        if kind != "split":
            jt.kind = "butt"
            jt.segments = [Segment(jt.s0, jt.s1, b)]
            return
        h1, h2 = (jt.partner, a) if ov.flip else (a, jt.partner)
        w = settings.tab_for(max(tmax, plates[jt.partner].thickness))
        min_seg = max(2.0, 0.8 * tmin)
        n = ov.count if ov.count > 0 else max(1, round(L / w))
        step = L / _split_count(n, L, min_seg, jt.split_style)
        n = round(L / step)
        if jt.split_style == "shared":
            for k in range(n):
                jt.segments.append(Segment(jt.s0 + k * step, jt.s0 + (k + 1) * step,
                                           b if k % 2 == 0 else a, shared=k % 2 == 1))
            return
        half = h1
        for k in range(n):
            if k % 2 == 0:
                owner = b
            else:
                owner, half = half, (h2 if half == h1 else h1)
            jt.segments.append(Segment(jt.s0 + k * step, jt.s0 + (k + 1) * step, owner))
        return

    if kind == "split":
        jt.segments = []
        if jt.split not in (a, b):
            return
        P, Q = jt.split, (b if jt.split == a else a)
        w = settings.tab_for(tmax)
        min_seg = max(2.0, 0.8 * tmin)
        n = ov.count if ov.count > 0 else max(1, round(L / w))
        n = _split_count(n, L, min_seg, jt.split_style)  # Q, tab, Q, tab, ..., Q
        step = L / n
        side = 1
        shared = jt.split_style == "shared"
        for k in range(n):
            if k % 2 == 0:
                jt.segments.append(Segment(jt.s0 + k * step, jt.s0 + (k + 1) * step, Q))
            else:
                jt.segments.append(Segment(jt.s0 + k * step, jt.s0 + (k + 1) * step, P,
                                           0 if shared else side, shared))
                side = -side
        return

    if kind == "halving":
        split = ov.halving_split if ov.halving_split != 0.5 else settings.halving_split
        m = jt.s0 + L * min(0.95, max(0.05, split))
        # option A: b slotted from s0, a slotted from s1
        okA = jt.open_b[0] and jt.open_a[1]
        okB = jt.open_a[0] and jt.open_b[1]
        useA = okA or not okB
        if not okA and not okB:
            jt.notes.append("neither plate can slide in from an edge here - check the slots")
        if ov.flip:
            useA = not useA
        if useA:
            jt.segments = [Segment(jt.s0, m, a), Segment(m, jt.s1, b)]
        else:
            jt.segments = [Segment(jt.s0, m, b), Segment(m, jt.s1, a)]
        return

    # fingers / tabs ---------------------------------------------------
    if kind == "tabs":
        tab_plate = a if (jt.edge_a and not jt.edge_b) else b if (jt.edge_b and not jt.edge_a) else \
            min((a, b), key=lambda i: plates[i].face_area)
        slot_plate = b if tab_plate == a else a
        w = settings.tab_for(tmax)
    else:
        tab_plate = slot_plate = None
        w = settings.finger_for(tmax)

    c0, c1 = jt.end_owner
    c0 = c0 if c0 in (a, b) else None
    c1 = c1 if c1 in (a, b) else None

    min_seg = max(2.0, 0.8 * tmin)
    if ov.count > 0:
        nseg = ov.count
    else:
        nseg = max(1, round(L / w))
        nseg = max(nseg, settings.min_fingers if kind == "fingers" else 3)
        if c0 is not None and c1 is not None:
            want_odd = c0 == c1
        else:
            want_odd = True
        if (nseg % 2 == 1) != want_odd:
            nseg += 1 if (L / (nseg + 1) >= min_seg) else -1
        while nseg > 2 and L / nseg < min_seg:
            nseg -= 2
        nseg = max(1, nseg)

    other = lambda i: b if i == a else a
    if c0 is not None:
        first = c0
    elif c1 is not None:
        first = c1 if nseg % 2 == 1 else other(c1)
    elif kind == "tabs":
        first = slot_plate
    else:
        first = max((a, b), key=lambda i: (plates[i].face_area, -i))
    if kind == "tabs" and c0 is None and c1 is None and nseg == 1:
        first = tab_plate  # a single tab
    owners = _pattern(nseg, first, other(first))
    if ov.flip:
        owners = [other(o) for o in owners]
    step = L / nseg
    jt.segments = [Segment(jt.s0 + k * step, jt.s0 + (k + 1) * step, owners[k]) for k in range(nseg)]

    if c0 is not None and owners[0] != c0 or c1 is not None and owners[-1] != c1:
        jt.notes.append("finger pattern doesn't match the corner - a small corner piece may come loose")


def _dovetail_joints(plates, settings: Settings) -> list:
    """Edge-to-edge seams between coplanar plates of the same thickness: dovetail
    keys where they fit (``dovetail.py``). Run on the plates' shapes after all
    other joints are cut, so keys keep clear of them."""
    from . import dovetail as DT
    out = []
    seams = DT.find_seams(plates)
    counts: dict[tuple, int] = {}
    for sm in seams:
        counts[(sm.a, sm.b)] = counts.get((sm.a, sm.b), 0) + 1
    seen: dict[tuple, int] = {}
    for sm in seams:
        A, B = plates[sm.a], plates[sm.b]
        seen[(sm.a, sm.b)] = seen.get((sm.a, sm.b), 0) + 1
        names = sorted([A.name, B.name])
        key = f"{names[0]} | {names[1]}"
        if counts[(sm.a, sm.b)] > 1:
            key += f" #{seen[(sm.a, sm.b)]}"
        ov = settings.joint(key)
        t = A.thickness
        to_w = DT.seam_trsf(sm, A)
        L = sm.length
        p0, p1 = DT._world(A, sm.p0), DT._world(A, sm.p1)
        d = unit(p1 - p0)
        jt = Joint(key=key, a=sm.a, b=sm.b, region=None, direction=d, s0=float(p0 @ d), s1=float(p1 @ d),
                   center=(p0 + p1) / 2, edge_a=True, edge_b=True, auto_kind="dovetail")
        jt.kind = "none" if ov.kind == "none" else "dovetail"
        r = DT.rounding(t, settings.process_for(t), settings.cnc.tool_diameter)
        depth, neck, head = DT.key_size(t, r, settings.dovetail_depth, settings.dovetail_width)
        margin = DT.margin_for(t, r, depth)            # from the ends, other joints, holes, edges
        alternate = settings.dovetail_style == "alternate"
        # one-sided: the bigger part gets the keys, the smaller keeps a straight edge (sockets)
        first_into_b = volume(A.shape) >= volume(B.shape) if not alternate else True
        keys = []
        if jt.kind == "dovetail":
            try:
                xs, dirs = DT.place_keys(sm, A, B, depth, neck, head, r, margin, ov.count,
                                         first_into_b != ov.flip, alternate)
                if xs:
                    keys = DT.cut_keys(sm, A, B, xs, dirs, depth, neck, head, r, max(0.0, settings.clearance))
                    jt.segments = [Segment(jt.s0 + x - head / 2, jt.s0 + x + head / 2, sm.a if s > 0 else sm.b)
                                   for x, s in zip(xs, dirs)]
                else:
                    jt.notes.append(f"no room for dovetail keys ({head:.0f} mm wide, {depth:.0f} mm deep, "
                                    f"{margin:.0f} mm from anything else): left as a plain butt seam")
            except Exception as e:  # pragma: no cover
                jt.notes.append(f"dovetail keys failed: {e}")
        band = DT._poly_face([(0, -1), (L, -1), (L, 1), (0, 1)])
        jt.region = fuse_many(keys + [DT.transform(DT.slab(band, t), to_w)]) if keys else \
            DT.transform(DT.slab(band, t), to_w)
        out.append(jt)
    return out


def _dado_corners(res: JointResult, plates, settings: Settings) -> None:
    """A part inserted in a hidden dado never owns a 3-way corner with the part
    it's grooved into: the tongue stops short of the corner, and owning it would
    put a cube right through the grooved part."""
    inserted = {(jt.dado[0], jt.dado[1]) for jt in res.joints if jt.kind == "dado"}
    for k in res.corners:
        out = {i for g, i in inserted if g in k.plates and i in k.plates}
        if k.owner in out and k.plates - out:
            k.owner = _corner_owner(k.plates - out, plates, settings)


def _dado_notes(joints, plates) -> None:
    """A part with dados in both faces needs machining from both sides."""
    sides: dict[int, set] = {}
    for jt in joints:
        if jt.kind == "dado":
            sides.setdefault(jt.dado[0], set()).add(jt.dado[3])
    for jt in joints:
        if jt.kind == "dado" and len(sides.get(jt.dado[0], ())) > 1:
            jt.notes.append(f"'{plates[jt.dado[0]].name}' has dados in both faces: it needs machining "
                            "from both sides (turn the sheet over)")


# ---------------------------------------------------------------------------
# 4. apply

def _slab(jt: Joint, s0: float, s1: float, size: float):
    d = jt.direction
    ref = np.array([1.0, 0, 0]) if abs(d[0]) < 0.9 else np.array([0, 1.0, 0])
    x = unit(np.cross(d, ref))
    y = np.cross(d, x)
    origin = jt.center + d * (s0 - float(jt.center @ d)) - x * size / 2 - y * size / 2
    return oriented_box(origin, x, d, size, size, s1 - s0)


def _angled_cuts(jt: Joint, plates, settings: Settings, removals, additions, split_tabs, cl, size):
    """Cut an angled joint so that every plate stays square-cut (see ``reach``)."""
    A, B = plates[jt.a], plates[jt.b]
    d = jt.direction
    members = [jt.a, jt.b] + ([jt.partner] if jt.partner >= 0 else [])
    full = settings.angled_ends != "flush"
    big = 4 * max(plates[i].thickness for i in members) + 10
    R = {}
    if jt.partner >= 0:
        for h in (jt.a, jt.partner):
            R[h] = reach(plates[h], B, d, jt.center - centroid(plates[h].original))
    elif not (jt.kind == "split" and jt.split in (jt.a, jt.b)):
        for i, j, e in ((jt.a, jt.b, jt.edge_a), (jt.b, jt.a, jt.edge_b)):
            if e:
                R[i] = reach(plates[i], plates[j], d, jt.center - centroid(plates[i].original))
    blockers = [p for p in plates if p.index not in members]

    def collides(shape):
        bb = bbox(shape)
        return any(bbox_overlap(bb, bbox(p.extended)) and volume(common(shape, p.extended)) > MIN_VOL
                   for p in blockers)

    def lose(m, *shapes):
        removals[m].append(shapes[0])      # the overlap itself (a butt extension can stick out)
        for x in shapes:
            sw = _sweep(x, plates[m])
            if sw is not None:
                removals[m].append(sw)

    # inside a square plate the joint runs into: that plate takes the crossing
    for q, (q0, q1), piece in jt.blocked:
        crossing = _para(A, B, d, (q0, q1))
        additions[q].append(crossing)
        inside = _slab(jt, q0, q1, size)
        for m in (jt.a, jt.b):
            n = len(removals[m])
            if piece is not None:
                lose(m, piece, crossing)
            else:
                lose(m, crossing)
            # what m gives up within q's thickness (a bevelled end, say) is q's too
            for x in removals[m][n:]:
                more = common(common(x, plates[m].extended), inside)
                if volume(more) > MIN_VOL:
                    additions[q].append(more)

    def own(O, r, end, s, sw):
        """O keeps a square-cut finger from its shoulder to ``end``; returns it widened."""
        P = plates[O]
        removals[O].append(_plate_box(P, d, s, (end, end + big), r.u, pad=1.0))
        additions[O].append(_plate_box(P, d, s, (r.lo, end), r.u))
        return _plate_box(P, d, sw, (r.lo, end), r.u)

    for sg in jt.segments:
        first, last = sg.s0 <= jt.s0 + 1e-6, sg.s1 >= jt.s1 - 1e-6
        lo = sg.s0 - (0 if first else cl / 2)
        hi = sg.s1 + (0 if last else cl / 2)
        ilo = sg.s0 + (0 if first else cl / 2)
        ihi = sg.s1 - (0 if last else cl / 2)
        piece = common(jt.region, _slab(jt, lo, hi, size))
        para = _para(A, B, d, (lo, hi))
        O = sg.owner

        if jt.kind == "split" and jt.partner < 0:
            if jt.split not in (jt.a, jt.b):
                continue
            P, Q = jt.split, (jt.b if jt.split == jt.a else jt.a)
            if O == Q:
                lose(P, piece, para)
                continue
            lose(Q, piece, para)
            if sg.side:
                # the tab of one half goes right through Q, to the other half's shoulder
                r = reach(plates[P], plates[Q], d, -sg.side * np.asarray(plates[Q].normal, float))
                tab = _plate_box(plates[P], d, (ilo, ihi), (r.lo, r.full), r.u)
                gone = _plate_box(plates[P], d, (lo, hi), (r.lo - 1.0, r.full), r.u, pad=1.0)
                split_tabs.setdefault((P, Q), {1: [], -1: []})[sg.side].append((tab, gone))
            continue

        if sg.shared and jt.partner >= 0:
            # modelled halves: each keeps a tab to the middle of the crossed plate
            lose(jt.b, piece, para)
            for h in (jt.a, jt.partner):
                removals[h].append(piece)
                own(h, R[h], R[h].mid - cl / 4, (ilo, ihi), (lo, hi))
            continue

        if O in R:
            r = R[O]
            end = r.full if (full or jt.partner >= 0) else r.flush
            if end > r.flush + 1e-6 and jt.partner < 0 and \
                    collides(_plate_box(plates[O], d, (ilo, ihi), (r.flush, end), r.u)):
                end = r.flush
            removals[O].append(piece)
            mat = own(O, r, end, (ilo, ihi), (lo, hi))
        else:
            mat = para
        for m in members:
            if m != O:
                lose(m, piece, mat)


def build(plates: list[Plate], settings: Settings, progress=None) -> JointResult:
    def report(msg, frac):
        if progress:
            progress(msg, frac)

    if settings.extend_butt_joints:
        report("Extending butt joints", 0.15)
        msgs = extend_butt_joints(plates)
    else:
        for p in plates:
            p.extended = p.original
        msgs = []

    report("Finding joints", 0.3)
    res = find_joints(plates, settings)

    promote_splits(res.joints)
    split_of: dict[tuple, int] = {}
    for jt in res.joints:
        if jt.partner >= 0:
            continue
        if (settings.joint(jt.key).kind if settings.joint(jt.key).kind != "auto" else jt.auto_kind) \
                not in ("split", "split_shared"):
            continue
        pair = (jt.a, jt.b)
        P = min(pair, key=lambda i: (plates[i].face_area, -i))   # the bigger plate stays whole
        if settings.joint(jt.key).flip:
            P = jt.b if P == jt.a else jt.a
        split_of.setdefault(pair, P)
    for jt in res.joints:
        jt.split = split_of.get((jt.a, jt.b), -1)

    report("Laying out fingers", 0.55)
    for jt in res.joints:
        segment_joint(jt, plates, settings)
        if jt.kind == "fingers" and jt.segments and len(jt.segments) < 2:
            jt.notes.append("joint is too short for fingers")

    _dado_notes(res.joints, plates)
    _dado_corners(res, plates, settings)

    report("Cutting joints", 0.65)
    removals: dict[int, list] = {p.index: [] for p in plates}
    additions: dict[int, list] = {p.index: [] for p in plates}   # square-cut fingers of angled joints
    split_tabs: dict[tuple, dict] = {}   # (P, Q) -> {+1: [pieces], -1: [pieces]}
    cl = max(0.0, settings.clearance)
    world = 4 * float(np.linalg.norm(np.max([bbox(p.extended)[1] for p in plates], axis=0)
                                     - np.min([bbox(p.extended)[0] for p in plates], axis=0))) + 100
    for jt in res.joints:
        if not jt.segments:
            continue
        size = 4 * max(plates[jt.a].thickness, plates[jt.b].thickness) + 10
        if jt.kind == "dado":
            grooved, ins, depth, side = jt.dado[:4]
            big = 4 * float(np.linalg.norm(bbox(jt.region)[1] - bbox(jt.region)[0])) + size
            slab = _dado_slab(jt, plates, big)
            t0, t1 = jt.dado[5:7]
            region = jt.region
            if cl > 0:
                # clearance across the groove: cl/2 on each side of the inserted part
                n_i = np.asarray(plates[ins].normal, float) * (cl / 2)
                region = fuse_many([region, translate(region, n_i), translate(region, -n_i)])
            # the groove: as long as the tongue (corner reliefs come later, as everywhere)
            groove = common(common(region, slab), _slab(jt, t0, t1, big))
            removals[grooved].append(common(groove, plates[grooved].extended) if cl > 0 else groove)
            # the inserted part keeps only the tongue: the shoulders sit on the face
            tongue = common(common(jt.region, slab), _slab(jt, t0, t1, big))
            rest = cut_many(jt.region, [tongue])
            if volume(rest) > MIN_VOL:
                removals[ins].append(rest)
            continue
        members = [jt.a, jt.b] + ([jt.partner] if jt.partner >= 0 else [])
        if jt.kind == "split" and jt.split_style == "shared" and jt.partner < 0 and jt.split >= 0:
            # the split happens even without tabs to hand out: each half keeps its side of every tab
            Q = jt.b if jt.split == jt.a else jt.a
            split_tabs.setdefault((jt.split, Q), {1: [], -1: []})["shared"] = True
        if not perpendicular(plates[jt.a], plates[jt.b]):
            _angled_cuts(jt, plates, settings, removals, additions, split_tabs, cl, size)
            continue
        for sg in jt.segments:
            losers = [m for m in members if m != sg.owner]
            loser = losers[0]
            lo = sg.s0 - (cl / 2 if sg.s0 > jt.s0 + 1e-6 else 0)
            hi = sg.s1 + (cl / 2 if sg.s1 < jt.s1 - 1e-6 else 0)
            piece = common(jt.region, _slab(jt, lo, hi, size))
            if volume(piece) <= MIN_VOL:
                continue
            if sg.shared and jt.partner >= 0:
                # modelled halves: each keeps the tab on its side of the crossed plate's middle
                Q = plates[jt.b]
                removals[jt.b].append(piece)
                for h, other in ((jt.a, jt.partner), (jt.partner, jt.a)):
                    away = -1 if float(centroid(plates[h].original) @ Q.normal) > Q.mid else 1
                    removals[h].append(common(piece, _halfspace(Q, away, world, -cl / 4)))
                continue
            for m in losers:
                removals[m].append(piece)
            if sg.side:
                split_tabs.setdefault((sg.owner, loser), {1: [], -1: []})[sg.side].append(piece)
    for k in res.corners:
        for i in k.plates:
            if i == k.owner:
                continue
            if all(perpendicular(plates[i], plates[j]) for j in k.plates if j != i):
                removals[i].append(k.region)
            else:
                removals[i].append(k.region)        # a butt extension can stick out of i's thickness
                sw = _sweep(k.region, plates[i])
                if sw is not None:
                    removals[i].append(sw)

    for p in plates:
        shp = p.extended
        if removals[p.index] or additions[p.index]:
            try:
                shp = cut_many(shp, removals[p.index])
                if additions[p.index]:
                    shp = fuse_many([shp] + additions[p.index])
                shp = unify(shp)
            except Exception as e:  # pragma: no cover
                p.warnings.append(f"joint cut failed: {e}")
        ss = [s for s in solids(shp) if volume(s) > MIN_VOL]
        if len(ss) > 1:
            p.warnings.append(f"joints split this part into {len(ss)} pieces")
        p.shape = shp

    if settings.seam_joints == "dovetail":
        report("Dovetail keys", 0.72)
        res.joints += _dovetail_joints(plates, settings)

    if split_tabs:
        report("Splitting parts", 0.75)
        _apply_splits(plates, split_tabs, res, cl)
    if any(not perpendicular(plates[j.a], plates[j.b]) for j in res.joints if j.region is not None
           and not plates[j.a].parallel_to(plates[j.b])):
        for p in plates:
            _square_up(p)
    res.warnings += _overlaps(plates)
    res.info = msgs
    return res


def _square_up(P: Plate) -> None:
    """Safety net for designs with angled joints: keep only material that goes
    through P's whole thickness, so a bevel some joint left behind (e.g. a
    finger of a square joint ending on a slanted part's face) can't reach the
    cut files. Intended shapes are already square, so this only takes away
    leftovers. Parts with pockets are left alone."""
    n = np.asarray(P.normal, float)
    top, bottom, between = [], [], False
    for f in faces(P.shape):
        pl = plane_of(f)
        if pl is None:
            continue
        o, nf = pl
        if abs(abs(float(nf @ n)) - 1) > 1e-6:
            continue
        h = float(n @ o)
        if abs(h - P.top) < 1e-4:
            top.append(f)
        elif abs(h - P.bottom) < 1e-4:
            bottom.append(f)
        else:
            between = True
    if between or not top or not bottom:
        return
    try:
        down = fuse_many([prism(f, -n * P.thickness * 1.01) for f in top])
        up = fuse_many([prism(f, n * P.thickness * 1.01) for f in bottom])
        keep = common(common(P.shape, down), up)
        lost = volume(P.shape) - volume(keep)
        if lost > MIN_VOL:
            P.shape = unify(keep)
            ss = [x for x in solids(P.shape) if volume(x) > MIN_VOL]
            P.warnings = [w for w in P.warnings if "split this part" not in w]
            if len(ss) > 1:
                P.warnings.append(f"joints split this part into {len(ss)} pieces")
    except Exception:  # pragma: no cover
        pass


def _overlaps(plates, limit: float = 0.05) -> list[str]:
    """The joints should never leave two parts sharing material. If a design defeats
    them (unusual modelling), say so instead of exporting parts that won't fit."""
    out = []
    boxes = [bbox(p.shape) for p in plates]
    for i, a in enumerate(plates):
        for j in range(i + 1, len(plates)):
            b = plates[j]
            if a.parallel_to(b) or not bbox_overlap(boxes[i], boxes[j], tol=0):
                continue
            c = common(a.shape, b.shape)
            v = volume(c)
            if v > limit:
                lo, hi = bbox(c)
                at = ", ".join(f"{x:.0f}" for x in (lo + hi) / 2)
                out.append(f"'{a.name}' and '{b.name}' overlap ({v:.1f} mm³ near {at}): they won't fit "
                           "together there - check how they meet in the model")
    return out


_SIDE_NAMES = {0: ("left", "right"), 1: ("front", "back"), 2: ("lower", "upper")}


def _halfspace(Q: Plate, side: int, size: float, shift: float = 0.0, P: Plate | None = None):
    """Everything on one side of Q's mid plane, as a big box. ``shift`` moves
    the box's face that far further into that side (negative: across the middle).
    With P at an angle to Q: on one side of the plane square to P through the line
    where Q's mid plane crosses P's, so that P's halves are cut square."""
    nq = np.asarray(Q.normal, float)
    base = nq * Q.mid
    if P is not None and not perpendicular(P, Q) and not P.parallel_to(Q):
        n_p = np.asarray(P.normal, float)
        c = float(n_p @ nq)
        al, be = np.linalg.solve([[1, c], [c, 1]], [P.mid, Q.mid])
        base = al * n_p + be * nq
        nq = unit(nq - c * n_p)
    # centre the box on Q, not on the origin: a model far from the origin would
    # otherwise stick out of it and lose whatever lies beyond its sides
    lo, hi = bbox(Q.extended if Q.extended is not None else Q.original)
    off = (np.asarray(lo, float) + np.asarray(hi, float)) / 2 - base
    base = base + off - float(off @ nq) * nq
    n = nq * side
    ref = np.array([1.0, 0, 0]) if abs(n[0]) < 0.9 else np.array([0, 1.0, 0])
    x = unit(np.cross(n, ref))
    y = np.cross(n, x)
    o = base + n * shift - x * size / 2 - y * size / 2
    return oriented_box(o, x, n, size, size, size / 2)


def _apply_splits(plates: list[Plate], split_tabs: dict, res: JointResult, cl: float = 0.0) -> None:
    """Cut each split plate in two along the plate it crosses. Alternating
    style: tabs of the joint alternate between the two halves, so both stay
    locked into the whole plate. Shared style: every tab is cut at the middle
    (half the clearance left as a gap), so each half keeps a short tab in every slot."""
    import copy as _copy
    lo = np.min([bbox(p.extended)[0] for p in plates], axis=0)
    hi = np.max([bbox(p.extended)[1] for p in plates], axis=0)
    size = 4 * float(np.linalg.norm(hi - lo)) + 100
    by_plate: dict[int, list] = {}
    for (P, Q), tabs in split_tabs.items():
        by_plate.setdefault(P, []).append((Q, tabs))
    for P, items in by_plate.items():
        base = plates[P]
        pieces = [(base.shape, [])]          # (shape, name suffixes)
        for Q, tabs in items:
            Qp = plates[Q]
            ax = int(np.argmax(np.abs(Qp.normal)))
            names = _SIDE_NAMES[ax] if abs(Qp.normal[ax]) > 0.9 else ("1", "2")
            nxt = []
            for shp, suf in pieces:
                gap = cl / 4 if tabs.get("shared") else 0.0
                for side in (1, -1):
                    keep = common(shp, _halfspace(Qp, side, size, gap, base))
                    # angled joints: (tab, what the other half gives up for it)
                    other = [common(shp, t[1] if isinstance(t, tuple) else t) for t in tabs[-side]]
                    mine = [common(shp, t[0] if isinstance(t, tuple) else t) for t in tabs[side]]
                    keep = cut_many(keep, [o for o in other if volume(o) > MIN_VOL])
                    mine = [m for m in mine if volume(m) > MIN_VOL]
                    if mine:
                        keep = fuse_many([keep] + mine)
                    keep = unify(keep)
                    if volume(keep) <= MIN_VOL:
                        continue
                    positive = (side > 0) == (Qp.normal[ax] > 0)
                    nxt.append((keep, suf + [names[1] if positive else names[0]]))
            pieces = nxt
        if len(pieces) < 2:
            continue
        base_name = base.name
        for k, (shp, suf) in enumerate(pieces):
            name = f"{base_name} ({', '.join(suf)})"
            if k == 0:
                q = base
            else:
                q = _copy.copy(base)
                q.index = len(plates)
                q.warnings = list(base.warnings)
                plates.append(q)
            q.name = name
            q.shape = shp
            q.split_from = base.index
            ss = [s for s in solids(shp) if volume(s) > MIN_VOL]
            q.warnings = [w for w in q.warnings if "split this part" not in w]
            if len(ss) > 1:
                q.warnings.append(f"joints split this part into {len(ss)} pieces")
