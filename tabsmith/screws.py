"""Screw holes for CNC parts.

Drilled first, then the sheet is screwed to the spoilboard through them, so
every part is still held down after its outline is cut (no holding tabs).

Placement, per placed part:

1. Candidates: points of a grid over the part that lie in material and at
   least ``margin + d/2`` from every profile (outline, holes, slots), so the
   hole's edge keeps ``margin`` to every cut.
2. Start with two holes (the candidates farthest apart), then spread them
   (Lloyd's algorithm): each hole moves to the candidate nearest the centre of
   its share of the part (the points nearer to it than to any other hole).
   This gives even, symmetric layouts: a strip gets holes in the middle of
   its halves, an L-shape one in each arm.
3. Add a hole where coverage is worst while some point of the part is more
   than ``spacing / sqrt(2)`` farther from every hole than it has to be (the
   distance from the middle of a grid cell of that size to its corners;
   areas too narrow for a hole don't count), and spread again. So big panels
   get holes about ``spacing`` apart, small parts just two.

Narrow parts with no candidate get no holes, and a warning; so do parts with
room for only one.
"""
from __future__ import annotations

import math

import numpy as np

from .flatten import loop_polyline

MAX_GRID_POINTS = 40000
MAX_HOLES = 64


def _segments(loops):
    a, b = [], []
    for lp in loops:
        pts = np.asarray(loop_polyline(lp, 5.0), dtype=float)
        if len(pts) < 2:
            continue
        a.append(pts)
        b.append(np.roll(pts, -1, axis=0))
    if not a:
        return np.zeros((0, 2)), np.zeros((0, 2))
    return np.concatenate(a), np.concatenate(b)


def _grid_inside_and_clear(xs, ys, a, b, clear):
    """For the grid xs × ys: which points are in material (even-odd over all
    loops) and which are at least ``clear`` from every segment.

    Each segment only touches the grid rows it crosses (inside test: a ray to
    -x crosses it, so all points right of the crossing flip; done with a
    per-row XOR prefix) and the block of points within ``clear`` of its bbox."""
    nx, ny = len(xs), len(ys)
    x0, y0 = xs[0], ys[0]
    step = xs[1] - xs[0] if nx > 1 else (ys[1] - ys[0] if ny > 1 else 1.0)
    flips = np.zeros((ny, nx + 1), dtype=np.int32)
    near = np.zeros((ny, nx), dtype=bool)
    for (ax, ay), (bx, by) in zip(a, b):
        # rows whose y lies in [min, max) of the segment
        lo_y, hi_y = (ay, by) if ay < by else (by, ay)
        j0 = max(0, int(math.ceil((lo_y - y0) / step - 1e-9)))
        j1 = min(ny - 1, int(math.ceil((hi_y - y0) / step - 1e-9)) - 1)
        if j1 >= j0 and hi_y > lo_y:
            yy = ys[j0:j1 + 1]
            xc = ax + (yy - ay) * (bx - ax) / (by - ay)
            k = np.clip(np.ceil((xc - x0) / step - 1e-9).astype(int), 0, nx)   # first column with x >= xc
            rows = np.arange(j0, j1 + 1)
            np.add.at(flips, (rows, k), 1)
        # points within clear of the segment
        i0 = max(0, int(math.floor((min(ax, bx) - clear - x0) / step)))
        i1 = min(nx - 1, int(math.ceil((max(ax, bx) + clear - x0) / step)))
        j0 = max(0, int(math.floor((min(ay, by) - clear - y0) / step)))
        j1 = min(ny - 1, int(math.ceil((max(ay, by) + clear - y0) / step)))
        if i1 < i0 or j1 < j0:
            continue
        px = xs[i0:i1 + 1][None, :]
        py = ys[j0:j1 + 1][:, None]
        dx, dy = bx - ax, by - ay
        ll = dx * dx + dy * dy
        t = np.clip(((px - ax) * dx + (py - ay) * dy) / ll, 0.0, 1.0) if ll > 0 else 0.0
        near[j0:j1 + 1, i0:i1 + 1] |= np.hypot(px - (ax + t * dx), py - (ay + t * dy)) < clear
    inside = (np.cumsum(flips, axis=1)[:, :nx] % 2).astype(bool)
    return inside, ~near


def place_screws(loops, diameter: float, margin: float, spacing: float):
    """Screw hole centres for one part (its loops in any coordinates).

    Returns (centres, note): note is "" or the reason there are fewer than 2."""
    r = diameter / 2
    clear = margin + r + 0.05
    a, b = _segments(loops)
    if not len(a):
        return [], "no outline"
    lo = np.minimum(a.min(axis=0), b.min(axis=0))
    hi = np.maximum(a.max(axis=0), b.max(axis=0))
    w, h = hi - lo
    step = max(clear / 3, math.sqrt(max(w * h, 1e-9) / MAX_GRID_POINTS), 0.25)
    xs = np.arange(lo[0] + step / 2, hi[0], step)
    ys = np.arange(lo[1] + step / 2, hi[1], step)
    if not len(xs) or not len(ys):
        return [], "too small"
    gx, gy = np.meshgrid(xs, ys)
    p = np.column_stack([gx.ravel(), gy.ravel()])
    inside, far = _grid_inside_and_clear(xs, ys, a, b, clear)
    inside, far = inside.ravel(), far.ravel()
    material = p[inside]
    cand = p[inside & far]
    need = f"{clear * 2 - 0.1:.0f} mm"
    if not len(cand):
        return [], f"too narrow for screw holes (needs a spot {need} wide)"

    # coverage is judged on a thinned set of material points, against how close
    # a hole could get at all (parts of the shape too narrow for a hole don't
    # make us add holes that can't help)
    mat = _thin(material, 2500)
    cnd = _thin(cand, 2500)
    reach = _dist_to(mat, cnd)

    def farthest(points, frm):
        return points[np.argmax(np.hypot(*(points - frm).T))]

    h1 = farthest(cand, cand.mean(axis=0))
    h2 = farthest(cand, h1)
    h1 = farthest(cand, h2)
    min_sep = diameter + margin
    if math.dist(h1, h2) < min_sep:
        return [_pt(h1)], f"room for only one screw hole (needs two spots {need} wide)"
    holes = _refine(np.array([h1, h2]), mat, cnd, min_sep)
    while len(holes) < MAX_HOLES:
        gap = _dist_to(mat, holes) - reach
        k = int(np.argmax(gap))
        if gap[k] <= spacing / math.sqrt(2):
            break
        c = cnd[np.argmin(np.hypot(*(cnd - mat[k]).T))]
        if np.min(np.hypot(*(holes - c).T)) < min_sep:
            break                       # nowhere useful left
        holes = _refine(np.vstack([holes, c]), mat, cnd, min_sep)
    order = np.lexsort((holes[:, 0], holes[:, 1]))
    return [_pt(hh) for hh in holes[order]], ""


def _pt(p):
    return (round(float(p[0]), 2), round(float(p[1]), 2))


def _thin(points, n):
    if len(points) <= n:
        return points
    return points[np.linspace(0, len(points) - 1, n).astype(int)]


def _dist_to(points, centres):
    out = np.full(len(points), np.inf)
    for c in centres:
        out = np.minimum(out, np.hypot(points[:, 0] - c[0], points[:, 1] - c[1]))
    return out


def _refine(holes, mat, cnd, min_sep, rounds=12):
    """Spread the holes evenly (Lloyd's algorithm): each hole moves to the
    candidate nearest the centre of its share of the part, i.e. the points
    nearer to it than to any other hole. Symmetric parts get symmetric holes."""
    holes = holes.astype(float).copy()
    for _ in range(rounds):
        own = np.argmin(np.stack([np.hypot(mat[:, 0] - h[0], mat[:, 1] - h[1]) for h in holes]), axis=0)
        moved = False
        for i in range(len(holes)):
            cell = mat[own == i]
            if not len(cell):
                continue
            c = cell.mean(axis=0)
            best = cnd[int(np.argmin(np.hypot(cnd[:, 0] - c[0], cnd[:, 1] - c[1])))]
            others = np.delete(holes, i, axis=0)
            if len(others) and np.min(np.hypot(*(others - best).T)) < min_sep:
                continue
            if np.hypot(*(best - holes[i])) > 1e-6:
                holes[i] = best
                moved = True
        if not moved:
            break
    return holes


def add_screws(sheets, settings) -> list[str]:
    """Place screw holes on every part of the CNC sheets. Returns warnings."""
    cnc = settings.cnc
    warnings, seen = [], set()
    for sh in sheets:
        if sh.process != "cnc":
            continue
        for pl in sh.parts:
            pl.screws, note = place_screws(pl.loops, cnc.screw_diameter, cnc.screw_margin, cnc.screw_spacing)
            name = pl.part.name
            if note and name not in seen:
                seen.add(name)
                warnings.append(f"CNC: {name}: {note}; hold it down another way (tabs, tape)."
                                if len(pl.screws) < 2 else f"CNC: {name}: {note}")
    return warnings
