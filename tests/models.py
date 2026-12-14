"""Sample designs used by the tests and to try the app (python -m tests.models)."""
from __future__ import annotations

import os
import sys

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tabsmith.occ import edges  # noqa: E402
from tabsmith.stepio import write_step  # noqa: E402


def box(x0, y0, z0, x1, y1, z1):
    return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()


def hole(shape, x, y, z, r, axis, length):
    d = {"x": gp_Dir(1, 0, 0), "y": gp_Dir(0, 1, 0), "z": gp_Dir(0, 0, 1)}[axis]
    cyl = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, y, z), d), r, length).Shape()
    return BRepAlgoAPI_Cut(shape, cyl).Shape()


def butt_box(W=200, D=150, H=100, t=3):
    """Open box modelled the Shapr3D way: plates stop at each other's faces."""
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
    from tabsmith.occ import transform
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


def shapr_corner(overlap=False, raised=False):
    """Same geometry as real Shapr3D exports: back wall, right wall and bottom,
    3 mm, every body called 'Body 01'. overlap: the walls/bottom run to the
    outer edges; raised: the bottom sits 40 mm up (tabs through slots)."""
    y1 = 100 if overlap else 97
    x1 = 200 if overlap else 197
    z0 = 40 if raised else 0
    return [("Body 01", box(-200, 97, 0, 200, 100, 100)),
            ("Body 01", box(197, -100, 0, 200, y1, 100)),
            ("Body 01", box(-200, -100, z0, x1, y1, z0 + 3))]


def shapr_dividers(raised=False):
    """Shapr3D-style box with a long divider and a cross partition (they cross-halve).
    raised: the bottom sits 40 mm up and passes right through both dividers, which
    therefore have to be split into upper and lower halves. Copies are 'Body 01 (1)'."""
    z0 = 40 if raised else 0
    return [("Body 01 (1)", box(-200, -3, 0, 200, 0, 100)),
            ("Body 01", box(-200, 97, 0, 200, 100, 100)),
            ("Body 01 (1)", box(-43, -100, 0, -40, 100, 100)),
            ("Body 01", box(197, -100, 0, 200, 100, 100)),
            ("Body 01", box(-200, -100, z0, 200, 100, z0 + 3))]


def shapr_dividers_nooverlap(raised=False):
    """The same box modelled without overlaps, the way Shapr3D users do it: walls stop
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
    "shapr_nooverlap": lambda: shapr_corner(False, False),
    "shapr_overlap": lambda: shapr_corner(True, False),
    "shapr_nooverlap_raised": lambda: shapr_corner(False, True),
    "shapr_overlap_raised": lambda: shapr_corner(True, True),
    "shapr_dividers": lambda: shapr_dividers(False),
    "shapr_dividers_raised": lambda: shapr_dividers(True),
    "shapr_dividers_nooverlap": lambda: shapr_dividers_nooverlap(False),
    "shapr_dividers_nooverlap_raised": lambda: shapr_dividers_nooverlap(True),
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
