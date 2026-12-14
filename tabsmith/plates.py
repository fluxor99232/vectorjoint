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
    sections: dict = field(default_factory=dict, repr=False, compare=False)   # section_faces cache
    pockets: list = field(default_factory=list)   # supported pocket floors (flatten.Floor) of shape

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
            best = (score, cn, top_off, bot_off, top_faces, plus)
    if best is None:
        return None, "no pair of parallel faces"

    score, n, top_off, bot_off, top_faces, plus = best
    # faces parallel to the plate faces but strictly between them: pocket floors
    has_floors = any(bot_off + tol < p[1] < top_off - tol for p in plus)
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
    if score > 0 and abs(v - score * t) > 0.03 * v + 1e-3 and not has_floors:
        warnings.append("not a simple through-cut plate (chamfers or bevels?) - "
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
        # coplanar plates with the same role are pieces of one (e.g. a divider modelled in
        # halves): they share a name plus where they sit; separate plates get numbers
        clusters: list[tuple[str, list]] = []
        for p, role in zip(ps, names):
            for r, members in clusters:
                if r == role and abs(pos(members[0]) - pos(p)) < 0.05:
                    members.append(p)
                    break
            else:
                clusters.append((role, [p]))
        for role in dict.fromkeys(r for r, _ in clusters):
            cl = [m for r, m in clusters if r == role]
            for k, members in enumerate(cl):
                base = role if len(cl) == 1 else f"{role} {k + 1}"
                sufs = _piece_suffixes(members, ax) if len(members) > 1 else [""]
                for p, suf in zip(members, sufs):
                    nm = f"{base} ({suf})" if suf else base
                    while nm in taken:
                        nm += "'"
                    p.name = nm
                    taken.add(nm)


_SIDES = {0: ("left", "right"), 1: ("front", "back"), 2: ("lower", "upper")}


def _piece_suffixes(members: list, normal_axis: int) -> list[str]:
    """'front, upper' etc. for pieces of one plate; numbers if position doesn't tell them apart."""
    from .occ import bbox
    boxes = [bbox(p.original) for p in members]
    parts = [[] for _ in members]
    for k in (2, 1, 0):
        if k == normal_axis:
            continue
        cen = [(b[0][k] + b[1][k]) / 2 for b in boxes]
        m = sum(cen) / len(cen)
        low = [i for i, c in enumerate(cen) if c < m]
        high = [i for i, c in enumerate(cen) if c >= m]
        if not low or not high:
            continue
        if max(boxes[i][1][k] for i in low) <= min(boxes[i][0][k] for i in high) + 0.05:
            for i in low:
                parts[i].append(_SIDES[k][0])
            for i in high:
                parts[i].append(_SIDES[k][1])
    # front/back before upper/lower reads better
    order = {"left": 0, "right": 0, "front": 1, "back": 1, "lower": 2, "upper": 2}
    out = [", ".join(sorted(ps, key=order.get)) for ps in parts]
    if len(set(out)) < len(out) or not all(out):
        out = [str(i + 1) for i in range(len(members))]
    return out
