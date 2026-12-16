"""Screw holes that hold CNC parts to the spoilboard, and the optional inside-cut layer."""
import math
import os
import sys

import ezdxf
import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vectorjoint.export import export_all  # noqa: E402
from vectorjoint.flatten import loop_polyline  # noqa: E402
from vectorjoint.pipeline import Pipeline  # noqa: E402
from vectorjoint.screws import place_screws  # noqa: E402
from vectorjoint.settings import Settings  # noqa: E402
from vectorjoint.stepio import write_step  # noqa: E402
from tests import models  # noqa: E402

D, MARGIN, SPACING = 4.0, 8.0, 300.0


def rect(w, h, x=0.0, y=0.0, cw=False):
    lp = [(x, y, 0), (x + w, y, 0), (x + w, y + h, 0), (x, y + h, 0)]
    return lp[::-1] if cw else lp


def _clearance(p, loops):
    """Distance from p to the nearest profile."""
    best = math.inf
    for lp in loops:
        pts = loop_polyline(lp)
        for a, b in zip(pts, pts[1:] + pts[:1]):
            a, b = np.array(a), np.array(b)
            d = b - a
            t = np.clip(np.dot(np.array(p) - a, d) / max(np.dot(d, d), 1e-12), 0, 1)
            best = min(best, float(np.hypot(*(np.array(p) - (a + t * d)))))
    return best


def _check(loops, holes):
    for h in holes:
        assert _clearance(h, loops) >= MARGIN + D / 2 - 1e-6
    for i, a in enumerate(holes):
        for b in holes[i + 1:]:
            assert math.dist(a, b) >= D + MARGIN


def test_small_part_gets_two_holes_far_apart():
    loops = [rect(150, 150)]
    holes, note = place_screws(loops, D, MARGIN, SPACING)
    assert len(holes) == 2 and not note
    _check(loops, holes)
    assert math.dist(*holes) > 50


def _corner_pair(holes, w, h):
    c = MARGIN + D / 2
    near = lambda p, q: math.dist(p, q) < 3        # noqa: E731
    return ((any(near(p, (c, c)) for p in holes) and any(near(p, (w - c, h - c)) for p in holes)) or
            (any(near(p, (w - c, c)) for p in holes) and any(near(p, (c, h - c)) for p in holes)))


def test_rectangles_get_holes_at_diagonally_opposite_corners():
    for w, h in [(300, 200), (150, 150), (300, 300), (600, 100), (60, 400)]:
        loops = [rect(w, h)]
        holes, note = place_screws(loops, D, MARGIN, SPACING)
        assert len(holes) == 2 and not note, (w, h)
        _check(loops, holes)
        assert _corner_pair(holes, w, h), (w, h, holes)


def test_long_strip_gets_corner_holes_and_one_between():
    loops = [rect(1000, 100)]
    holes, _ = place_screws(loops, D, MARGIN, SPACING)
    assert len(holes) == 3
    _check(loops, holes)
    assert _corner_pair(holes, 1000, 100)
    assert any(300 < x < 700 for x, _ in holes)


def test_big_panel_gets_holes_about_spacing_apart():
    loops = [rect(1200, 600)]
    holes, _ = place_screws(loops, D, MARGIN, SPACING)
    assert 4 <= len(holes) <= 10
    assert _corner_pair(holes, 1200, 600)
    _check(loops, holes)
    # no point of the panel is far from a screw
    pts = np.array([(x, y) for x in np.linspace(0, 1200, 25) for y in np.linspace(0, 600, 13)])
    far = max(min(math.dist(p, h) for h in holes) for p in pts)
    assert far <= SPACING + 15


def test_holes_avoid_cutouts_and_go_into_each_arm():
    window = [rect(300, 200), rect(100, 60, 100, 70, cw=True)]
    holes, _ = place_screws(window, D, MARGIN, SPACING)
    _check(window, holes)
    assert not any(100 - 10 < x < 200 + 10 and 70 - 10 < y < 130 + 10 for x, y in holes)

    ell = [[(0, 0, 0), (400, 0, 0), (400, 80, 0), (80, 80, 0), (80, 300, 0), (0, 300, 0)]]
    holes, _ = place_screws(ell, D, MARGIN, SPACING)
    _check(ell, holes)
    assert any(x > 150 for x, _ in holes) and any(y > 100 for _, y in holes)   # one in each arm


def test_narrow_and_tiny_parts():
    holes, note = place_screws([rect(20, 300)], D, MARGIN, SPACING)
    assert holes == [] and "too narrow" in note
    holes, note = place_screws([rect(24, 24)], D, MARGIN, SPACING)    # room for one spot only
    assert len(holes) == 1 and "only one" in note


def test_arcs_count_as_profiles():
    # a disc of radius 50: holes stay inside by the margin
    disc = [[(-50, 0, 1.0), (50, 0, 1.0)]]
    holes, _ = place_screws(disc, D, MARGIN, SPACING)
    assert len(holes) == 2
    for x, y in holes:
        assert math.hypot(x, y) <= 50 - MARGIN - D / 2 + 1e-6


@pytest.fixture(scope="module")
def mixed(tmp_path_factory):
    p = str(tmp_path_factory.mktemp("mixed") / "mixed_box.step")
    write_step(models.mixed_box(), p)
    pl = Pipeline()
    pl.load(p)
    return pl


def test_pipeline_and_export(mixed, tmp_path):
    s = Settings(cnc_above=4)                           # 6 mm -> CNC, 3 mm -> laser
    s.cnc.screws = True
    s.cnc.screw_margin = 6
    s.laser.output_format = "svg"
    s.cnc.output_format = "both"
    res = mixed.run(s)
    cnc = [pl for sh in res.sheets if sh.process == "cnc" for pl in sh.parts]
    laser = [pl for sh in res.sheets if sh.process == "laser" for pl in sh.parts]
    assert cnc and laser
    assert all(not pl.screws for pl in laser)
    for pl in cnc:
        assert len(pl.screws) >= 2 or any(pl.part.name in w for w in res.layout_warnings)
        for h in pl.screws:
            assert _clearance(h, pl.loops) >= 6 + 2 - 1e-6

    files = export_all(res.sheets, str(tmp_path / "box"), s)
    dxf = [f for f in files if "_cnc_" in f and f.endswith(".dxf")][0]
    doc = ezdxf.readfile(dxf)
    drill = [e for e in doc.modelspace() if e.dxf.layer == "DRILL"]
    assert len(drill) == sum(len(pl.screws) for pl in cnc)
    assert all(e.dxftype() == "CIRCLE" and abs(e.dxf.radius - 2) < 1e-9 for e in drill)
    assert doc.layers.get("DRILL").rgb == (255, 0, 255)
    svg = [f for f in files if "_cnc_" in f and f.endswith(".svg")][0]
    assert open(svg).read().count("<circle") >= len(drill)
    assert all('id="DRILL"' not in open(f).read() for f in files if "_laser_" in f)

    s.cnc.screws = False
    res = mixed.run(s)
    files = export_all(res.sheets, str(tmp_path / "off"), s)
    dxf = [f for f in files if f.endswith(".dxf")][0]
    assert not [e for e in ezdxf.readfile(dxf).modelspace() if e.dxf.layer == "DRILL"]


def test_screw_settings_only_redo_the_layout(mixed):
    s = Settings(cnc_above=4)
    mixed.run(s)
    builds, flat = mixed.joint_builds, mixed._flat_key
    s.cnc.screws, s.cnc.screw_diameter = True, 5
    res = mixed.run(s)
    assert mixed.joint_builds == builds and mixed._flat_key == flat
    assert any(pl.screws for sh in res.sheets for pl in sh.parts)


def test_inside_cuts_layer_is_optional(mixed, tmp_path):
    s = Settings(cnc_above=4)
    res = mixed.run(s)
    for on in (True, False):
        s.cnc.inside_layer = on
        files = export_all(res.sheets, str(tmp_path / f"b{on}"), s)
        dxf = [f for f in files if "_cnc_" in f][0]
        layers = {ly.dxf.name for ly in ezdxf.readfile(dxf).layers}
        if on:
            assert {"CUT_OUTSIDE", "CUT_INSIDE"} <= layers and "CUT" not in layers
        else:
            assert "CUT" in layers and not layers & {"CUT_OUTSIDE", "CUT_INSIDE"}
