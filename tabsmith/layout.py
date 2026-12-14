"""Orient flat parts and pack them onto sheets (MaxRects, best short side fit)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .flatten import Part2D, loop_polyline, loops_bounds, transform_loop
from .pockets import Pocket


@dataclass
class Placed:
    part: Part2D
    sheet: int
    x: float
    y: float
    w: float
    h: float
    loops: list          # transformed loops (outer first)
    outer_count: int     # how many of loops are outer boundaries
    uncut: list = field(default_factory=list)   # CNC: areas the tool can't reach (preview only)
    screws: list = field(default_factory=list)  # CNC: screw hole centres (layer DRILL)
    pockets: list = field(default_factory=list) # CNC: pockets.Pocket list, in sheet coordinates
    xform: tuple = (0.0, 0.0, 0.0)              # part coords -> sheet: rotate by angle, then move (dx, dy)
    label_pos: tuple = (0.0, 0.0)
    label_size: float = 0.0
    label_angle: float = 0.0


@dataclass
class Sheet:
    index: int
    thickness: float
    width: float
    height: float
    parts: list = field(default_factory=list)
    process: str = "laser"      # laser | cnc


def _hull(points):
    pts = sorted(set(points))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def best_angle(part: Part2D) -> float:
    """Rotation giving the smallest axis-aligned bounding box (landscape)."""
    pts = [(round(x, 6), round(y, 6)) for x, y in loop_polyline(part.outer, 15)]
    hull = _hull(pts)
    if len(hull) < 3:
        return 0.0
    best = (float("inf"), 0.0)
    for k in range(len(hull)):
        x0, y0 = hull[k]
        x1, y1 = hull[(k + 1) % len(hull)]
        a = -math.atan2(y1 - y0, x1 - x0)
        ca, sa = math.cos(a), math.sin(a)
        xs = [ca * x - sa * y for x, y in hull]
        ys = [sa * x + ca * y for x, y in hull]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        # prefer area, then the angle closest to 0 (keeps designs square)
        score = w * h * (1 + 1e-6 * min(abs(a), abs(abs(a) - math.pi / 2)))
        if score < best[0] - 1e-6:
            best = (score, a if w >= h else a + math.pi / 2)
    return best[1]


def compose(t1, t2):
    """Transform t1 then t2; each is (angle, dx, dy): p -> R(angle) p + (dx, dy)."""
    a1, x1, y1 = t1
    a2, x2, y2 = t2
    c, s = math.cos(a2), math.sin(a2)
    return (a1 + a2, c * x1 - s * y1 + x2, s * x1 + c * y1 + y2)


def apply(t, x, y):
    a, dx, dy = t
    c, s = math.cos(a), math.sin(a)
    return c * x - s * y + dx, s * x + c * y + dy


def unapply(t, x, y):
    """Sheet point -> part point."""
    a, dx, dy = t
    c, s = math.cos(-a), math.sin(-a)
    x, y = x - dx, y - dy
    return c * x - s * y, s * x + c * y


def normalise(part: Part2D, with_uncut=False):
    """Rotate to the best angle and move to the origin; returns (loops, n_outer, w, h).
    With ``with_uncut``, the part's unreachable areas (moved the same way) come last."""
    a = best_angle(part)
    outers = [part.outer] + part.extra_outers
    uncut = list(getattr(part, "uncut", [])) if with_uncut else []
    loops = [transform_loop(lp, a, 0, 0) for lp in outers + part.holes + uncut]
    x0, y0, x1, y1 = loops_bounds(loops[:len(outers)])
    loops = [transform_loop(lp, 0, -x0, -y0) for lp in loops]
    part._xform = (a, -x0, -y0)
    if with_uncut:
        n = len(loops) - len(uncut)
        return loops[:n], len(outers), x1 - x0, y1 - y0, loops[n:]
    return loops, len(outers), x1 - x0, y1 - y0


class MaxRects:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.free = [(0.0, 0.0, w, h)]

    def insert(self, w, h, rotate):
        best = None
        for fx, fy, fw, fh in self.free:
            for rw, rh, rot in ((w, h, False), (h, w, True)) if rotate else ((w, h, False),):
                if rw <= fw + 1e-9 and rh <= fh + 1e-9:
                    # bottom-left rule: lowest top edge, then leftmost, then best fit
                    key = (round(fy + rh, 6), round(fx, 6), min(fw - rw, fh - rh))
                    if best is None or key < best[0]:
                        best = (key, fx, fy, rw, rh, rot)
        if best is None:
            return None
        _, x, y, rw, rh, rot = best
        self._split(x, y, rw, rh)
        return x, y, rot

    def _split(self, x, y, w, h):
        new = []
        for fx, fy, fw, fh in self.free:
            if x >= fx + fw or x + w <= fx or y >= fy + fh or y + h <= fy:
                new.append((fx, fy, fw, fh))
                continue
            if x > fx:
                new.append((fx, fy, x - fx, fh))
            if x + w < fx + fw:
                new.append((x + w, fy, fx + fw - x - w, fh))
            if y > fy:
                new.append((fx, fy, fw, y - fy))
            if y + h < fy + fh:
                new.append((fx, y + h, fw, fy + fh - y - h))
        # prune contained rectangles
        pruned = []
        for i, a in enumerate(new):
            contained = False
            for j, b in enumerate(new):
                if i != j and a[0] >= b[0] - 1e-9 and a[1] >= b[1] - 1e-9 and \
                        a[0] + a[2] <= b[0] + b[2] + 1e-9 and a[1] + a[3] <= b[1] + b[3] + 1e-9:
                    if a != b or i > j:
                        contained = True
                        break
            if not contained:
                pruned.append(a)
        self.free = pruned


def layout(parts: list[Part2D], settings) -> tuple[list[Sheet], list[str]]:
    warnings = []
    sp = settings.spacing
    mg = settings.margin
    groups: dict[float, list] = {}
    for p in parts:
        if not p.outer:
            continue
        key = p.thickness if settings.group_by_thickness else 0.0
        groups.setdefault(key, []).append(p)

    sheets: list[Sheet] = []
    for thick in sorted(groups):
        items = []
        for p in groups[thick]:
            loops, n_outer, w, h, unc = normalise(p, with_uncut=True)
            items.append((p, loops, n_outer, w, h, unc))
        items.sort(key=lambda it: -max(it[3], it[4]) * (it[3] + it[4]))

        W = settings.sheet_width
        H = settings.sheet_height if settings.sheet_height > 0 else 1e6
        unlimited = settings.sheet_height <= 0
        inner_w, inner_h = W - 2 * mg + sp, H - 2 * mg + sp
        packers: list[tuple[Sheet, MaxRects]] = []
        for p, loops, n_outer, w, h, unc in items:
            fits_any = (w + sp <= inner_w + 1e-9 and h + sp <= inner_h + 1e-9) or \
                       (settings.allow_rotation and h + sp <= inner_w + 1e-9 and w + sp <= inner_h + 1e-9)
            if not fits_any:
                warnings.append(f"'{p.name}' ({w:.0f} x {h:.0f} mm) does not fit on a "
                                f"{W:g} x {settings.sheet_height:g} mm sheet")
                sh = Sheet(len(sheets), thick, w + 2 * mg, h + 2 * mg)
                sheets.append(sh)
                sh.parts.append(Placed(p, sh.index, mg, mg, w, h, loops, n_outer,
                                       [transform_loop(lp, 0, mg, mg) for lp in unc],
                                       xform=compose(p._xform, (0, mg, mg))))
                continue
            placed = None
            for sh, pk in packers:
                r = pk.insert(w + sp, h + sp, settings.allow_rotation)
                if r:
                    placed = (sh, r)
                    break
            if placed is None:
                sh = Sheet(len(sheets), thick, W, H)
                sheets.append(sh)
                pk = MaxRects(inner_w, inner_h)
                packers.append((sh, pk))
                r = pk.insert(w + sp, h + sp, settings.allow_rotation)
                placed = (sh, r)
            sh, (x, y, rot) = placed
            xf = p._xform
            if rot:
                lps = [transform_loop(lp, math.pi / 2, h, 0) for lp in loops]
                unc = [transform_loop(lp, math.pi / 2, h, 0) for lp in unc]
                xf = compose(xf, (math.pi / 2, h, 0))
                pw, ph = h, w
            else:
                lps, pw, ph = loops, w, h
            px, py = x + mg, y + mg
            lps = [transform_loop(lp, 0, px, py) for lp in lps]
            unc = [transform_loop(lp, 0, px, py) for lp in unc]
            sh.parts.append(Placed(p, sh.index, px, py, pw, ph, lps, n_outer, unc,
                                   xform=compose(xf, (0, px, py))))
        if unlimited:
            for sh, _ in packers:
                top = max((pl.y + pl.h for pl in sh.parts), default=0)
                sh.height = top + mg
    # packing ran from y=0 upwards; flip placements so parts start top-left,
    # where most laser software puts the origin
    for sh in sheets:
        for pl in sh.parts:
            ny = sh.height - pl.y - pl.h
            dy = ny - pl.y
            pl.loops = [transform_loop(lp, 0, 0, dy) for lp in pl.loops]
            pl.uncut = [transform_loop(lp, 0, 0, dy) for lp in pl.uncut]
            pl.xform = compose(pl.xform, (0, 0, dy))
            pl.pockets = [Pocket(pk.side, pk.depth, [transform_loop(lp, *pl.xform) for lp in pk.loops])
                          for pk in getattr(pl.part, "pockets", [])]
            pl.y = ny
    # make sheet indices sequential per output
    for i, sh in enumerate(sheets):
        sh.index = i
        for pl in sh.parts:
            pl.sheet = i
    return sheets, warnings


def loop_area(loop) -> float:
    pts = loop_polyline(loop, 10)
    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))) / 2


def sheet_usage(sh: Sheet) -> float:
    """Fraction of the sheet covered by parts (holes don't count)."""
    if sh.width <= 0 or sh.height <= 0:
        return 0.0
    area = 0.0
    for pl in sh.parts:
        area += sum(loop_area(lp) for lp in pl.loops[:pl.outer_count])
        area -= sum(loop_area(lp) for lp in pl.loops[pl.outer_count:])
    return max(0.0, min(1.0, area / (sh.width * sh.height)))


# ---------------------------------------------------------------------------
# label placement: the point inside the part farthest from any edge

def _seg_dist(px, py, segs):
    ax, ay, bx, by = segs
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    l2 = np.where(l2 == 0, 1e-12, l2)
    t = ((px[:, None] - ax) * dx + (py[:, None] - ay) * dy) / l2
    t = np.clip(t, 0, 1)
    cx = ax + t * dx
    cy = ay + t * dy
    return np.sqrt((px[:, None] - cx) ** 2 + (py[:, None] - cy) ** 2).min(axis=1)


def _inside(px, py, poly):
    inside = np.zeros(px.shape, dtype=bool)
    n = len(poly)
    for k in range(n):
        x0, y0 = poly[k]
        x1, y1 = poly[(k + 1) % n]
        cond = (y0 > py) != (y1 > py)
        with np.errstate(divide="ignore", invalid="ignore"):
            xi = x0 + (py - y0) * (x1 - x0) / (y1 - y0)
        inside ^= cond & (px < xi)
    return inside


def place_label(pl: Placed, text: str, height: float, char_aspect=0.62):
    """Find a position/size for a label inside the part. Sets pl.label_*."""
    polys = [loop_polyline(lp, 15) for lp in pl.loops]
    segs = []
    for poly in polys:
        for k in range(len(poly)):
            segs.append((*poly[k], *poly[(k + 1) % len(poly)]))
    segs = np.array(segs).T
    nx = ny = 48
    xs = np.linspace(pl.x, pl.x + pl.w, nx)
    ys = np.linspace(pl.y, pl.y + pl.h, ny)
    gx, gy = np.meshgrid(xs, ys)
    px, py = gx.ravel(), gy.ravel()
    ins = np.zeros(px.shape, dtype=bool)
    for poly in polys[:pl.outer_count]:
        ins |= _inside(px, py, poly)
    for poly in polys[pl.outer_count:]:
        ins &= ~_inside(px, py, poly)
    if not ins.any():
        return False
    px, py = px[ins], py[ins]
    # score: clearance from edges, measured as a text box around each point
    tw = len(text) * height * char_aspect
    best = None
    for angle in (0.0, math.pi / 2):
        ca, sa = math.cos(angle), math.sin(angle)
        # sample the text box: centre, corners and mid-edges
        offs = [(u * tw / 2, v * height / 2) for u in (-1, 0, 1) for v in (-1, 0, 1)]
        clear = np.full(px.shape, np.inf)
        for ox, oy in offs:
            qx = px + ca * ox - sa * oy
            qy = py + sa * ox + ca * oy
            q_in = np.zeros(qx.shape, dtype=bool)
            for poly in polys[:pl.outer_count]:
                q_in |= _inside(qx, qy, poly)
            for poly in polys[pl.outer_count:]:
                q_in &= ~_inside(qx, qy, poly)
            d = _seg_dist(qx, qy, segs)
            clear = np.minimum(clear, np.where(q_in, d, -d))
        k = int(np.argmax(clear))
        cand = (clear[k], angle, px[k], py[k])
        if best is None:
            best = cand
            if cand[0] >= 1.0:   # horizontal fits comfortably: keep it readable
                break
        elif cand[0] > best[0]:
            best = cand
    margin, angle, x, y = best
    size = height
    if margin < 0.5:
        # shrink to fit if needed
        size = height * 0.6
        if margin < -height:
            return False
    pl.label_pos = (float(x), float(y))
    pl.label_size = size
    pl.label_angle = angle
    return True
