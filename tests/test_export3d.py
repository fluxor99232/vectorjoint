"""STEP export of the finished parts: the assembled model and one file per
sheet with the parts where they lie on it."""
import math
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vectorjoint.cli import main as cli_main  # noqa: E402
from vectorjoint.export3d import export_step  # noqa: E402
from vectorjoint.flatten import loop_polyline  # noqa: E402
from vectorjoint.occ import bbox, point_in_solid, volume  # noqa: E402
from vectorjoint.pipeline import Pipeline  # noqa: E402
from vectorjoint.screws import screws_3d  # noqa: E402
from vectorjoint.settings import PartOverride, Settings  # noqa: E402
from vectorjoint.stepio import read_step, write_step  # noqa: E402
from tests import models  # noqa: E402


@pytest.fixture(scope="module")
def pocket_box(tmp_path_factory):
    d = tmp_path_factory.mktemp("export3d")
    p = str(d / "pocket_box.step")
    write_step(models.pocket_box(), p)
    pl = Pipeline()
    pl.load(p)
    s = Settings(cnc_above=10)
    s.cnc.screws = True
    return pl, pl.run(s), s, d


def test_assembled(pocket_box):
    pl, res, s, d = pocket_box
    os.makedirs(d / "a")
    files = export_step(res.plates, res.sheets, str(d / "a" / "box"), s)
    assert files[0].endswith("box_assembled.step")
    back = read_step(files[0])
    holes = screws_3d(res.sheets, res.plates)
    assert sorted(x.name for x in back) == sorted(p.name for p in res.plates)
    for x in back:
        p = next(q for q in res.plates if q.name == x.name)
        # the finished part (joints, reliefs, pockets) where it is in the design
        # minus its screw holes, 4 mm through 18 mm (clear of pockets and cuts)
        n = len(holes[p.index])
        assert n >= 2
        assert volume(p.shape) - volume(x.shape) == pytest.approx(n * math.pi * 2 ** 2 * 18, rel=1e-4)
        assert np.allclose(bbox(x.shape)[0], bbox(p.shape)[0], atol=1e-4)


def test_left_out_parts_are_left_out(pocket_box):
    pl, res, s, d = pocket_box
    os.makedirs(d / "b")
    s2 = Settings.from_dict(s.to_dict())
    s2.part_overrides = {"Front": PartOverride(include=False)}
    files = export_step(res.plates, res.sheets, str(d / "b" / "box"), s2)
    assert "Front" not in {x.name for x in read_step(files[0])}


def test_sheets(pocket_box):
    pl, res, s, d = pocket_box
    os.makedirs(d / "c")
    files = export_step(res.plates, res.sheets, str(d / "c" / "box"), s)
    sheet_files = [f for f in files if not f.endswith("_assembled.step")]
    assert len(sheet_files) == len(res.sheets)
    assert "_cnc_18mm_sheet1of1_" in sheet_files[0] and sheet_files[0].endswith("_tool6mm.step")
    solids = {x.name: x.shape for x in read_step(sheet_files[0])}
    sh = res.sheets[0]
    assert len(solids) == len(sh.parts)
    for pl_ in sh.parts:
        shp = solids[pl_.part.name]
        lo, hi = bbox(shp)
        # lying on the sheet, z = 0 .. thickness, exactly where the 2D outline is
        pts = np.concatenate([np.asarray(loop_polyline(lp, 1)) for lp in pl_.loops[:pl_.outer_count]])
        assert lo[2] == pytest.approx(0, abs=1e-6) and hi[2] == pytest.approx(18, abs=1e-6)
        assert np.allclose(lo[:2], pts.min(0), atol=1e-3) and np.allclose(hi[:2], pts.max(0), atol=1e-3)
        # side A pockets open upwards, side B pockets downwards, where the 2D pockets are
        for pk in pl_.pockets:
            # some point inside the pocket is open on its own side and solid at the other
            pts = np.asarray(loop_polyline(pk.loops[0], 1))
            c = pts.mean(0)
            probes = [c] + [c + 0.6 * (q - c) for q in pts]
            top, bottom = (18 - 0.5, 0.5) if pk.side == "A" else (0.5, 18 - 0.5)
            assert any(not point_in_solid(shp, np.array([x, y, top])) and
                       point_in_solid(shp, np.array([x, y, bottom])) for x, y in probes), \
                (pl_.part.name, pk.side, pk.depth)
        # screw holes go through
        for x, y in pl_.screws:
            assert not point_in_solid(shp, np.array([x, y, 9.0]))
    # the front and back are laid out flipped (their pockets are on the other face)
    assert {p.part.name for p in sh.parts if p.part.flipped} == {"Front", "Back"}


def test_cli(tmp_path):
    src = tmp_path / "shelf.step"
    write_step(models.shelf(), str(src))
    assert cli_main([str(src), "--step", "-q"]) == 0
    names = sorted(os.listdir(tmp_path))
    assert "shelf_cut_assembled.step" in names
    assert len([n for n in names if n.startswith("shelf_cut_laser_6mm_sheet") and n.endswith(".step")]) == \
        len([n for n in names if n.startswith("shelf_cut_laser_6mm_sheet") and n.endswith(".svg")])


def test_only_what_was_asked_for(pocket_box):
    pl, res, s, d = pocket_box
    os.makedirs(d / "d")
    base = str(d / "d" / "box")
    files = export_step(res.plates, res.sheets, base, s, assembled=True, per_sheet=False)
    assert files == [base + "_assembled.step"]
    files = export_step(res.plates, res.sheets, base, s, assembled=False, per_sheet=True)
    assert len(files) == len(res.sheets) and not any(f.endswith("_assembled.step") for f in files)
    assert os.path.exists(base + "_assembled.step")          # left alone
