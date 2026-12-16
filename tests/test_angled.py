"""Joints between parts that meet at an angle (45° models in tests/models.py).

Every part must still be cut square to its sheet (laser and CNC can't cut
bevels): slots are as wide as the slanted finger's footprint, shoulders are set
back, and finger ends are square to their part, either flush with the other
part's far face or filling the slot (a corner sticking out)."""
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vectorjoint.occ import area, bbox, common, faces, plane_of, solids, volume  # noqa: E402
from vectorjoint.pipeline import Pipeline  # noqa: E402
from vectorjoint.settings import Settings  # noqa: E402
from vectorjoint.stepio import write_step  # noqa: E402
from tests import models  # noqa: E402

T = 3.0
SIN45 = math.sin(math.radians(45))


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    return str(tmp_path_factory.mktemp("angled"))


_cache = {}


def run(folder, name, **kw):
    key = (name, repr(sorted(kw.items())))
    if key not in _cache:
        path = os.path.join(folder, f"{name}.step")
        if not os.path.exists(path):
            write_step(models.MODELS[name](), path)
        pl = Pipeline()
        pl.load(path)
        _cache[key] = (pl, pl.run(Settings.from_dict(kw)))
    return _cache[key]


def by_name(res):
    return {p.name: p for p in res.plates}


def face_area_at(p, h):
    a = 0.0
    for f in faces(p.jointed):
        pl = plane_of(f)
        if pl is None:
            continue
        o, n = pl
        if abs(abs(float(n @ p.normal)) - 1) < 1e-6 and abs(float(p.normal @ o) - h) < 1e-4:
            a += area(f)
    return a


def assert_square_cut(p):
    """Volume = face area x thickness, and both faces alike: no bevels anywhere."""
    top, bottom = face_area_at(p, p.top), face_area_at(p, p.bottom)
    v = volume(p.jointed)
    assert abs(top - bottom) < 1e-3 * top, f"{p.name}: faces {top:.2f} / {bottom:.2f} mm²"
    assert abs(v - top * p.thickness) < 1e-3 * v, f"{p.name}: not a square-cut part"


@pytest.mark.parametrize("name", ["slant_tray", "slant_tray_overlap", "slant_tray_divider", "slant_tray_30",
                                  "slant_rest", "slant_rest_raised", "tilted_box"])
@pytest.mark.parametrize("kw", [{}, {"angled_ends": "flush"}, {"split_style": "shared"}],
                         ids=["full", "flush", "shared"])
def test_every_part_is_cut_square(folder, name, kw):
    pl, res = run(folder, name, **kw)
    for p in res.plates:
        assert_square_cut(p)
        assert len([s for s in solids(p.jointed) if volume(s) > 1e-3]) == 1, p.name
    for i, a in enumerate(res.plates):
        for b in res.plates[i + 1:]:
            assert volume(common(a.jointed, b.jointed)) < 1e-2, f"{a.name} / {b.name}"
    assert not [w for w in pl.all_warnings() if "loose" in w or "pieces" in w or "overlap" in w]
    jt = [j for j in res.joints if "°: cut square" in " ".join(j.notes)]
    assert jt, "the angled joint is reported"


def test_tabs_fill_the_slot_or_stay_flush(folder):
    # the board stands on the bottom (z = 0..3) at 45°: a tab filling its slot
    # sticks out below the bottom by t·cos 45°, a flush one doesn't
    _, full = run(folder, "slant_rest")
    _, flush = run(folder, "slant_rest", angled_ends="flush")
    zmin = lambda res: float(bbox(by_name(res)["Board"].jointed)[0][2])
    assert zmin(full) == pytest.approx(-T * SIN45, abs=1e-3)
    assert zmin(flush) == pytest.approx(0, abs=1e-3)
    # the same for the fingers of the tray's front, and of its bottom, whose
    # full-length fingers reach the front's outer face at the bottom's lower face
    _, full = run(folder, "slant_tray")
    _, flush = run(folder, "slant_tray", angled_ends="flush")
    assert float(bbox(by_name(full)["Front"].jointed)[0][2]) == pytest.approx(-T * SIN45, abs=1e-3)
    assert float(bbox(by_name(flush)["Front"].jointed)[0][2]) == pytest.approx(0, abs=1e-3)
    assert float(bbox(by_name(full)["Bottom"].jointed)[0][1]) == pytest.approx(0, abs=1e-3)
    assert float(bbox(by_name(flush)["Bottom"].jointed)[0][1]) == pytest.approx(T, abs=1e-3)


def test_slots_fit_the_slanted_tab(folder):
    # a 3 mm tab at 45° through 3 mm: the slot is t/sin + t/tan wide
    _, res = run(folder, "slant_rest")
    bottom = [p for p in res.parts if p.name == "Bottom"][0]
    jt = [j for j in res.joints if j.key == "Board | Bottom"][0]
    assert len(bottom.holes) == len(jt.segments) // 2        # tabs alternate with slot ends
    for h in bottom.holes:
        xs = sorted(abs(p[0] - q[0]) for p, q in zip(h, h[1:] + h[:1]))
        ys = sorted(abs(p[1] - q[1]) for p, q in zip(h, h[1:] + h[:1]))
        width = min(max(xs), max(ys))
        assert width == pytest.approx(T / SIN45 + T, abs=0.01)


def test_corner_goes_to_the_square_part(folder):
    _, res = run(folder, "slant_tray_overlap")
    names = {p.index: p.name for p in res.plates}
    angled = [k for k in res.corners if {names[i] for i in k.plates} >= {"Front", "Bottom"}]
    assert angled and {names[k.owner] for k in angled} == {"Left", "Right"}


def test_tab_that_would_hit_another_part_is_flush(folder):
    # a skid right under the bottom, where the board's tabs would stick out
    path = os.path.join(folder, "slant_rest_skid.step")
    write_step(models.slant_rest() + [("Skid", models.box(T, 40, -T, 240 - T, 110, 0))], path)
    pl = Pipeline()
    pl.load(path)
    res = pl.run(Settings())
    board, skid = by_name(res)["Board"], by_name(res)["Skid"]
    assert float(bbox(board.jointed)[0][2]) == pytest.approx(0, abs=1e-3)
    assert volume(common(board.jointed, skid.jointed)) < 1e-3


def test_split_halves_meet_square(folder):
    for style in ("alternate", "shared"):
        _, res = run(folder, "slant_rest_raised", split_style=style)
        p = by_name(res)
        assert {"Board (upper)", "Board (lower)"} <= set(p)
        jt = [j for j in res.joints if j.kind == "split"][0]
        assert jt.split_style == style
        # the bottom (z = 30..33) stays whole; both halves have tabs in its slots
        up, low = p["Board (upper)"].jointed, p["Board (lower)"].jointed
        assert volume(common(up, low)) < 1e-3
        assert float(bbox(up)[0][2]) < 31.5 < float(bbox(low)[1][2])


def test_no_hidden_dado_at_an_angle(folder):
    _, res = run(folder, "slant_rest", materials={"3": "cnc"}, cnc={"t_joints": "dado", "tool_diameter": 3})
    kinds = {j.key: j.kind for j in res.joints}
    assert kinds["Board | Bottom"] == "tabs"
    assert kinds["Board | Side L"] == "dado"


def test_square_wall_takes_the_slanted_crossing(folder):
    # side walls running down to the floor next to a slanted front and divider: the
    # angled joints stop at the walls, which fill the corner where front and bottom cross
    _, res = run(folder, "slant_tray_divider")
    p = by_name(res)
    for jt in res.joints:
        if jt.key in ("Bottom | Front", "Bottom | Divider"):
            assert jt.s1 - jt.s0 == pytest.approx(200 - 2 * T, abs=1e-3)
        if jt.key == "Bottom | Front":       # the walls cover the divider's foot anyway
            assert {p_.name for p_ in res.plates if p_.index in {q for q, _, _ in jt.blocked}} == {"Left", "Right"}
    # the wall reaches the outside of the corner: the front's outer face meets the floor at y = 3
    lo, hi = bbox(common(p["Left"].jointed, models.box(0, 0, 0, T, 7.3, T)))
    assert float(lo[1]) == pytest.approx(0, abs=1e-3) and float(lo[2]) == pytest.approx(0, abs=1e-3)


def test_overlaps_are_reported(folder):
    from vectorjoint.joints import _overlaps
    from vectorjoint.plates import analyse_solid
    a, _ = analyse_solid(0, "A", models.box(0, 0, 0, 100, 50, 3))
    b, _ = analyse_solid(1, "B", models.box(10, 10, 0, 13, 40, 30))
    (w,) = _overlaps([a, b])
    assert "'A' and 'B' overlap" in w


def test_part_touching_along_an_edge_gets_a_joint(folder):
    """The back and a divider are tilted 10° and cut square: they stand on the
    bottom along one edge only. They are extended into it (a bevelled butt
    joint), and where the divider passes through the walls, the walls are left alone."""
    pl, res = run(folder, "tilted_box")
    kinds = {j.key: j.kind for j in res.joints}
    assert kinds.get("Back | Bottom") == "fingers", kinds
    assert kinds.get("Bottom | Divider") == "tabs", kinds
    assert kinds.get("Bottom | Left") == "fingers" and "Bottom | Left #1" not in kinds, kinds
    assert any("extended 'Divider' into 'Bottom' (it only touched along an edge)" in m for m in res.info)
    assert not [w for w in pl.all_warnings() if "°: cut square" not in w], pl.all_warnings()
    p = by_name(res)
    for name in ("Back", "Divider"):
        lo, hi = bbox(p[name].jointed)
        assert lo[2] < 1.0, f"{name} doesn't reach into the bottom"


def test_split_far_from_the_origin(folder):
    """A split plate is cut in two by boxes around the model: a model far from
    the origin must not lose anything (it once lost a strip beyond x = -1050)."""
    _, near = run(folder, "tilted_box")
    _, far = run(folder, "tilted_box_far")
    off = (-1080.0, -680.0, 0.0)
    a, b = by_name(near), by_name(far)
    assert set(a) == set(b) and {"Brace (upper)", "Brace (lower)"} <= set(a), (set(a), set(b))
    for name in a:
        va, vb = volume(a[name].jointed), volume(b[name].jointed)
        assert abs(va - vb) < 1e-3 * va, f"{name}: {va:.1f} / {vb:.1f} mm³"
        (lo_a, hi_a), (lo_b, hi_b) = bbox(a[name].jointed), bbox(b[name].jointed)
        for k in range(3):
            assert abs(lo_a[k] + off[k] - lo_b[k]) < 0.01 and abs(hi_a[k] + off[k] - hi_b[k]) < 0.01, name
