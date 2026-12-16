"""Dado joints: T-joints into CNC parts made as hidden dados instead of tabs
and slots. The inserted part keeps a tongue that stops short of both ends of
the joint; the groove is a closed pocket in the grooved part, so the pocket
pipeline (layers, reliefs, reach check, A/B sides) handles the rest."""
import os
import sys

import ezdxf
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vectorjoint.export import export_all  # noqa: E402
from vectorjoint.occ import common, cut_many, fuse_many, solids, volume  # noqa: E402
from vectorjoint.pipeline import Pipeline  # noqa: E402
from vectorjoint.settings import JointOverride, Settings  # noqa: E402
from vectorjoint.stepio import write_step  # noqa: E402
from tests import models  # noqa: E402
from tests.models import box  # noqa: E402


def load(tmp_path_factory, name, parts):
    p = str(tmp_path_factory.mktemp("dado") / f"{name}.step")
    write_step(parts, p)
    pl = Pipeline()
    pl.load(p)
    return pl


@pytest.fixture(scope="module")
def shelf(tmp_path_factory):
    return load(tmp_path_factory, "shelf", models.shelf())


def dado(**kw):
    s = Settings(cnc_above=5)                # 6 mm -> CNC, 6 mm tool
    s.cnc.t_joints = "dado"
    for k, v in kw.items():
        setattr(s.cnc, k, v)
    return s


def check_valid(res):
    """The invariants of test_joints_are_valid."""
    for i, a in enumerate(res.plates):
        for b in res.plates[i + 1:]:
            assert volume(common(a.jointed, b.jointed)) < 1e-2, (a.name, b.name)
    union = volume(fuse_many([p.extended for p in res.plates]))
    assert abs(sum(volume(p.jointed) for p in res.plates) - union) < 1e-3 * union
    for p in res.plates:
        assert len([x for x in solids(p.shape) if volume(x) > 1e-3]) == 1, p.name
        assert volume(p.shape) <= volume(p.jointed) + 1e-3, p.name
    for part in res.parts:
        assert part.outer and not part.extra_outers, part.name


def by_name(res):
    return {p.name: p for p in res.parts}


def test_t_joints_become_dados(shelf):
    res = shelf.run(dado())
    kinds = {}
    for j in res.joints:
        kinds[j.kind] = kinds.get(j.kind, 0) + 1
    assert kinds == {"fingers": 8, "dado": 6}
    check_valid(res)
    parts = by_name(res)
    # grooves are pockets a third of 6 mm deep; no slots go through
    for name in ("Side L", "Side R", "Bottom", "Shelf", "Back"):
        want = [("A", 1.98)] * (2 if name == "Back" else 1)       # the back has the shelf's and the divider's
        assert [(pk.side, round(pk.depth, 2)) for pk in parts[name].pockets] == want, name
        assert not parts[name].holes, name
        # closed, relieved at the corners like any joint (more than 4 vertices)
        assert all(len(pk.loops) == 1 and len(pk.loops[0]) > 4 for pk in parts[name].pockets), name
    # the grooved face is laid out facing up
    assert parts["Side R"].flipped and not parts["Side L"].flipped
    # inserted parts end in a plain tongue: no tabs, no pockets
    assert not parts["Divider"].pockets and not parts["Divider"].holes
    assert shelf.all_warnings() == []


def groove_in_side(res):
    """Air left in Side L (x 0..6) around the shelf (z 240..246), short of the back panel (y 194)."""
    side = {p.name: p for p in res.plates}["Side L"]
    return volume(common(cut_many(side.extended, [side.jointed]), box(-1, -1, 230, 7, 194, 256)))


def test_groove_volume_and_depth(shelf):
    res = shelf.run(dado(dado_depth=50, relief="none"))
    # the joint is 194 mm long; tongue and groove stop 10 mm short of both ends
    # (174 mm), 3 mm deep
    assert groove_in_side(res) == pytest.approx(6 * 3 * 174, rel=1e-3)
    plates = {p.name: p for p in res.plates}
    assert volume(common(plates["Shelf"].jointed, plates["Side L"].extended)) == pytest.approx(6 * 3 * 174, rel=1e-3)
    # the groove keeps 10 mm from the front edge and from the back panel's joint
    (lp,) = by_name(res)["Side L"].pockets[0].loops
    ys = sorted(abs(p[1]) for p in lp)
    assert len(lp) == 4 and ys[0] == pytest.approx(10) and ys[-1] == pytest.approx(184)


def test_reliefs_like_any_joint(shelf):
    plain = by_name(shelf.run(dado(relief="none")))
    for style in ("dogbone", "tbone"):
        relieved = by_name(shelf.run(dado(relief=style)))
        # the groove's corners and the steps of the inserted parts' shoulders get
        # reliefs, so the 3D view and the files show what's machined
        assert len(relieved["Side L"].pockets[0].loops[0]) > len(plain["Side L"].pockets[0].loops[0]), style
        assert len(relieved["Divider"].outer) > len(plain["Divider"].outer) == 16, style
        # the tool reaches everything
        for part in relieved.values():
            assert not part.uncut, (style, part.name)
    assert shelf.all_warnings() == []


def test_clearance_widens_the_groove(shelf):
    s = dado()
    s.clearance = 0.2
    res = shelf.run(s)
    check_valid(res)
    assert groove_in_side(res) == pytest.approx(6.2 * 1.98 * 174, rel=2e-3)


def test_fallbacks(shelf):
    # groove narrower than the tool: tabs, silently
    res = shelf.run(dado(tool_diameter=8))
    assert {j.kind for j in res.joints} == {"fingers", "tabs"}
    assert not any(j.notes for j in res.joints)
    # too short for the setbacks plus a tongue of 2 tool diameters (202 mm): the
    # 194 mm joints stay tabs, the longer ones into the back become dados
    res = shelf.run(dado(dado_setback=95))
    dados = {j.key for j in res.joints if j.kind == "dado"}
    assert dados == {"Back | Shelf", "Back | Divider"}
    assert all(j.length >= 202 for j in res.joints if j.kind == "dado")
    # the grooved part is on the laser: tabs, and a note only where the user asked for a dado
    s = Settings(cnc_above=10)
    s.cnc.t_joints = "dado"
    res = shelf.run(s)
    assert {j.kind for j in res.joints} == {"fingers", "tabs"}
    t = next(j.key for j in res.joints if j.auto_kind == "tabs")
    f = next(j.key for j in res.joints if j.auto_kind == "fingers")
    s.joint_overrides = {t: JointOverride(kind="dado"), f: JointOverride(kind="dado")}
    res = shelf.run(s)
    j = {j.key: j for j in res.joints}
    assert j[t].kind == "tabs" and "laser" in j[t].notes[0]
    # not a T-joint: keeps its own kind
    assert j[f].kind == "fingers" and "T-joint" in j[f].notes[0]


def test_override_per_joint(shelf):
    s = Settings(cnc_above=5)               # T-joints: tabs
    res = shelf.run(s)
    t = next(j.key for j in res.joints if j.auto_kind == "tabs")
    s.joint_overrides = {t: JointOverride(kind="dado")}
    res = shelf.run(s)
    assert [j.key for j in res.joints if j.kind == "dado"] == [t]
    check_valid(res)
    # and the other way round: one T-joint kept as tabs
    s = dado()
    s.joint_overrides = {t: JointOverride(kind="tabs")}
    res = shelf.run(s)
    assert {j.key: j.kind for j in res.joints}[t] == "tabs"
    assert sum(j.kind == "dado" for j in res.joints) == 5
    check_valid(res)


def test_dados_in_both_faces(tmp_path_factory):
    # a 12 mm panel with a shelf on either side
    pl = load(tmp_path_factory, "two_faces", [
        ("Panel", box(100, 0, 0, 112, 200, 300)),
        ("Left", box(0, 0, 100, 100, 200, 112)),
        ("Right", box(112, 0, 150, 212, 200, 162)),
    ])
    res = pl.run(dado(dado_depth=25))
    assert [j.kind for j in res.joints] == ["dado", "dado"]
    check_valid(res)
    assert all("both faces" in j.notes[0] for j in res.joints)
    panel = by_name(res)["Panel"]
    assert sorted((pk.side, pk.depth) for pk in panel.pockets) == [("A", 3.0), ("B", 3.0)]


def test_groove_layers(shelf, tmp_path):
    s = dado()
    s.cnc.output_format = "dxf"
    res = shelf.run(s)
    files = export_all(res.sheets, str(tmp_path / "shelf"), s)
    layers = set()
    for f in files:
        layers |= {e.dxf.layer for e in ezdxf.readfile(f).modelspace()}
    assert "POCKET_A_1.98mm" in layers


def test_groove_along_an_edge_stays_tabs(tmp_path_factory):
    # a shelf 1 mm from the panel's bottom edge: the groove would leave a 1 mm wall
    pl = load(tmp_path_factory, "edge", [
        ("Panel", box(0, 0, 0, 12, 200, 300)),
        ("Shelf", box(12, 0, 1, 112, 200, 13)),
    ])
    s = dado()
    res = pl.run(s)
    assert [j.kind for j in res.joints] == ["tabs"]
    s.joint_overrides = {res.joints[0].key: JointOverride(kind="dado")}
    res = pl.run(s)
    assert res.joints[0].kind == "tabs" and "edge" in res.joints[0].notes[0]


def test_inserted_part_never_owns_a_corner(tmp_path_factory):
    # overlap style: the shelf runs into the side and the back, and is the biggest
    # part, so it would own the 3-way corner (and poke through the side and back)
    pl = load(tmp_path_factory, "corner", [
        ("Side", box(0, 0, 0, 6, 200, 300)),
        ("Back", box(0, 194, 0, 200, 200, 300)),
        ("Shelf", box(0, 0, 100, 400, 200, 106)),
    ])
    res = pl.run(dado())
    # the side|back finger joint is cut in two by the corner
    assert sorted(j.kind for j in res.joints) == ["dado", "dado", "fingers", "fingers"]
    assert len(res.corners) == 1 and res.plates[res.corners[0].owner].name != "Shelf"
    check_valid(res)
    shelf = {p.name: p for p in res.plates}["Shelf"]
    assert volume(common(shelf.jointed, box(0, 194, 100, 6, 200, 106))) < 1e-3


def _min_distance(loop_a, loop_b):
    """Smallest distance between two closed outlines (arcs as polylines)."""
    import numpy as np
    from vectorjoint.flatten import loop_polyline
    a = np.array([p[:2] for p in loop_polyline(loop_a, 3)])
    b = np.array([p[:2] for p in loop_polyline(loop_b, 3)])
    best = float("inf")
    for p, q in ((a, b), (b, a)):
        s0, s1 = q, np.roll(q, -1, axis=0)
        seg = s1 - s0
        ll = np.maximum((seg ** 2).sum(1), 1e-12)
        for pt in p:
            tt = np.clip(((pt - s0) * seg).sum(1) / ll, 0, 1)
            best = min(best, float(np.sqrt((((s0 + seg * tt[:, None]) - pt) ** 2).sum(1)).min()))
    return best


@pytest.mark.parametrize("name", ["slant_dado", "slant_dado_10"])
def test_slanted_dado_keeps_clear_of_edges(tmp_path_factory, name):
    # a divider leaning at 45° (or 10°) ends in hidden dados in the side walls, and
    # runs out past their top edge: that edge crosses the groove at a slant, so
    # its near side ends sooner. With a 6 mm tool's reliefs, the groove must still
    # keep a wall to the outline (it used to break through at 45°)
    from vectorjoint.joints import MIN_DADO_WALL
    pl = load(tmp_path_factory, name, models.MODELS[name]())
    res = pl.run(Settings.from_dict({"cnc": {"t_joints": "dado", "tool_diameter": 6}}))
    dados = [j for j in res.joints if j.kind == "dado"]
    assert len(dados) == 2
    for side in ("Left", "Right"):
        part = next(p for p in res.parts if p.name == side)
        loops = [lp for pk in part.pockets for lp in pk.loops]
        assert len(loops) == 1
        assert _min_distance(loops[0], part.outer) >= MIN_DADO_WALL
