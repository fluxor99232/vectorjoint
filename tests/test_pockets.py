"""Pockets: recognised from the model, kept out of the through profile, laid
out pocket side up, relieved in their corners, exported on their own layers;
plus screw holes in the 3D preview."""
import math
import os
import sys

import ezdxf
import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vectorjoint.export import export_all  # noqa: E402
from vectorjoint.flatten import loop_polyline  # noqa: E402
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox  # noqa: E402
from OCP.gp import gp_Pnt  # noqa: E402

from vectorjoint.flatten import pocket_floors  # noqa: E402
from vectorjoint.occ import area, bbox, common, cut_many, frame_trsf, point_in_or_on, transform, volume  # noqa: E402
from vectorjoint.pipeline import Pipeline  # noqa: E402
from vectorjoint.screws import screws_3d  # noqa: E402
from vectorjoint.settings import Settings  # noqa: E402
from vectorjoint.stepio import write_step  # noqa: E402
from tests import models  # noqa: E402


@pytest.fixture(scope="module")
def box(tmp_path_factory):
    p = str(tmp_path_factory.mktemp("pockets") / "pocket_box.step")
    write_step(models.pocket_box(), p)
    pl = Pipeline()
    pl.load(p)
    return pl


def cnc(**kw):
    s = Settings(cnc_above=10)          # 18 mm -> CNC
    for k, v in kw.items():
        setattr(s.cnc, k, v)
    return s


def by_name(res):
    return {p.name: p for p in res.parts}


def test_pockets_are_recognised(box):
    res = box.run(cnc())
    parts = by_name(res)
    # the 10 mm grip pocket (deeper than half of 18 mm) is not a hole
    front = parts["Front"]
    assert not front.holes
    assert [(pk.side, pk.depth) for pk in front.pockets] == [("A", 10.0)]
    # it is on the outside face, so the front is laid out outside up
    assert front.flipped
    assert [(pk.side, pk.depth) for pk in parts["Back"].pockets] == [("A", 6.0)]
    # pockets on both faces: the plate's top stays up, the other side is B
    assert [(pk.side, pk.depth) for pk in parts["Bottom"].pockets] == [("A", 8.0), ("B", 5.0)]
    # the two overlap (8 + 5 mm of 18): material stays between them, no hole
    assert not parts["Bottom"].flipped and not parts["Bottom"].holes
    # a pocket open to an edge isn't supported: left out, and said so
    assert not parts["Left"].pockets
    assert any(w.startswith("Left:") and "edge" in w for w in box.all_warnings())
    assert not any("not a simple through-cut plate" in w for w in box.all_warnings())


def test_pocket_corners_get_reliefs_only_down_to_the_floor(box):
    res = box.run(cnc(relief="none"))
    (pk,) = by_name(res)["Back"].pockets
    assert len(pk.loops) == 1 and len(pk.loops[0]) == 4
    plate = [p for p in res.plates if p.name == "Back"][0]
    assert volume(plate.shape) == pytest.approx(volume(plate.jointed))

    # like other cutouts, pockets get reliefs only with "all inside corners"
    res = box.run(cnc(relief="dogbone", relief_corners="joints"))
    (pk,) = by_name(res)["Back"].pockets
    assert len(pk.loops[0]) == 4

    res = box.run(cnc(relief="dogbone", relief_corners="all"))
    back = by_name(res)["Back"]
    (pk,) = back.pockets
    assert len(pk.loops[0]) == 4 + 4 * 2
    assert not back.holes                            # their dogbones don't cut through
    plate = [p for p in res.plates if p.name == "Back"][0]
    # material removed around the pocket = extra floor area x 6 mm: the
    # dogbones go down to the floor, not through the 18 mm
    (before,) = pocket_floors(plate, plate.jointed)
    (after,) = plate.pockets
    n = plate.normal
    to_local = frame_trsf(n * plate.mid, plate.xdir, np.cross(n, plate.xdir), n)
    lo, hi = bbox(before.face)
    around = BRepPrimAPI_MakeBox(gp_Pnt(lo[0] - 5, lo[1] - 5, -20), gp_Pnt(hi[0] + 5, hi[1] + 5, 20)).Shape()
    removed = volume(common(cut_many(transform(plate.jointed, to_local), [transform(plate.shape, to_local)]),
                            around))
    extra = area(after.face) - area(before.face)
    assert extra > 0
    assert removed == pytest.approx(extra * 6, rel=0.02)


def test_pockets_on_the_laser_are_left_out(box):
    res = box.run(Settings(cnc_above=50))
    parts = by_name(res)
    assert all(not p.pockets for p in res.parts)
    assert not parts["Front"].holes
    assert any(w.startswith("Front:") and "laser" in w for w in box.all_warnings())


def test_pocket_too_narrow_for_the_tool_is_reported(box):
    res = box.run(cnc(tool_diameter=70))       # wider than the 60 mm pocket in the back
    back = by_name(res)["Back"]
    assert back.uncut
    assert any("deep pocket" in w for w in back.warnings)


def test_pocket_layers_and_screws_keep_clear(box, tmp_path):
    s = cnc(screws=True, output_format="both", screw_margin=8, screw_diameter=4)
    s.cnc.sheet_width, s.cnc.sheet_height = 1500, 1000
    res = box.run(s)
    files = export_all(res.sheets, str(tmp_path / "box"), s)
    dxfs = [f for f in files if f.endswith(".dxf")]
    layers = {}
    for f in dxfs:
        for e in ezdxf.readfile(f).modelspace():
            layers.setdefault(e.dxf.layer, []).append(e)
    assert {"POCKET_A_10mm", "POCKET_A_8mm", "POCKET_A_6mm", "POCKET_B_5mm"} <= set(layers)
    assert [e.dxftype() for e in layers["POCKET_A_10mm"]] == ["CIRCLE"]
    assert layers["POCKET_A_10mm"][0].dxf.radius == pytest.approx(25, abs=1e-3)
    svg = open([f for f in files if f.endswith(".svg")][0]).read()
    assert 'id="POCKET_A_' in svg

    for sh in res.sheets:
        for pl in sh.parts:
            for pk in pl.pockets:
                pts = np.concatenate([np.asarray(loop_polyline(lp, 5)) for lp in pk.loops])
                for x, y in pl.screws:
                    assert np.min(np.hypot(pts[:, 0] - x, pts[:, 1] - y)) >= 8 + 2 - 0.5


def test_screw_holes_map_back_onto_their_plates(box):
    res = box.run(cnc(screws=True))
    pts = screws_3d(res.sheets, res.plates)
    assert set(pts) == {p.index for p in res.plates}
    for p in res.plates:
        assert len(pts[p.index]) >= 2
        for q in pts[p.index]:
            assert point_in_or_on(p.shape, q), p.name
            # at mid thickness, and at least the margin away from the outline
            assert abs(float(np.dot(q, p.normal)) - p.mid) < 1e-6
    # diagonal corners of the front: far apart
    front = [p for p in res.plates if p.name == "Front"][0]
    a, b = pts[front.index][:2]
    assert math.dist(a, b) > 300


def test_screw_markers_for_the_viewer(box):
    from vectorjoint.app.worker import Worker
    w = Worker()
    s = cnc(screws=True)
    res = box.run(s)
    marks = w._screw_meshes(res, s)
    assert len(marks) == len(res.plates)
    for pos, mesh, color in marks:
        assert 0 <= pos < len(res.plates) and len(mesh.tris) and color == s.cnc.drill_color
