"""Dovetail keys for edge-to-edge seams (puzzle-piece joints).

Two coplanar plates of the same thickness whose outlines share a straight
edge (one panel made of two pieces) get a ``dovetail`` joint: keys shaped
like dovetails that alternate from one plate into the other. The seam
becomes one curve with every corner rounded, shared by both plates, so the
key and its socket fit exactly (the socket is widened by the finger
clearance). Rounding: the tool radius on the CNC, about a third of the
thickness on the laser.

Keys go only where they fit: a key's outline, grown by a margin, must lie
inside the material of both plates as they are after all other joints are
cut. That keeps them away from the seam's ends, fingers, slots, holes and
cutouts."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet2d
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeOffset
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.GeomAbs import GeomAbs_Arc, GeomAbs_Line
from OCP.TopAbs import TopAbs_VERTEX, TopAbs_WIRE
from OCP.gp import gp_Dir, gp_Pln, gp_Pnt, gp_Trsf, gp_Vec

from OCP.BRep import BRep_Tool
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

from .occ import (_static, area, bbox, bbox_overlap, common, compound, cut_many, edges, explore, faces,
                  frame_trsf, fuse_many, point_in_solid, solids, transform, unify, volume)

MIN_SEAM = 10.0          # mm: shorter shared edges are left alone


@dataclass
class Seam:
    a: int                 # plate that defines the frame
    b: int
    p0: np.ndarray         # seam ends, in a's plate frame (2D)
    p1: np.ndarray
    into_b: np.ndarray     # unit 2D vector across the seam, pointing into b

    @property
    def length(self) -> float:
        return float(np.linalg.norm(self.p1 - self.p0))


def coplanar(A, B, tol: float = 0.05) -> bool:
    if abs(A.thickness - B.thickness) > tol or abs(abs(float(np.dot(A.normal, B.normal))) - 1) > 1e-6:
        return False
    sa = 1.0 if float(np.dot(A.normal, B.normal)) > 0 else -1.0
    return abs(A.mid - sa * B.mid) < tol


def _frame(P):
    n = np.asarray(P.normal, float)
    xd = np.asarray(P.xdir, float)
    return n * P.mid, xd, np.cross(n, xd), n


def to_local(P):
    o, x, y, n = _frame(P)
    return frame_trsf(o, x, y, n)


def to_world(P):
    return to_local(P).Inverted()


def _lines(shape, trsf):
    """Straight edges of the shape's section at the frame's z = 0, as 2D segments."""
    local = transform(shape, trsf)
    sec = BRepAlgoAPI_Section(local, gp_Pln(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)))
    sec.Build()
    out = []
    for e in edges(sec.Shape()):
        c = BRepAdaptor_Curve(e)
        if c.GetType() != GeomAbs_Line:
            continue
        a, b = c.Value(c.FirstParameter()), c.Value(c.LastParameter())
        out.append((np.array([a.X(), a.Y()]), np.array([b.X(), b.Y()])))
    return out


def find_seams(plates, tol: float = 0.05) -> list[Seam]:
    """Straight edges shared by coplanar plates of the same thickness that touch
    without overlapping."""
    seams = []
    boxes = {p.index: bbox(p.original) for p in plates}
    for i, A in enumerate(plates):
        for B in plates[i + 1:]:
            if not coplanar(A, B, tol) or not bbox_overlap(boxes[A.index], boxes[B.index], 0.1):
                continue
            if volume(common(A.original, B.original)) > 1e-3:
                continue                                   # overlapping: not a seam
            t = to_local(A)
            la, lb = _lines(A.original, t), _lines(B.original, t)
            for a0, a1 in la:
                d = a1 - a0
                L = float(np.linalg.norm(d))
                if L < MIN_SEAM:
                    continue
                u = d / L
                nrm = np.array([-u[1], u[0]])
                for b0, b1 in lb:
                    if abs(float((b0 - a0) @ nrm)) > tol or abs(float((b1 - a0) @ nrm)) > tol:
                        continue
                    s = sorted([float((b0 - a0) @ u), float((b1 - a0) @ u)])
                    lo, hi = max(0.0, s[0]), min(L, s[1])
                    if hi - lo < MIN_SEAM:
                        continue
                    p0, p1 = a0 + u * lo, a0 + u * hi
                    # which side is B: probe half a thickness across, at the middle
                    mid = (p0 + p1) / 2
                    probe = lambda v: point_in_solid(B.original, _world(A, mid + v * min(1.0, A.thickness / 2)))
                    into_b = nrm if probe(nrm) else -nrm
                    seams.append(Seam(A.index, B.index, p0, p1, into_b))
    return seams


def _world(P, p2):
    o, x, y, n = _frame(P)
    return o + x * p2[0] + y * p2[1]


# ---------------------------------------------------------------------------
# sizes

def rounding(thickness: float, process: str, tool: float) -> float:
    """Corner radius: the tool radius on the CNC, about a third of the thickness on the laser."""
    if process == "cnc":
        return max(0.1, tool / 2)
    return min(2.0, max(0.5, thickness / 3))


HEAD_RATIO = 1.4         # head width / neck width: the dovetail's flare


def key_size(thickness: float, r: float, depth: float = 0.0, width: float = 0.0):
    """(depth, neck, head) of a key; 0 = automatic. Depth: 2.5 x thickness, at
    least 8 mm and 8 corner radii; head: 1.4 x depth. Both are kept large
    enough for the corner rounding (depth and neck at least 4r + 1)."""
    d = depth if depth > 0 else max(2.5 * thickness, 8 * r, 8.0)
    d = max(d, 4 * r + 1)
    head = width if width > 0 else HEAD_RATIO * d
    neck = max(head / HEAD_RATIO, 4 * r + 1)
    return d, neck, max(head, neck * HEAD_RATIO)


def margin_for(thickness: float, r: float, depth: float) -> float:
    """Material kept between a key or socket and the seam's ends, other joints,
    holes and edges, so no thin, weak strip is left: a key's depth, at least
    2 x thickness, 4 corner radii and 5 mm."""
    return max(depth, 2 * thickness, 4 * r, 5.0)


# ---------------------------------------------------------------------------
# geometry in the seam frame: x along the seam, y across it into the plate
# that receives the key (y < 0: the plate the key belongs to)

def _poly_face(pts):
    mk = BRepBuilderAPI_MakePolygon()
    for x, y in pts:
        mk.Add(gp_Pnt(float(x), float(y), 0))
    mk.Close()
    return BRepBuilderAPI_MakeFace(mk.Wire(), True).Face()


def key_face(xc: float, d: float, neck: float, head: float, r: float):
    """The key: a dovetail from the seam (y = 0) to depth d, every corner
    rounded by r (also where it leaves the seam), as the area above y = 0."""
    m = 3 * r + 2
    n2, h2 = neck / 2, head / 2
    pts = [(xc - n2 - m, 0), (xc - n2, 0), (xc - h2, d), (xc + h2, d), (xc + n2, 0), (xc + n2 + m, 0),
           (xc + n2 + m, -d), (xc - n2 - m, -d)]
    f = _poly_face(pts)
    corners = [np.array(p, float) for p in pts[1:5]]
    mk = BRepFilletAPI_MakeFillet2d(f)
    exp = TopExp_Explorer(f, TopAbs_VERTEX)
    seen = []
    while exp.More():
        v = _static(TopoDS, "Vertex")(exp.Current())
        exp.Next()
        p = _static(BRep_Tool, "Pnt")(v)
        if any(abs(p.X() - q[0]) < 1e-6 and abs(p.Y() - q[1]) < 1e-6 for q in seen):
            continue                     # each vertex is met twice (once per edge)
        seen.append((p.X(), p.Y()))
        if any(abs(p.X() - c[0]) < 1e-6 and abs(p.Y() - c[1]) < 1e-6 for c in corners):
            mk.AddFillet(v, r)
    mk.Build()
    if not mk.IsDone():
        raise RuntimeError("couldn't round the dovetail")
    above = _poly_face([(xc - n2 - m - 1, 0), (xc + n2 + m + 1, 0), (xc + n2 + m + 1, d + 1),
                        (xc - n2 - m - 1, d + 1)])
    got = [g for g in faces(common(mk.Shape(), above)) if area(g) > 1e-6]
    return got[0] if len(got) == 1 else compound(got)


def grow(face, d: float):
    from .relief import _face_from_wire
    mk = BRepOffsetAPI_MakeOffset(face, GeomAbs_Arc)
    mk.Perform(d)
    fs = [_face_from_wire(w) for w in explore(mk.Shape(), TopAbs_WIRE)]
    fs = [f for f in fs if area(f) > 1e-6]
    return max(fs, key=area)


def _ax_x():
    from OCP.gp import gp_Ax2
    return gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 1, 0))       # mirror plane y = 0


def seam_trsf(seam: Seam, P) -> gp_Trsf:
    """Seam frame -> world."""
    u = (seam.p1 - seam.p0) / seam.length
    v = seam.into_b
    o, x, y, n = _frame(P)
    origin = _world(P, seam.p0)
    xw = x * u[0] + y * u[1]
    yw = x * v[0] + y * v[1]
    zw = np.cross(xw, yw)
    return frame_trsf(origin, xw, yw, zw).Inverted()


def slab(face, t: float, extra: float = 0.0):
    """The face (in a seam frame at mid thickness) as a solid through the thickness."""
    tr = gp_Trsf()
    tr.SetTranslation(gp_Vec(0, 0, -t / 2 - extra))
    f = transform(face, tr)
    return BRepPrimAPI_MakePrism(f, gp_Vec(0, 0, t + 2 * extra)).Shape()


def place_keys(seam: Seam, A, B, d: float, neck: float, head: float, r: float, margin: float,
               count: int = 0, first_into_b: bool = True, alternate: bool = True):
    """Key centres along the seam (seam x) and directions (+1: A's key into B).

    A key (into either plate) with the margin around it must lie within the
    material of both plates as they are now: a band along the seam, as deep as
    a key plus the margin, is checked against each plate, and wherever a plate
    has no material in it (an edge, a hole, a slot, another joint) no key may
    overlap."""
    L = seam.length
    t = A.thickness
    to_w = seam_trsf(seam, A)
    to_s = to_w.Inverted()
    reach = d + margin
    half = head / 2 + margin                  # a key's reach along the seam from its centre
    blocked = [(-1e9, half), (L - half, 1e9)]
    for side, P in ((1, B), (-1, A)):
        band = _poly_face([(0, 0), (L, 0), (L, side * reach), (0, side * reach)])
        band = transform(slab(band, t * 0.9), to_w)
        missing = transform(cut_many(band, [P.shape]), to_s)
        for sol in solids(missing):
            if volume(sol) <= 1e-3:
                continue
            lo, hi = bbox(sol)
            blocked.append((lo[0] - half, hi[0] + half))
    blocked.sort()
    runs, x = [], 0.0
    for lo, hi in blocked:
        if lo > x:
            runs.append((x, lo))
        x = max(x, hi)
    runs = [(a, b) for a, b in runs if b >= a]
    pitch = 3 * head
    centres = []
    if count > 0:
        total = sum(b - a for a, b in runs) or 1.0
        for a, b in runs:
            k = max(1, round(count * (b - a) / total))
            k = min(k, int((b - a) // (head + margin)) + 1)
            centres += [(a + b) / 2] if k == 1 else [a + (b - a) * j / (k - 1) for j in range(k)]
        centres = sorted(centres)[:count]
    else:
        for a, b in runs:
            k = int((b - a) // pitch) + 1
            centres += [(a + b) / 2] if k == 1 else [a + (b - a) * j / (k - 1) for j in range(k)]
    centres.sort()
    dirs = [(1 if (j % 2 == 0 or not alternate) == first_into_b else -1) for j in range(len(centres))]
    return centres, dirs


def _mirror():
    t = gp_Trsf()
    t.SetMirror(_ax_x())
    return t


def cut_keys(seam: Seam, A, B, centres, dirs, d, neck, head, r, clearance: float):
    """Add the keys to their plates and cut the sockets. Returns the keys (world solids)."""
    t = A.thickness
    to_w = seam_trsf(seam, A)
    keys, add = [], {A.index: [], B.index: []}
    cut = {A.index: [], B.index: []}
    for xc, s in zip(centres, dirs):
        f = key_face(xc, d, neck, head, r)
        if s < 0:
            f = transform(f, _mirror())
        owner, other = (A, B) if s > 0 else (B, A)
        key = transform(slab(f, t), to_w)
        add[owner.index].append(key)
        sock = grow(f, clearance) if clearance > 0 else f
        cut[other.index].append(transform(slab(sock, t, 1.0), to_w))
        keys.append(key)
    for P in (A, B):
        shp = P.shape
        if add[P.index]:
            shp = fuse_many([shp] + add[P.index])
        if cut[P.index]:
            shp = cut_many(shp, cut[P.index])
        P.shape = unify(shp)
    return keys
