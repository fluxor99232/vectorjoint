"""Laser and CNC: which machine cuts which material, and per-machine settings."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vectorjoint.export import export_all  # noqa: E402
from vectorjoint.pipeline import Pipeline  # noqa: E402
from vectorjoint.settings import Settings, material_key  # noqa: E402
from vectorjoint.stepio import write_step  # noqa: E402
from tests import models  # noqa: E402


@pytest.fixture(scope="module")
def mixed(tmp_path_factory):
    """6 mm walls, 3 mm bottom and top (tests/models.py mixed_box)."""
    p = str(tmp_path_factory.mktemp("mixed") / "mixed_box.step")
    write_step(models.mixed_box(), p)
    pl = Pipeline()
    pl.load(p)
    return pl


def test_threshold_and_overrides():
    s = Settings(cnc_above=6)
    assert s.process_for(3) == "laser"
    assert s.process_for(6) == "laser"
    assert s.process_for(6.02) == "laser"      # within the thickness tolerance
    assert s.process_for(12) == "cnc"
    s.materials[material_key(12.0)] = "laser"
    s.materials[material_key(3.0001)] = "cnc"
    assert s.process_for(12) == "laser" and s.process_for(3) == "cnc"
    assert material_key(6.35) == "6.35" and material_key(18.0) == "18"


def test_kerf_only_on_the_laser():
    s = Settings(cnc_above=4)
    s.laser.kerf_in, s.laser.kerf_table, s.laser.kerf = "vectorjoint", "", 0.2
    assert s.kerf_for(3) == 0.2
    assert s.kerf_for(6) == 0.0


def test_old_files_load_as_laser_settings():
    old = {"sheet_width": 600, "kerf_in": "vectorjoint", "kerf": 0.15, "output_format": "both",
           "finger_width": 12, "joint_overrides": {"A | B": {"kind": "tabs"}}}
    s = Settings.from_dict(old)
    assert s.laser.sheet_width == 600 and s.laser.kerf_in == "vectorjoint" and s.laser.kerf == 0.15
    assert s.laser.output_format == "both"
    assert s.cnc == Settings().cnc
    assert s.finger_width == 12 and s.joint("A | B").kind == "tabs"


def test_missing_values_come_from_base():
    base = Settings(cnc_above=10)
    base.cnc.sheet_width = 1220
    s = Settings.from_dict({"laser": {"sheet_width": 400}}, base)
    assert s.cnc.sheet_width == 1220 and s.cnc_above == 10 and s.laser.sheet_width == 400
    assert base.laser.sheet_width == 750           # base is not changed


def test_round_trip():
    s = Settings(cnc_above=8, materials={"3": "cnc", "x": "bogus"})
    s.cnc.tool_diameter = 3.175
    s.laser.sheet_height = 0
    s2 = Settings.from_dict(s.to_dict())
    assert s2.cnc.tool_diameter == 3.175 and s2.laser.sheet_height == 0
    assert s2.materials == {"3": "cnc"}


def test_mixed_materials_get_their_own_sheets(mixed, tmp_path):
    s = Settings(cnc_above=4)                     # 6 mm -> CNC, 3 mm -> laser
    s.cnc.sheet_width, s.cnc.sheet_height = 1000, 800
    s.cnc.tool_diameter, s.cnc.spacing = 8, 2     # spacing below the tool: the tool wins
    res = mixed.run(s)
    procs = {(sh.process, sh.thickness) for sh in res.sheets}
    assert procs == {("laser", 3.0), ("cnc", 6.0)}
    for sh in res.sheets:
        want = (1000, 800) if sh.process == "cnc" else (750, 460)
        assert (sh.width, sh.height) == want
    assert [sh.index for sh in res.sheets] == list(range(len(res.sheets)))
    cnc = [pl for sh in res.sheets if sh.process == "cnc" for pl in sh.parts]
    for i, a in enumerate(cnc):
        for b in cnc[i + 1:]:
            if a.sheet == b.sheet:
                gap = max(b.x - (a.x + a.w), a.x - (b.x + b.w), b.y - (a.y + a.h), a.y - (b.y + b.h))
                assert gap >= 8 - 1e-6
    assert not any("reliefs are off" in w for w in mixed.all_warnings())

    files = export_all(res.sheets, str(tmp_path / "box_cut"), s)
    names = sorted(os.path.basename(f) for f in files)
    assert len(names) == 2
    assert names[0].startswith("box_cut_cnc_6mm_sheet1of1_1000x800mm_") and names[0].endswith("_tool8mm.dxf")
    assert names[1].startswith("box_cut_laser_3mm_sheet1of1_750x460mm_") and names[1].endswith("parts.svg")

    s.cnc.relief = "none"
    mixed.run(s)
    assert any("reliefs are off" in w for w in mixed.all_warnings())


def test_one_machine_two_thicknesses(mixed, tmp_path):
    s = Settings()                                # both thicknesses on the laser
    res = mixed.run(s)
    assert {sh.process for sh in res.sheets} == {"laser"}
    names = sorted(os.path.basename(f) for f in export_all(res.sheets, str(tmp_path / "b"), s))
    assert [n[:20] for n in names] == ["b_laser_3mm_sheet1of", "b_laser_6mm_sheet1of"]
    assert not any("dogbone" in w for w in mixed.all_warnings())


def test_machine_choice_does_not_rebuild_joints(mixed):
    s = Settings()
    mixed.run(s)
    v = mixed.joint_builds
    s.materials["6"] = "cnc"
    s.cnc.sheet_width = 2000
    s.laser.kerf_in = "vectorjoint"
    mixed.run(s)
    assert mixed.joint_builds == v


def test_cli_machine_options(tmp_path):
    from vectorjoint.cli import main
    p = str(tmp_path / "mixed.step")
    write_step(models.mixed_box(), p)
    assert main([p, "-q", "--cnc-above", "4", "--cnc-sheet", "1200x900", "--tool", "4"]) == 0
    names = os.listdir(tmp_path)
    assert any(n.startswith("mixed_cut_cnc_6mm_sheet1of1_1200x900mm_") and n.endswith("_tool4mm.dxf") for n in names)
    assert any(n.startswith("mixed_cut_laser_3mm_") and n.endswith(".svg") for n in names)
