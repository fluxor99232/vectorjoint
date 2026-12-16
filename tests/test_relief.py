"""CNC corner reliefs (dogbones / T-bones) and the check for places the tool can't reach."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vectorjoint import relief as R  # noqa: E402
from vectorjoint.flatten import section_faces  # noqa: E402
from vectorjoint.occ import volume  # noqa: E402
from vectorjoint.pipeline import Pipeline  # noqa: E402
from vectorjoint.settings import Settings  # noqa: E402
from vectorjoint.stepio import write_step  # noqa: E402
from tests import models  # noqa: E402
from tests.models import box  # noqa: E402


def _pipeline(tmp_path, name, parts):
    p = str(tmp_path / f"{name}.step")
    write_step(parts, p)
    pl = Pipeline()
    pl.load(p)
    return pl


def _cnc(**kw):
    s = Settings(cnc_above=1)            # everything on the CNC router
    for k, v in kw.items():
        setattr(s.cnc, k, v)
    return s


@pytest.fixture(scope="module")
def cnc_box(tmp_path_factory):
    """12 mm finger-jointed box: every inside corner is a joint corner."""
    return _pipeline(tmp_path_factory.mktemp("box"), "box12", models.butt_box(W=300, D=200, H=150, t=12))


@pytest.fixture(scope="module")
def slotted(tmp_path_factory):
    """A 3 mm divider with tabs through slots in a 12 mm bottom: 3 mm wide slots."""
    parts = [("Bottom", box(0, 0, 0, 200, 100, 12)),
             ("Divider", box(98.5, 0, 12, 101.5, 100, 80))]
    return _pipeline(tmp_path_factory.mktemp("slot"), "slotted", parts)


# ---------------------------------------------------------------- 2D planning

def test_dogbone_and_tbone_centres():
    # an L-shaped part, material on the left: the inside corner is at (10, 10)
    loop = [(0, 0, 0), (30, 0, 0), (30, 10, 0), (10, 10, 0), (10, 40, 0), (0, 40, 0)]
    cs = [c for c in R.loop_corners(loop) if c.turn < -R.MIN_TURN]
    assert len(cs) == 1 and (cs[0].x, cs[0].y) == (10, 10)
    cx, cy = R.relief_center(cs[0], 3, "dogbone")
    assert cx > 10 and cy > 10 and abs(((cx - 10) ** 2 + (cy - 10) ** 2) ** 0.5 - 3) < 1e-9
    # T-bone keeps the longer wall (x = 10, 30 long) straight: centre moves along the shorter one
    assert R.relief_center(cs[0], 3, "tbone") == pytest.approx((13, 10))


def test_slots_narrower_than_the_tool_get_no_reliefs():
    # a 3 x 20 slot (a hole, so clockwise) inside a 50 x 50 plate
    outer = [(0, 0, 0), (50, 0, 0), (50, 50, 0), (0, 50, 0)]
    slot = [(20, 15, 0), (20, 35, 0), (23, 35, 0), (23, 15, 0)]
    centres, skipped = R.plan_reliefs([outer, slot], 6, "dogbone")
    assert centres == [] and skipped == 4
    centres, skipped = R.plan_reliefs([outer, slot], 3, "dogbone")     # tool as wide as the slot
    assert len(centres) == 4 and skipped == 0


# ---------------------------------------------------------------- 3D, whole pipeline

@pytest.mark.parametrize("style", ["dogbone", "tbone"])
def test_reliefs_clear_every_joint_corner(cnc_box, style):
    s = _cnc(relief=style, tool_diameter=6)
    res = cnc_box.run(s)
    for p in res.plates:
        assert volume(p.shape) < volume(p.jointed) - 1         # material was removed
        # the tool now reaches everything: not even the usual corner slivers remain
        assert R.unreachable(section_faces(p), 6, min_area=0.05) == [], p.name
    assert not [w for w in cnc_box.all_warnings() if "can't reach" in w]


def test_without_reliefs_corners_stay_rounded(cnc_box):
    res = cnc_box.run(_cnc(relief="none", tool_diameter=6))
    p = res.plates[0]
    assert volume(p.shape) == pytest.approx(volume(p.jointed))
    slivers = R.unreachable(section_faces(p), 6, min_area=0.05)
    assert slivers and all(R.area(f) < 0.25 * 9 for f in slivers)  # only small corner fillets
    assert any("corner reliefs are off" in w for w in cnc_box.all_warnings())


def test_reliefs_follow_the_tool_and_machine(cnc_box):
    v = {}
    for tool in (3, 6):
        res = cnc_box.run(_cnc(tool_diameter=tool))
        v[tool] = sum(volume(p.shape) for p in res.plates)
    assert v[6] < v[3]                                     # bigger tool, bigger reliefs
    res = cnc_box.run(Settings(cnc_above=50))              # all laser: no reliefs
    assert all(volume(p.shape) == pytest.approx(volume(p.jointed)) for p in res.plates)


def test_slot_narrower_than_tool_is_reported(slotted):
    """3 mm divider on the laser, 12 mm bottom on the CNC with a 6 mm tool."""
    s = Settings(cnc_above=6)
    s.cnc.tool_diameter = 6
    res = slotted.run(s)
    assert {p.name: s.process_for(p.thickness) for p in res.plates} == {"Bottom": "cnc", "Divider": "laser"}
    assert any(j.kind == "tabs" for j in res.joints)
    warnings = slotted.all_warnings()
    reach = [w for w in warnings if "can't reach" in w]
    assert reach and all(w.startswith("Bottom:") for w in reach)
    assert any("at most 3 mm" in w and "'Divider'" in w for w in reach), reach
    assert any("narrower than the 6 mm tool got no relief" in w for w in warnings)
    bottom = [part for part in res.parts if part.name == "Bottom"][0]
    assert bottom.uncut                                    # shown in the preview
    placed = [pl for sh in res.sheets for pl in sh.parts if pl.part.name == "Bottom"][0]
    assert len(placed.uncut) == len(bottom.uncut)
    # no reliefs were cut into the too-narrow slots
    b = [p for p in res.plates if p.name == "Bottom"][0]
    assert volume(b.shape) == pytest.approx(volume(b.jointed))


@pytest.mark.parametrize("tool", [3, 2])
def test_slot_with_a_small_enough_tool(slotted, tool):
    s = Settings(cnc_above=6)
    s.cnc.tool_diameter = tool
    res = slotted.run(s)
    assert not [w for w in slotted.all_warnings() if "can't reach" in w]
    b = [p for p in res.plates if p.name == "Bottom"][0]
    assert volume(b.shape) < volume(b.jointed)             # slot corners got reliefs
    assert R.unreachable(section_faces(b), tool, min_area=0.05) == []


def test_tab_plate_on_cnc_gets_reliefs_at_the_tab_base(tmp_path):
    parts = [("Bottom", box(0, 0, 0, 200, 100, 12)),
             ("Divider", box(94, 0, 12, 106, 100, 80))]          # 12 mm divider: both on the CNC
    pl = _pipeline(tmp_path, "both", parts)
    res = pl.run(_cnc(tool_diameter=6))
    for p in res.plates:
        assert volume(p.shape) < volume(p.jointed), p.name
        assert R.unreachable(section_faces(p), 6, min_area=0.05) == [], p.name


def test_decorative_cutouts_only_with_all_corners(tmp_path):
    from vectorjoint.occ import cut_many
    plate = cut_many(box(0, 0, 0, 200, 100, 12), [box(50, 30, -1, 90, 70, 13)])   # square window
    pl = _pipeline(tmp_path, "window", [("Panel", plate)])
    res = pl.run(_cnc(tool_diameter=6, relief_corners="joints"))
    assert volume(res.plates[0].shape) == pytest.approx(volume(res.plates[0].jointed))
    res = pl.run(_cnc(tool_diameter=6, relief_corners="all"))
    assert volume(res.plates[0].shape) < volume(res.plates[0].jointed)
    assert R.unreachable(section_faces(res.plates[0]), 6, min_area=0.05) == []


def test_round_hole_smaller_than_tool(tmp_path):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    from vectorjoint.occ import cut_many
    hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(50, 50, -1), gp_Dir(0, 0, 1)), 2, 14).Shape()
    pl = _pipeline(tmp_path, "hole", [("Panel", cut_many(box(0, 0, 0, 100, 100, 12), [hole]))])
    pl.run(_cnc(tool_diameter=6))
    assert any("can't reach" in w and "at most 4 mm" in w for w in pl.all_warnings())
