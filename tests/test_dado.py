"""Dado joints: T-joints into CNC parts made as grooves instead of tabs and
slots. The groove is a pocket of the grooved part, so the pocket pipeline
(layers, reliefs, reach check, A/B sides) handles the rest."""
import os
import sys

import ezdxf
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tabsmith.export import export_all  # noqa: E402
from tabsmith.occ import common, cut_many, fuse_many, solids, volume  # noqa: E402
from tabsmith.pipeline import Pipeline  # noqa: E402
from tabsmith.settings import JointOverride, Settings  # noqa: E402
from tabsmith.stepio import write_step  # noqa: E402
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
        assert [(pk.side, round(pk.depth, 2)) for pk in parts[name].pockets] == [("A", 1.98)], name
        assert not parts[name].holes, name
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
    res = shelf.run(dado(dado_depth=50))
    # the shelf (6 x 194 mm across the joint) goes 3 mm into the side
    assert groove_in_side(res) == pytest.approx(6 * 3 * 194, rel=1e-3)
    plates = {p.name: p for p in res.plates}
    assert volume(common(plates["Shelf"].jointed, plates["Side L"].extended)) == pytest.approx(6 * 3 * 194, rel=1e-3)


def test_stopped_ends_get_reliefs_through_ends_dont(shelf):
    plain = by_name(shelf.run(dado(relief="none")))
    relieved = by_name(shelf.run(dado(relief="dogbone")))
    # the shelf groove in a side runs out of the front edge and stops at the
    # back panel: 2 corners relieved, each turning one vertex into three
    assert [len(lp) for lp in plain["Side L"].pockets[0].loops] == [4]
    assert [len(lp) for lp in relieved["Side L"].pockets[0].loops] == [8]
    # the tool reaches everything, including the rabbet in the back and the
    # T where the divider's groove meets the shelf's
    for part in relieved.values():
        assert not part.uncut, part.name


def test_clearance_widens_the_groove(shelf):
    s = dado()
    s.clearance = 0.2
    res = shelf.run(s)
    check_valid(res)
    assert groove_in_side(res) == pytest.approx(6.2 * 1.98 * 194, rel=2e-3)


def test_fallbacks(shelf):
    # groove narrower than the tool: tabs, silently
    res = shelf.run(dado(tool_diameter=8))
    assert {j.kind for j in res.joints} == {"fingers", "tabs"}
    assert not any(j.notes for j in res.joints)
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
