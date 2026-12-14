"""Recognise flat plates (sheet parts) among the solids of a STEP file."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .occ import (
    BRepAdaptor_Curve,
    area,
    bbox,
    edges,
    faces,
    plane_of,
    unit,
    volume,
)
from OCP.GeomAbs import GeomAbs_Line


@dataclass
class Plate:
    index: int
    name: str
    original: object           # solid as imported
    shape: object              # solid after butt extension / joints
    normal: np.ndarray         # unit normal of the "top" face
    thickness: float
    top: float                 # n . p of the top face
    xdir: np.ndarray           # preferred in-plane X axis for flattening
    face_area: float
    warnings: list = field(default_factory=list)
    extended: object = None    # solid after butt extension (before joints)
    split_from: int = -1       # set on the halves of a plate that a split joint cut in two

    @property
    def bottom(self) -> float:
        return self.top - self.thickness

    @property
    def mid(self) -> float:
        return self.top - self.thickness / 2

    def parallel_to(self, other: "Plate", tol=1e-4) -> bool:
        return abs(abs(float(np.dot(self.normal, other.normal))) - 1.0) < tol

    def label(self) -> str:
        return f"{self.name} ({self.thickness:g} mm)"


def _canonical(n):
    """Pick a stable sign for a direction so parallel groups collide."""
    n = unit(n)
    for c in n:
        if abs(c) > 1e-9:
            return n if c > 0 else -n
    return n


def analyse_solid(index: int, name: str, solid, tol: float = 0.05):
    """Return a Plate, or (None, reason) if the solid is not a flat plate."""
    planar = []
    for f in faces(solid):
        pl = plane_of(f)
        if pl is None:
            continue
        o, n = pl
        planar.append((f, unit(n), float(np.dot(n, o)), area(f)))
    if not planar:
        return None, "no planar faces"

    # group by direction (ignoring sign)
    groups: list[tuple[np.ndarray, list]] = []
    for item in planar:
        cn = _canonical(item[1])
        for g in groups:
            if abs(float(np.dot(g[0], cn))) > 1 - 1e-6:
                g[1].append(item)
                break
        else:
            groups.append((cn, [item]))

    best = None
    for cn, items in groups:
        # signed offsets along the canonical direction
        plus = [(cn @ it[1] > 0, float(cn @ it[1]) * it[2], it) for it in items]
        top_faces = [p for p in plus if p[0]]
        bot_faces = [p for p in plus if not p[0]]
        if not top_faces or not bot_faces:
            continue
        # the outermost planes in this direction
        top_off = max(p[1] for p in top_faces)
        bot_off = min(p[1] for p in bot_faces)    # p[1] is already cn . point
        a_top = sum(p[2][3] for p in top_faces if abs(p[1] - top_off) < tol)
        a_bot = sum(p[2][3] for p in bot_faces if abs(p[1] - bot_off) < tol)
        score = min(a_top, a_bot)
        if best is None or score > best[0]:
            best = (score, cn, top_off, bot_off, top_faces)
    if best is None:
        return None, "no pair of parallel faces"

    score, n, top_off, bot_off, top_faces = best
    t = top_off - bot_off
    if t <= 1e-6:
        return None, "zero thickness"

    v = volume(solid)
    warnings = []
    lo, hi = bbox(solid)
    diag = float(np.linalg.norm(hi - lo))
    if diag < 2.5 * t:
        return None, f"too chunky to be a sheet part ({t:.2f} mm thick, {diag:.1f} mm across)"
    # prismatic check: volume should be area * thickness
    if score > 0 and abs(v - score * t) > 0.03 * v + 1e-3:
        warnings.append("not a simple through-cut plate (pockets, chamfers or bevels?) - "
                        "the outline at mid-thickness is used")

    # preferred X axis: the longest straight edge on the top face
    xdir = None
    best_len = 0.0
    for p in top_faces:
        if abs(p[1] - top_off) > tol:
            continue
        for e in edges(p[2][0]):
            c = BRepAdaptor_Curve(e)
            if c.GetType() != GeomAbs_Line:
                continue
            a = c.Value(c.FirstParameter())
            b = c.Value(c.LastParameter())
            d = np.array([b.X() - a.X(), b.Y() - a.Y(), b.Z() - a.Z()])
            ln = float(np.linalg.norm(d))
            if ln > best_len:
                best_len, xdir = ln, d / ln
    if xdir is None:
        # any vector perpendicular to n
        ref = np.array([1.0, 0, 0]) if abs(n[0]) < 0.9 else np.array([0, 1.0, 0])
        xdir = unit(np.cross(n, ref))
    xdir = unit(xdir - n * float(np.dot(xdir, n)))

    return Plate(index=index, name=name, original=solid, shape=solid, normal=n,
                 thickness=float(round(t, 4)), top=top_off, xdir=xdir,
                 face_area=score, warnings=warnings, extended=solid), None


# ---------------------------------------------------------------------------
# names for bodies the CAD tool left unnamed ("Body 01", "root", ...)

_AXIS_NAMES = {
    2: ("Bottom", "Top", "Shelf"),        # normal along Z (Z is up in Shapr3D)
    1: ("Front", "Back", "Divider"),      # normal along Y
    0: ("Left", "Right", "Partition"),    # normal along X
}


def auto_name(plates: list, generic: set) -> None:
    """Name generic plates from their orientation and position in the assembly.

    The outermost plate on each side of an axis gets the side's name
    (Bottom/Top, Front/Back, Left/Right); plates in between become
    Shelf/Divider/Partition. Names are stable as long as the design is."""
    if not generic or not plates:
        return
    from .occ import bbox
    lo = np.min([bbox(p.original)[0] for p in plates], axis=0)
    hi = np.max([bbox(p.original)[1] for p in plates], axis=0)
    taken = {p.name for p in plates if p.index not in generic}
    groups: dict[int, list] = {}
    for p in plates:
        if p.index not in generic:
            continue
        ax = int(np.argmax(np.abs(p.normal)))
        groups.setdefault(ax if abs(p.normal[ax]) > 0.95 else -1, []).append(p)
    for ax, ps in groups.items():
        if ax < 0:
            for k, p in enumerate(ps):
                p.name = f"Panel {k + 1}" if len(ps) > 1 else "Panel"
            continue
        low, high, mid = _AXIS_NAMES[ax]
        span = max(hi[ax] - lo[ax], 1e-9)
        pos = lambda p: p.mid if p.normal[ax] > 0 else -p.mid   # world coordinate of the mid plane
        ps.sort(key=pos)
        names = []
        for p in ps:
            f = (pos(p) - lo[ax]) / span
            # a wall must sit near the outside of the assembly, or it's a divider; the lowest
            # horizontal plate is the bottom even when it is raised
            edge = 0.5 if ax == 2 else 0.25
            names.append(low if f < edge and p is ps[0] else high if f > 1 - edge and p is ps[-1] else mid)
        # several plates with the same role get numbers
        for role in set(names):
            idx = [i for i, n in enumerate(names) if n == role]
            for k, i in enumerate(idx):
                nm = role if len(idx) == 1 else f"{role} {k + 1}"
                while nm in taken:
                    nm += "'"
                ps[i].name = nm
                taken.add(nm)
