"""End-to-end checks on the sample models.

The key invariants of a correct joint set:
  * no two finished parts overlap in 3D (they can be assembled),
  * no material is lost: the parts fill exactly the union of the
    (butt-extended) plates,
  * every part is still a single piece,
  * the output files are produced and are valid."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vectorjoint.occ import common, fuse_many, solids, volume  # noqa: E402
from vectorjoint.pipeline import Pipeline  # noqa: E402
from vectorjoint.settings import JointOverride, Settings  # noqa: E402
from vectorjoint.export import export_all  # noqa: E402
from tests import models  # noqa: E402


@pytest.fixture(scope="session")
def step_files(tmp_path_factory):
    return models.write_all(str(tmp_path_factory.mktemp("models")))


def run(path, **kw):
    s = Settings.from_dict(kw)   # flat layout/kerf keys are laser settings
    pl = Pipeline()
    pl.load(path)
    return pl, pl.run(s), s


EXPECTED = {
    #             plates joints  kinds
    "butt_box": (5, 8, {"fingers": 8}),
    "overlap_box": (6, 12, {"fingers": 12}),
    "shelf": (7, 14, {"fingers": 8, "tabs": 6}),
    "egg_crate": (5, 6, {"halving": 6}),
    "tray": (7, 17, {"fingers": 8, "tabs": 8, "halving": 1}),
    "rotated_box": (6, 12, {"fingers": 12}),
    "mixed_box": (5, 8, {"fingers": 8}),
    "recessed_shelf": (4, 5, {"fingers": 2, "tabs": 3}),
    "corner_butt": (3, 3, {"fingers": 3}),
    "corner_overlap": (3, 3, {"fingers": 3}),
    "corner_butt_raised": (3, 3, {"fingers": 1, "tabs": 2}),
    "corner_overlap_raised": (3, 4, {"fingers": 2, "tabs": 2}),
    "dividers": (5, 12, {"fingers": 5, "tabs": 6, "halving": 1}),
    "dividers_raised": (7, 16, {"fingers": 2, "tabs": 8, "halving": 2, "split": 4}),
    "dividers_butt": (6, 9, {"fingers": 3, "tabs": 5, "split": 1}),
    "dividers_butt_raised": (9, 12, {"fingers": 1, "tabs": 6, "split": 5}),
    "pocket_box": (5, 8, {"fingers": 8}),
    "cabinet": (7, 14, {"fingers": 8, "tabs": 6}),
    "two_piece_box": (6, 11, {"fingers": 10, "dovetail": 1}),
    "table_top": (3, 3, {"dovetail": 3}),
    "slant_tray": (5, 8, {"fingers": 8}),
    "slant_tray_overlap": (5, 8, {"fingers": 8}),
    "slant_tray_divider": (6, 13, {"fingers": 10, "tabs": 3}),
    "slant_rest": (4, 5, {"fingers": 2, "tabs": 3}),
    "slant_rest_raised": (5, 9, {"tabs": 8, "split": 1}),
}
# parts meeting at an angle are cut square: their joints leave small gaps, and
# fingers may stick out, so these don't fill exactly the plates' union
ANGLED = {"slant_tray", "slant_tray_overlap", "slant_tray_divider", "slant_rest", "slant_rest_raised"}


@pytest.mark.parametrize("name", list(EXPECTED))
def test_joints_are_valid(step_files, name):
    pl, res, s = run(step_files[name])
    n_plates, n_joints, kinds = EXPECTED[name]
    assert len(res.plates) == n_plates
    assert len(res.joints) == n_joints
    got = {}
    for j in res.joints:
        got[j.kind] = got.get(j.kind, 0) + 1
    assert got == kinds

    # no interference between finished parts (the joint engine's result: CNC
    # corner reliefs only take material away)
    for i, a in enumerate(res.plates):
        for b in res.plates[i + 1:]:
            v = volume(common(a.jointed, b.jointed))
            assert v < 1e-2, f"{a.name} and {b.name} overlap by {v:.3f} mm^3"

    # nothing lost, nothing added
    if name not in ANGLED:
        union = volume(fuse_many([p.extended for p in res.plates]))
        total = sum(volume(p.jointed) for p in res.plates)
        assert abs(total - union) < 1e-3 * union

    # single pieces, nothing left over
    for p in res.plates:
        assert len([x for x in solids(p.shape) if volume(x) > 1e-3]) == 1, p.name
        assert volume(p.shape) <= volume(p.jointed) + 1e-3, p.name
    for part in res.parts:
        assert part.outer and not part.extra_outers, part.name
    assert not [w for w in pl.all_warnings() if "loose" in w or "split" in w]


def test_halving_slots_open_from_opposite_edges(step_files):
    pl, res, s = run(step_files["egg_crate"], kerf=0)
    for part in res.parts:
        # slots are notches in the outline, never holes
        assert not part.holes
    for j in res.joints:
        assert len(j.segments) == 2 and j.segments[0].owner != j.segments[1].owner


def test_tabs_make_slots_in_the_pierced_plate(step_files):
    pl, res, s = run(step_files["shelf"], kerf=0)
    by = {p.name: p for p in res.parts}
    # each side has 5 tabs of the fixed shelf going through it
    assert len(by["Side L"].holes) == 5
    assert len(by["Bottom"].holes) == 5      # divider tabs
    assert len(by["Back"].holes) == 11 + 6   # shelf + divider tabs


def test_overrides(step_files):
    path = step_files["overlap_box"]
    pl, res, s = run(path)
    key = res.joints[0].key
    s.joint_overrides[key] = JointOverride(kind="fingers", count=5)
    res = pl.run(s)
    j = [j for j in res.joints if j.key == key][0]
    assert len(j.segments) == 5
    s.joint_overrides[key] = JointOverride(kind="butt")
    res = pl.run(s)
    j = [j for j in res.joints if j.key == key][0]
    assert len(j.segments) == 1
    for i, a in enumerate(res.plates):
        for b in res.plates[i + 1:]:
            assert volume(common(a.shape, b.shape)) < 1e-2


def test_kerf_grows_parts(step_files):
    _, r0, _ = run(step_files["butt_box"], kerf=0)
    _, r1, _ = run(step_files["butt_box"], kerf=0.2, kerf_in="vectorjoint", kerf_table="")
    from vectorjoint.flatten import loop_area
    a0 = abs(loop_area(r0.parts[0].outer))
    a1 = abs(loop_area(r1.parts[0].outer))
    assert a1 > a0
    # the finger hole in the front shrinks
    f0 = [p for p in r0.parts if p.name == "Front"][0]
    f1 = [p for p in r1.parts if p.name == "Front"][0]
    assert abs(loop_area(f1.holes[0])) < abs(loop_area(f0.holes[0]))


def test_export_files(step_files, tmp_path):
    import ezdxf
    pl, res, s = run(step_files["tray"], output_format="both")
    files = export_all(res.sheets, str(tmp_path / "tray"), s)
    assert len(files) == 2 * len(res.sheets)    # one file per sheet and format
    doc = ezdxf.readfile([f for f in files if f.endswith(".dxf")][0])
    cut = [e for e in doc.modelspace() if e.dxf.layer == "CUT"]
    assert len(cut) >= len(res.parts)
    svg = open([f for f in files if f.endswith(".svg")][0]).read()
    assert svg.count("<path") >= len(res.parts)
    import xml.dom.minidom
    xml.dom.minidom.parseString(svg)


def test_layout_respects_sheet(step_files):
    pl, res, s = run(step_files["butt_box"], sheet_width=300, sheet_height=250)
    for sh in res.sheets:
        for p in sh.parts:
            assert p.x >= 0 and p.y >= 0
            assert p.x + p.w <= sh.width + 1e-6 and p.y + p.h <= sh.height + 1e-6
    # parts on one sheet must not overlap
    for sh in res.sheets:
        for i, a in enumerate(sh.parts):
            for b in sh.parts[i + 1:]:
                assert a.x + a.w <= b.x + 1e-6 or b.x + b.w <= a.x + 1e-6 or \
                    a.y + a.h <= b.y + 1e-6 or b.y + b.h <= a.y + 1e-6


def test_mixed_thickness_gets_separate_sheets(step_files):
    pl, res, s = run(step_files["mixed_box"])
    assert sorted({sh.thickness for sh in res.sheets}) == [3.0, 6.0]


def test_arcs_bulge_the_right_way():
    """A quarter-round corner must stay convex in SVG and in the preview geometry."""
    import math
    import re
    from types import SimpleNamespace
    from vectorjoint.export import sheet_svg
    from vectorjoint.flatten import arc_points
    # preview maths: CCW quarter arc from (1,0) to (0,1) passes through 45 deg
    pts = arc_points((1, 0), (0, 1), math.tan(math.pi / 8), 1)
    mid = pts[len(pts) // 2 - 1]
    assert abs(math.hypot(*mid) - 1) < 1e-9 and mid[0] > 0 and mid[1] > 0
    # SVG: render the same square-with-rounded-corner and sample the arc
    loop = [(0, 0, 0), (10, 0, 0), (10, 8, math.tan(math.pi / 8)), (8, 10, 0), (0, 10, 0)]
    part = SimpleNamespace(name="p")
    pl = SimpleNamespace(loops=[loop], part=part, label_size=0)
    sh = SimpleNamespace(index=0, thickness=3, width=10, height=10, parts=[pl])
    svg = sheet_svg([sh], SimpleNamespace(labels=False, draw_sheet_outline=False))
    arc = re.search(r"A([\d.]+),[\d.]+ 0 (\d) (\d) ([\d.]+),([\d.]+)", svg)
    assert arc, svg
    r, large, sweep = float(arc.group(1)), int(arc.group(2)), int(arc.group(3))
    assert abs(r - 2) < 1e-6 and large == 0
    # from (10, 8) to (8, 10) y-up == screen (10, 2) -> (8, 0): convex corner means the
    # centre is at screen (8, 2), i.e. counter-clockwise on screen -> sweep-flag 0
    assert sweep == 0


def test_unnamed_bodies_are_named_by_position(step_files):
    """Some CAD programs call every body 'Body 01': parts get names from where they sit."""
    pl, res, s = run(step_files["corner_butt_raised"])
    assert [p.name for p in res.plates] == ["Back", "Right", "Bottom"]
    assert {j.key for j in res.joints} == {"Back | Right", "Back | Bottom", "Bottom | Right"}


def test_generic_name_detection():
    from vectorjoint.stepio import is_generic
    for n in ["Body 01", "Body", "root", "Solid1", "Part 3", "", "Body (2)", "Body 01 (1)"]:
        assert is_generic(n), n
    for n in ["Back", "Side L", "Lid", "Body panel"]:
        assert not is_generic(n), n


def test_plate_through_plate_is_split(step_files):
    """A raised bottom passing right through two dividers: the dividers are split into
    upper and lower halves whose tabs alternate through slots in the bottom."""
    pl, res, s = run(step_files["dividers_raised"])
    names = sorted(p.name for p in res.plates)
    assert names == ["Back", "Bottom", "Divider (lower)", "Divider (upper)",
                     "Partition (lower)", "Partition (upper)", "Right"]
    bottom = next(p for p in res.plates if p.name == "Bottom")
    for jt in res.joints:
        if jt.kind != "split":
            continue
        assert jt.split != bottom.index
        tabs = [sg.side for sg in jt.segments if sg.owner == jt.split]
        assert 1 in tabs and -1 in tabs
        assert jt.segments[0].owner == jt.segments[-1].owner == bottom.index
    assert not pl.all_warnings()

    # flipping a split joint splits the other plate instead
    from vectorjoint.settings import JointOverride
    s2 = Settings()
    for j in res.joints:
        if j.kind == "split" and "Divider" in j.key:
            s2.joint_overrides[j.key] = JointOverride(flip=True)
    pl2 = Pipeline(); pl2.load(step_files["dividers_raised"]); res2 = pl2.run(s2)
    names = {p.name for p in res2.plates}
    assert {"Bottom (front)", "Bottom (back)", "Divider"} <= names, names
    for i, a in enumerate(res2.plates):
        for b in res2.plates[i + 1:]:
            assert volume(common(a.shape, b.shape)) < 1e-2, (a.name, b.name)


def test_pieces_modelled_separately_interlock(step_files):
    """Divider pieces modelled separately (no-overlap style) butt into the same plate
    from both sides: their tabs alternate through one row of slots (asked for:
    Automatic would share the slots here, see test_split.py)."""
    pl, res, s = run(step_files["dividers_butt_raised"], split_style="alternate")
    names = {p.name for p in res.plates}
    assert {"Divider (upper)", "Divider (lower)", "Partition (front, upper)",
            "Partition (back, lower)", "Bottom", "Back", "Right"} <= names, names
    for jt in res.joints:
        if jt.kind != "split":
            continue
        owners = [sg.owner for sg in jt.segments]
        assert owners[0] == owners[-1] == jt.b
        assert jt.a in owners and jt.partner in owners
    assert not pl.all_warnings()


def test_kerf_per_thickness():
    s = Settings()
    assert s.kerf_for(3) == 0                     # the laser software compensates by default
    s.laser.kerf_in = "vectorjoint"
    s.laser.kerf_table = "3: 0.1, 6mm: 0.15; junk"
    s.laser.kerf = 0.2
    assert s.kerf_for(3.0) == 0.1 and s.kerf_for(6.02) == 0.15 and s.kerf_for(4) == 0.2


def test_step_variants(step_files, tmp_path):
    """Compressed (gzip / zip) and UTF-16 / BOM STEP files read like plain ones."""
    import gzip
    import zipfile
    from vectorjoint.stepio import read_step
    src = open(step_files["dividers"], "rb").read()
    variants = {
        "gz": gzip.compress(src),
        "u16": src.decode().encode("utf-16"),
        "bom": b"\xef\xbb\xbf" + src,
    }
    for name, data in variants.items():
        (tmp_path / f"{name}.step").write_bytes(data)
    with zipfile.ZipFile(tmp_path / "zip.step", "w") as z:
        z.writestr("design.stp", src)
    for name in [*variants, "zip"]:
        assert len(read_step(str(tmp_path / f"{name}.step"))) == 5, name
    (tmp_path / "junk.step").write_bytes(b"not a step file")
    with pytest.raises(IOError, match="starts with"):
        read_step(str(tmp_path / "junk.step"))
