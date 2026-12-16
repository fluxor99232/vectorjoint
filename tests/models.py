"""Sample designs used by the tests and to try the app (python -m tests.models)."""
from __future__ import annotations

import os
import sys

import numpy as np

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vectorjoint.occ import edges  # noqa: E402
from vectorjoint.stepio import write_step  # noqa: E402


def box(x0, y0, z0, x1, y1, z1):
    return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()


def hole(shape, x, y, z, r, axis, length):
    d = {"x": gp_Dir(1, 0, 0), "y": gp_Dir(0, 1, 0), "z": gp_Dir(0, 0, 1)}[axis]
    cyl = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, y, z), d), r, length).Shape()
    return BRepAlgoAPI_Cut(shape, cyl).Shape()


def butt_box(W=200, D=150, H=100, t=3):
    """Open box modelled butting: plates stop at each other's faces."""
    return [
        ("Bottom", box(0, 0, 0, W, D, t)),
        ("Front", hole(box(0, 0, t, W, t, H), W / 2, -1, H - 20, 12, "y", t + 2)),  # finger hole
        ("Back", box(0, D - t, t, W, D, H)),
        ("Left", box(0, t, t, t, D - t, H)),
        ("Right", box(W - t, t, t, W, D - t, H)),
    ]


def overlap_box(W=160, D=120, H=90, t=4):
    """Closed box where every plate runs to the outer edge (three-way corners)."""
    return [
        ("Bottom", box(0, 0, 0, W, D, t)),
        ("Lid", box(0, 0, H - t, W, D, H)),
        ("Front", box(0, 0, 0, W, t, H)),
        ("Back", box(0, D - t, 0, W, D, H)),
        ("Left", box(0, 0, 0, t, D, H)),
        ("Right", box(W - t, 0, 0, W, D, H)),
    ]


def shelf(W=400, D=200, H=500, t=6):
    """Shelf: sides, top, bottom, a fixed middle shelf (T-joints into the
    sides), a vertical divider (T-joints) and a back panel."""
    parts = [
        ("Side L", box(0, 0, 0, t, D, H)),
        ("Side R", box(W - t, 0, 0, W, D, H)),
        ("Top", box(t, 0, H - t, W - t, D, H)),
        ("Bottom", box(t, 0, 0, W - t, D, t)),
        ("Shelf", box(t, 0, 240, W - t, D - t, 240 + t)),
        ("Divider", box(W / 2 - t / 2, 0, t, W / 2 + t / 2, D - t, 240)),
        ("Back", box(t, D - t, t, W - t, D, H - t)),
    ]
    # rounded front corners on the sides, to test arcs
    out = []
    for name, s in parts:
        if name.startswith("Side"):
            mk = BRepFilletAPI_MakeFillet(s)
            for e in edges(s):
                from OCP.BRepAdaptor import BRepAdaptor_Curve
                c = BRepAdaptor_Curve(e)
                a, b = c.Value(c.FirstParameter()), c.Value(c.LastParameter())
                if abs(a.Y()) < 1e-6 and abs(b.Y()) < 1e-6 and abs(a.Z() - b.Z()) < 1e-6 and a.Z() > H - 1:
                    pass
                # vertical-in-x edges at the top front corner: along X, at y=0, z=H
                if abs(a.X() - b.X()) > 1e-6 and abs(a.Y()) < 1e-6 and abs(b.Y()) < 1e-6 \
                        and abs(a.Z() - H) < 1e-6 and abs(b.Z() - H) < 1e-6:
                    mk.Add(20.0, e)
            s = mk.Shape()
        out.append((name, s))
    return out


def egg_crate(W=240, D=180, H=60, t=3, nx=3, ny=2):
    """Grid of crossing plates: every crossing is a cross-halving joint."""
    parts = []
    for i in range(nx):
        x = W * (i + 1) / (nx + 1)
        parts.append((f"Long {i+1}", box(x - t / 2, 0, 0, x + t / 2, D, H)))
    for j in range(ny):
        y = D * (j + 1) / (ny + 1)
        parts.append((f"Cross {j+1}", box(0, y - t / 2, 0, W, y + t / 2, H)))
    return parts


def tray_with_dividers(W=300, D=200, H=70, t=3):
    """Butt-modelled tray whose dividers cross each other (halving) and meet the
    walls (tabs through slots) and the bottom (tabs)."""
    parts = butt_box(W, D, H, t)
    parts = [p for p in parts if p[0] != "Front"] + [("Front", box(0, 0, t, W, t, H))]
    parts.append(("Divider X", box(t, D / 2 - t / 2, t, W - t, D / 2 + t / 2, H - 15)))
    parts.append(("Divider Y", box(W / 2 - t / 2, t, t, W / 2 + t / 2, D - t, H - 15)))
    return parts


def rotated_box():
    """The closed box, rotated off-axis: nothing may depend on world axes."""
    from OCP.gp import gp_Ax1, gp_Trsf, gp_Vec
    from vectorjoint.occ import transform
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(1, 2, 3)), 0.7)
    t2 = gp_Trsf()
    t2.SetTranslation(gp_Vec(37, -12, 5))
    t = t2.Multiplied(t)
    return [(n, transform(s, t)) for n, s in overlap_box()]


def mixed_box(W=200, D=150, H=100):
    """6 mm bottom with 3 mm walls (two thicknesses -> two sets of sheets)."""
    return [("Bottom", box(0, 0, 0, W, D, 6)), ("Front", box(0, 0, 6, W, 3, H)),
            ("Back", box(0, D - 3, 6, W, D, H)), ("Left", box(0, 3, 6, 3, D - 3, H)),
            ("Right", box(W - 3, 3, 6, W, D - 3, H))]


def two_piece_box(W=300, D=200, H=80, t=3):
    """The open box, with its bottom made of two pieces meeting edge to edge
    in the middle (dovetail keys)."""
    parts = butt_box(W, D, H, t)
    return [("Bottom L", box(0, 0, 0, W / 2, D, t)), ("Bottom R", box(W / 2, 0, 0, W, D, t))] + \
        [p for p in parts if p[0] != "Bottom"]


def table_top(t=18):
    """An 18 mm panel of three boards: A and C side by side, B along both
    (three straight seams, B's with A and C in line), and a cable hole in C
    close to its seam with B (CNC; dovetail keys keep clear of it)."""
    a = box(0, 0, 0, 500, 300, t)
    b = box(0, 300, 0, 800, 600, t)
    c = box(500, 0, 0, 800, 300, t)
    c = hole(c, 520, 280, -1, 12, "z", t + 2)               # 8 mm from the seam with the top board
    return [("Board A", a), ("Board B", b), ("Board C", c)]


def pocket_box(W=400, D=300, H=250, t=18):
    """18 mm box with pockets: a round grip pocket (10 deep, deeper than half
    the thickness) on the outside of the front, a square-cornered pocket on the
    inside of the back, overlapping pockets on both sides of the bottom, and a pocket open
    to the top edge of the left side (not supported yet: reported)."""
    def pocket(shape, x0, y0, z0, x1, y1, z1):
        return BRepAlgoAPI_Cut(shape, box(x0, y0, z0, x1, y1, z1)).Shape()

    front = hole(box(0, 0, t, W, t, H), W / 2, -1, (H + t) / 2, 25, "y", 11)        # 10 deep from y=0
    back = pocket(box(0, D - t, t, W, D, H), W / 2 - 60, D - t - 1, 100, W / 2 + 60, D - t + 6, 160)
    bottom = pocket(box(0, 0, 0, W, D, t), 100, 100, t - 8, 180, 180, t + 1)          # top side, 8 deep
    bottom = hole(bottom, 180, 140, -1, 15, "z", 6)       # bottom side, 5 deep, overlapping the one on top
    left = pocket(box(0, t, t, t, D - t, H), -1, D / 2 - 20, H - 30, 6, D / 2 + 20, H + 1)   # open to the edge
    return [("Bottom", bottom), ("Front", front), ("Back", back), ("Left", left),
            ("Right", box(W - t, t, t, W, D - t, H))]


def recessed_shelf(t=6):
    """A shelf set back from the front edge, and a hole sitting on its joint."""
    return [("Side L", hole(box(0, 0, 0, t, 200, 300), -1, 100, 150, 8, "x", t + 2)),
            ("Side R", box(300 - t, 0, 0, 300, 200, 300)),
            ("Shelf", box(t, 20, 150 - t / 2, 300 - t, 200, 150 + t / 2)),
            ("Bottom", box(t, 0, 0, 300 - t, 200, t))]


def corner_model(overlap=False, raised=False):
    """Same geometry as real CAD exports: back wall, right wall and bottom,
    3 mm, every body called 'Body 01'. overlap: the walls/bottom run to the
    outer edges; raised: the bottom sits 40 mm up (tabs through slots)."""
    y1 = 100 if overlap else 97
    x1 = 200 if overlap else 197
    z0 = 40 if raised else 0
    return [("Body 01", box(-200, 97, 0, 200, 100, 100)),
            ("Body 01", box(197, -100, 0, 200, y1, 100)),
            ("Body 01", box(-200, -100, z0, x1, y1, z0 + 3))]


def dividers_model(raised=False):
    """Box with a long divider and a cross partition (they cross-halve).
    raised: the bottom sits 40 mm up and passes right through both dividers, which
    therefore have to be split into upper and lower halves. Copies are 'Body 01 (1)'."""
    z0 = 40 if raised else 0
    return [("Body 01 (1)", box(-200, -3, 0, 200, 0, 100)),
            ("Body 01", box(-200, 97, 0, 200, 100, 100)),
            ("Body 01 (1)", box(-43, -100, 0, -40, 100, 100)),
            ("Body 01", box(197, -100, 0, 200, 100, 100)),
            ("Body 01", box(-200, -100, z0, 200, 100, z0 + 3))]


def dividers_butt_model(raised=False):
    """The same box modelled without overlaps: walls stop
    at each other's faces and the dividers are already cut into pieces where they meet
    (front and back partition; with a raised bottom also upper and lower halves)."""
    if not raised:
        return [("Body 01 (1)", box(-200, -3, 3, 197, 0, 100)),
                ("Body 01", box(-200, 97, 0, 200, 100, 100)),
                ("Body 01 (1)", box(-43, 0, 3, -40, 97, 100)),
                ("Body 01 (1)", box(-43, -100, 3, -40, -3, 100)),
                ("Body 01", box(197, -100, 0, 200, 97, 100)),
                ("Body 01", box(-200, -100, 0, 197, 97, 3))]
    return [("Body 01 (1)", box(-200, -3, 43, 197, 0, 100)),
            ("Body 01 (1)", box(-200, -3, 0, 197, 0, 40)),
            ("Body 01", box(-200, 97, 0, 200, 100, 100)),
            ("Body 01 (1)", box(-43, 0, 43, -40, 97, 100)),
            ("Body 01 (1)", box(-43, -100, 0, -40, -3, 40)),
            ("Body 01 (1)", box(-43, 0, 0, -40, 97, 40)),
            ("Body 01 (1)", box(-43, -100, 43, -40, -3, 100)),
            ("Body 01", box(197, -100, 0, 200, 97, 100)),
            ("Body 01", box(-200, -100, 40, 197, 97, 43))]


def profile(pts, x0, x1):
    """A plate drawn as a polygon in the y-z plane and extruded from x0 to x1."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.gp import gp_Vec
    poly = BRepBuilderAPI_MakePolygon()
    for y, z in pts:
        poly.Add(gp_Pnt(x0, y, z))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(x1 - x0, 0, 0)).Shape()


def leaning(y0, z0, t, angle, length, back=True):
    """Outline (y-z) of a board leaning at ``angle`` degrees from the horizontal,
    standing with a bevelled foot on the plane z = z0 (foot from y0 to
    y0 + t / sin(angle)), leaning towards +y (back) or -y, cut square at the top.
    ``length`` is measured along the board's lower (leaning-side) face."""
    import math
    a = math.radians(angle)
    sy = 1 if back else -1
    s = np.array([sy * math.cos(a), math.sin(a)])
    w = t / math.sin(a)
    p1 = np.array([y0, z0])
    p2 = np.array([y0 + w, z0])
    # lo: the foot corner on the side the board leans to (its face is the shorter one)
    lo, hi = (p2, p1) if back else (p1, p2)
    p3 = lo + s * length
    p4 = hi + s * (length + float((lo - hi) @ s))
    return [tuple(p1), tuple(p2), tuple(p3 if lo is p2 else p4), tuple(p4 if lo is p2 else p3)]


def slant_tray(W=200, D=150, H=80, t=3, angle=45):
    """Tray whose front leans outwards at 45 degrees, modelled butting:
    the front stands on the bottom with a bevelled foot, the side walls follow
    its slope and butt into it. Front-bottom is an angled finger joint; the
    corners front/bottom/side meet one angled pair."""
    import math
    a = math.radians(angle)
    w = t / math.sin(a)
    rise = H - t
    front = leaning(0, t, t, angle, rise / math.sin(a), back=False)
    # inner face of the front: through (w, t), leaning towards -y
    yi = lambda z: w - (z - t) / math.tan(a)
    side = [(yi(t), t), (D - t, t), (D - t, H), (yi(H), H)]
    return [
        ("Bottom", box(0, 0, 0, W, D, t)),
        ("Front", profile(front, 0, W)),
        ("Back", box(0, D - t, t, W, D, H)),
        ("Left", profile(side, 0, t)),
        ("Right", profile(side, W - t, W)),
    ]


def slant_tray_overlap(W=200, D=150, H=80, t=3, angle=45):
    """The slanted tray modelled with overlaps: every part runs to the outer
    surface (the front down to the floor, bottom and sides out to the front's
    outer face)."""
    import math
    a = math.radians(angle)
    yo = lambda z: -z / math.tan(a)               # outer face of the front, through the origin
    front = leaning(0, 0, t, angle, H / math.sin(a), back=False)
    side = [(0, 0), (D, 0), (D, H), (yo(H), H)]
    return [
        ("Bottom", box(0, 0, 0, W, D, t)),
        ("Front", profile(front, 0, W)),
        ("Back", box(0, D - t, 0, W, D, H)),
        ("Left", profile(side, 0, t)),
        ("Right", profile(side, W - t, W)),
    ]


def slant_tray_divider(W=200, D=150, H=80, t=3, angle=45, bottom_between=False):
    """A user's variant of the slanted tray: a second, shorter slanted board as a
    divider, running into the side walls, and side walls and back running down
    to the floor (overlap style) while the front and divider stand on the bottom
    with bevelled feet (butt style). The angled joints run into the side walls.
    bottom_between: the bottom stops at the side walls (at 30 degrees, the
    bottom-side fingers then end on a slanted face: ``joints._square_up``)."""
    import math
    from OCP.gp import gp_Trsf, gp_Vec
    from vectorjoint.occ import transform
    a = math.radians(angle)
    w = t / math.sin(a)
    yi = lambda z: w - (z - t) / math.tan(a)
    L = (H - t) / math.sin(a)
    div = profile(leaning(0, t, t, angle, L - 13, back=False), 0, W)
    tr = gp_Trsf()
    tr.SetTranslation(gp_Vec(0, 96, 0))
    side = [(yi(0), 0), (D, 0), (D, H), (yi(H), H)]
    return [
        ("Bottom", box(t, 0, 0, W - t, D, t) if bottom_between else box(0, 0, 0, W, D, t)),
        ("Front", profile(leaning(0, t, t, angle, L, back=False), 0, W)),
        ("Divider", transform(div, tr)),
        ("Back", box(0, D - t, 0, W, D, H)),
        ("Left", profile(side, 0, t)),
        ("Right", profile(side, W - t, W)),
    ]


def slant_dado(W=240, D=300, H=90, t=10, angle=45):
    """A 10 mm box (CNC) with a divider leaning at ``angle`` between the side
    walls, standing on the bottom and sticking out above the walls (like a
    user's design). With hidden dados, its grooves in the side walls end where
    the walls' top edge crosses them at a slant."""
    import math
    a = math.radians(angle)
    s = np.array([math.cos(a), math.sin(a)])
    nn = np.array([-math.sin(a), math.cos(a)]) * t
    w = t / math.sin(a)
    p0 = np.array([D / 2 - 40, t])
    L = (H + 15 - t) / math.sin(a)
    # bevelled foot on the bottom, square top end above the walls
    board = [tuple(p0), tuple(p0 + np.array([w, 0])), tuple(p0 + np.array([w, 0]) + s * (L - t / math.tan(a))),
             tuple(p0 + np.array([w, 0]) + s * (L - t / math.tan(a)) + nn)]
    return [
        ("Bottom", box(0, 0, 0, W, D, t)),
        ("Front", box(0, 0, t, W, t, H)),
        ("Back", box(0, D - t, t, W, D, H)),
        ("Left", box(0, t, t, t, D - t, H)),
        ("Right", box(W - t, t, t, W, D - t, H)),
        ("Divider", profile(board, t, W - t)),
    ]


def slant_rest(W=240, D=200, H=120, t=3, angle=45, raised=0.0):
    """A book rest: a board leaning back at 45 degrees between two side walls.
    It stands on the bottom (angled tabs through slots), or with ``raised``
    the bottom sits that high and the board passes right through it to the
    floor (an angled split joint)."""
    import math
    a = math.radians(angle)
    if raised:
        # square-cut at both ends, standing on one corner
        s = np.array([math.cos(a), math.sin(a)])
        n = np.array([-math.sin(a), math.cos(a)]) * t
        p0 = np.array([D / 2 - raised / math.tan(a) - 20, 0.0])
        L = (H - 10) / math.sin(a)
        board = [tuple(p0), tuple(p0 + s * L), tuple(p0 + s * L + n), tuple(p0 + n)]
        bottom = box(t, 0, raised, W - t, D, raised + t)
    else:
        board = leaning(D / 2 - 30, t, t, angle, (H - 20) / math.sin(a))
        bottom = box(t, 0, 0, W - t, D, t)
    return [
        ("Side L", box(0, 0, 0, t, D, H)),
        ("Side R", box(W - t, 0, 0, W, D, H)),
        ("Bottom", bottom),
        ("Board", profile(board, t, W - t)),
    ]


def tilted(p0, t, tilt, length, back=True):
    """Outline (y-z) of a board tilted ``tilt`` degrees from upright, cut square at
    both ends, standing on its lowest corner ``p0`` (its foot touches the floor
    along one edge only). Leans towards +y (``back``) or -y."""
    import math
    a = math.radians(tilt)
    sy = 1 if back else -1
    s = np.array([sy * math.sin(a), math.cos(a)])
    n = np.array([-sy * math.cos(a), math.sin(a)]) * t      # across, upwards
    p0 = np.asarray(p0, float)
    return [tuple(p0), tuple(p0 + s * length), tuple(p0 + s * length + n), tuple(p0 + n)]


def tilted_box(W=240, D=400, H=90, t=10, offset=(0.0, 0.0, 0.0)):
    """A 10 mm box (CNC) like a user's design: the back and a divider are tilted
    10 degrees and cut square, so they stand on the bottom along one edge only;
    the divider passes through the side walls, whose back edge follows the back.
    A board at 45 degrees passes through the bottom (split). ``offset`` moves it
    all far from the origin."""
    import math
    from vectorjoint.occ import translate
    tilt = math.radians(10)
    back = tilted((D, t), t, 10, (H - t) / math.cos(tilt))
    inner = np.array(back[3])                    # inner foot corner
    yi = lambda z: float(inner[0] + (z - inner[1]) * math.tan(tilt))
    side = [(t, t), (yi(t), t), (yi(H), H), (t, H)]
    a = math.radians(45)
    s = np.array([math.cos(a), math.sin(a)])
    n = np.array([-math.sin(a), math.cos(a)]) * t
    p0 = np.array([110.0, -35.0])
    L = 190.0
    brace = [tuple(p0), tuple(p0 + s * L), tuple(p0 + s * L + n), tuple(p0 + n)]
    parts = [
        ("Bottom", box(0, 0, 0, W, D, t)),
        ("Front", box(0, 0, t, W, t, H)),
        ("Back", profile(back, 0, W)),
        ("Left", profile(side, 0, t)),
        ("Right", profile(side, W - t, W)),
        ("Divider", profile(tilted((D / 2 + 40, t), t, 10, (H - t) / math.cos(tilt)), 0, W)),
        ("Brace", profile(brace, t, W - t)),
    ]
    if any(offset):
        parts = [(name, translate(shape, offset)) for name, shape in parts]
    return parts


MODELS = {
    "butt_box": butt_box,
    "overlap_box": overlap_box,
    "shelf": shelf,
    "egg_crate": egg_crate,
    "tray": tray_with_dividers,
    "rotated_box": rotated_box,
    "mixed_box": mixed_box,
    "recessed_shelf": recessed_shelf,
    "pocket_box": pocket_box,
    "cabinet": lambda: shelf(W=600, D=350, H=720, t=18),     # the shelf in 18 mm board (CNC)
    "two_piece_box": two_piece_box,
    "table_top": table_top,
    "slant_tray": slant_tray,
    "slant_tray_overlap": slant_tray_overlap,
    "slant_tray_divider": slant_tray_divider,
    "slant_tray_30": lambda: slant_tray_divider(angle=30, bottom_between=True),
    "slant_dado": slant_dado,
    "slant_dado_10": lambda: slant_dado(angle=80),
    "slant_rest": slant_rest,
    "tilted_box": tilted_box,
    "tilted_box_far": lambda: tilted_box(offset=(-1080.0, -680.0, 0.0)),
    "slant_rest_raised": lambda: slant_rest(raised=30),
    "corner_butt": lambda: corner_model(False, False),
    "corner_overlap": lambda: corner_model(True, False),
    "corner_butt_raised": lambda: corner_model(False, True),
    "corner_overlap_raised": lambda: corner_model(True, True),
    "dividers": lambda: dividers_model(False),
    "dividers_raised": lambda: dividers_model(True),
    "dividers_butt": lambda: dividers_butt_model(False),
    "dividers_butt_raised": lambda: dividers_butt_model(True),
}


def write_all(folder):
    os.makedirs(folder, exist_ok=True)
    paths = {}
    for name, fn in MODELS.items():
        p = os.path.join(folder, f"{name}.step")
        write_step(fn(), p)
        paths[name] = p
    return paths


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "examples"
    for k, v in write_all(out).items():
        print(v)
