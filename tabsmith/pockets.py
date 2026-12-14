"""Pockets: areas milled to a depth from one face of a CNC part, not through.

Recognised from the model: every planar face strictly between a plate's two
faces and parallel to them is a pocket floor (``flatten.pocket_floors``). Its
depth is measured from the face the pocket opens to. The part's through-cut
profile ignores pockets (``flatten.section_faces``).

For now only pockets that keep clear of the part's edges and of joints are
supported (a grip recess, a hinge or magnet pocket in the middle of a panel).
Others are left out with a note: the part is cut as if they weren't there.

Sides: A is the side facing up on the sheet, B the side facing down. A part
with pockets on one side only is laid out with that side up, so all its
pockets are on A. Parts with pockets on both sides keep the plate's top
(the side its normal points to) as A; B pockets are drawn as seen from A.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.gp import gp_Trsf, gp_Vec

from .flatten import Floor, _orient, face_loops, loop_polyline
from .occ import bbox, frame_trsf, transform

EDGE_TOL = 0.05       # mm: a floor this close to the through profile touches it


@dataclass
class Pocket:
    """A pocket in part (2D) coordinates."""
    side: str          # "A" (facing up on the sheet) or "B"
    depth: float
    loops: list        # outer loop(s) CCW, islands CW


def _segments(loops):
    a, b = [], []
    for lp in loops:
        pts = np.asarray(loop_polyline(lp, 5.0), dtype=float)
        if len(pts) >= 2:
            a.append(pts)
            b.append(np.roll(pts, -1, axis=0))
    if not a:
        return np.zeros((0, 2)), np.zeros((0, 2))
    return np.concatenate(a), np.concatenate(b)


def _min_dist(points, a, b):
    if not len(points) or not len(a):
        return np.inf
    best = np.inf
    for i in range(0, len(a), 512):
        ax, ay = a[i:i + 512, 0][None, :], a[i:i + 512, 1][None, :]
        dx, dy = b[i:i + 512, 0][None, :] - ax, b[i:i + 512, 1][None, :] - ay
        px, py = points[:, 0:1], points[:, 1:2]
        ll = dx * dx + dy * dy
        with np.errstate(divide="ignore", invalid="ignore"):
            t = np.clip(np.where(ll > 0, ((px - ax) * dx + (py - ay) * dy) / ll, 0), 0, 1)
        best = min(best, float(np.hypot(px - (ax + t * dx), py - (ay + t * dy)).min()))
    return best


def floor_loops(floor: Floor):
    outer, islands = face_loops(floor.face)
    return ([outer] if outer else []) + islands


def floor_z(plate, floor: Floor) -> float:
    """z of the floor in the plate frame (0 = mid thickness)."""
    half = plate.thickness / 2
    return half - floor.depth if floor.side == "top" else floor.depth - half


def floor_world(plate, floor: Floor):
    up = gp_Trsf()
    up.SetTranslation(gp_Vec(0, 0, floor_z(plate, floor)))
    n = plate.normal
    to_world = frame_trsf(n * plate.mid, plate.xdir, np.cross(n, plate.xdir), n).Inverted()
    return transform(transform(floor.face, up), to_world)


def _describe(floor: Floor) -> str:
    return f"the {floor.depth:g} mm deep pocket on the {floor.side} face"


def _touches(w, shapes, tol):
    lo, hi = bbox(w)
    for rg in shapes:
        rlo, rhi = bbox(rg)
        if np.any(rlo > hi + 1) or np.any(rhi < lo - 1):
            continue
        d = BRepExtrema_DistShapeShape(w, rg)
        if d.IsDone() and d.Value() < tol:
            return True
    return False


def check_floors(plate, floors, profile, regions, tol: float = EDGE_TOL, dados=()):
    """Split pocket floors into supported ones and notes about the rest.

    ``dados``: regions of the dado joints grooved into this plate. Floors at
    those are the grooves: always supported, wherever they run."""
    a, b = _segments([lp for f in profile for lp in (lambda o, h: ([o] if o else []) + h)(*face_loops(f))])
    ok, notes = [], []
    for fl in floors:
        if dados and _touches(floor_world(plate, fl), dados, tol):
            ok.append(fl)
            continue
        loops = floor_loops(fl)
        pts = np.concatenate([np.asarray(loop_polyline(lp, 5.0)) for lp in loops]) if loops else np.zeros((0, 2))
        if _min_dist(pts, a, b) < tol:
            notes.append(f"{_describe(fl)} reaches an edge or a cutout; pockets like that aren't supported "
                         "yet, so it's left out (the part is cut full thickness there)")
            continue
        if regions:
            if _touches(floor_world(plate, fl), regions, tol):
                notes.append(f"{_describe(fl)} touches a joint; pockets at joints aren't supported yet, "
                             "so it's left out")
                continue
        ok.append(fl)
    return ok, notes


def match(floors, wanted, tol: float = 0.01):
    """Floors (after corner reliefs changed the shape) that belong to the
    wanted ones: same side and depth, overlapping."""
    out = []
    for fl in floors:
        lo, hi = bbox(fl.face)
        for w in wanted:
            if fl.side != w.side or abs(fl.depth - w.depth) > tol:
                continue
            wlo, whi = bbox(w.face)
            if np.all(lo[:2] <= whi[:2] + tol) and np.all(wlo[:2] <= hi[:2] + tol):
                out.append(fl)
                break
    return out


def pockets_2d(floors) -> tuple[list[Pocket], bool]:
    """2D pockets and whether the part must be flipped (pockets only on the
    bottom face: lay it out bottom up so the pockets face up)."""
    sides = {fl.side for fl in floors}
    flip = sides == {"bottom"}
    out = []
    for fl in floors:
        outer, islands = face_loops(fl.face)
        if not outer:
            continue
        side = "A" if (fl.side == "top") != flip else "B"
        out.append(Pocket(side, round(fl.depth, 3), [_orient(outer, True)] + [_orient(h, False) for h in islands]))
    out.sort(key=lambda p: (p.side, p.depth))
    return out, flip
