"""Dovetail keys: edge-to-edge seams between coplanar parts of the same
thickness are joined by rounded dovetail keys, all on one part (or
alternating), only where they keep clear of everything else."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vectorjoint import dovetail as DT  # noqa: E402
from vectorjoint.occ import common, volume  # noqa: E402
from vectorjoint.pipeline import Pipeline  # noqa: E402
from vectorjoint.settings import JointOverride, Settings  # noqa: E402
from vectorjoint.stepio import write_step  # noqa: E402
from tests import models  # noqa: E402
from tests.test_dado import check_valid  # noqa: E402


def load(tmp_path_factory, name):
    p = str(tmp_path_factory.mktemp("dt") / f"{name}.step")
    write_step(models.MODELS[name](), p)
    pl = Pipeline()
    pl.load(p)
    return pl


@pytest.fixture(scope="module")
def two_piece(tmp_path_factory):
    return load(tmp_path_factory, "two_piece_box")


@pytest.fixture(scope="module")
def table(tmp_path_factory):
    return load(tmp_path_factory, "table_top")


def dovetails(res):
    return [j for j in res.joints if j.auto_kind == "dovetail"]


def test_seams_found(two_piece, table):
    r = two_piece.run(Settings())
    (j,) = dovetails(r)
    assert j.key == "Bottom L | Bottom R" and j.kind == "dovetail"
    assert abs((j.s1 - j.s0) - 200) < 0.1
    r = table.run(Settings(cnc_above=5))
    assert sorted(j.key for j in dovetails(r)) == ["Board A | Board B", "Board A | Board C",
                                                   "Board B | Board C"]


def test_valid_and_alternating(two_piece):
    r = two_piece.run(Settings(clearance=0, dovetail_style="alternate"))
    check_valid(r)
    (j,) = dovetails(r)
    assert len(j.segments) >= 4
    owners = [s.owner for s in j.segments]
    assert all(a != b for a, b in zip(owners, owners[1:]))


def test_one_side_keys_on_the_bigger_part(table):
    r = table.run(Settings(cnc_above=5, clearance=0))
    check_valid(r)
    for j in dovetails(r):
        assert j.segments
        vol = {i: volume(r.plates[i].shape) for i in (j.a, j.b)}
        assert {s.owner for s in j.segments} == {max(vol, key=vol.get)}, j.key


def test_depth_and_width(two_piece):
    s = Settings(dovetail_depth=10, dovetail_width=20)
    (j,) = dovetails(two_piece.run(s))
    assert j.segments and all(abs(g.s1 - g.s0 - 20) < 1e-6 for g in j.segments)
    assert DT.key_size(3, 1, 10, 20) == (10, 20 / 1.4, 20)
    d, neck, head = DT.key_size(18, 3, 5, 5)          # too small for the rounding: grown
    assert d == 13 and neck == 13 and abs(head - 13 * 1.4) < 1e-9


def test_keys_clear_of_fingers_and_ends(two_piece):
    s = Settings()
    r = two_piece.run(s)
    (j,) = dovetails(r)
    t = r.plates[j.a].thickness
    rr = DT.rounding(t, s.process_for(t), s.cnc.tool_diameter)
    depth, _, head = DT.key_size(t, rr)
    margin = DT.margin_for(t, rr, depth)
    assert margin >= depth
    # the bottom's finger joints reach t into each end of the seam
    for sg in j.segments:
        assert sg.s0 - j.s0 >= t + margin - 1e-6
        assert j.s1 - sg.s1 >= t + margin - 1e-6
    for a, b in zip(j.segments, j.segments[1:]):
        assert b.s0 - a.s1 >= 2 * margin - 1e-6


def test_keys_clear_of_hole(table):
    r = table.run(Settings(cnc_above=5))
    j = next(j for j in dovetails(r) if j.key == "Board B | Board C")
    # the hole at x=520 (r=12) sits on the B|C seam (x 500..800 at y=300)
    for sg in j.segments:
        assert sg.s0 - j.s0 > 520 - 500 + 12, (sg.s0, sg.s1)


def test_rounding():
    assert DT.rounding(18, "cnc", 6) == 3
    assert DT.rounding(3, "laser", 6) == 1
    assert DT.rounding(1, "laser", 6) == 0.5
    assert DT.rounding(12, "laser", 6) == 2


def test_overrides(two_piece):
    key = "Bottom L | Bottom R"
    s = Settings()
    s.joint_overrides = {key: JointOverride(kind="none")}
    r = two_piece.run(s)
    (j,) = dovetails(r)
    assert j.kind == "none" and not j.segments
    base = dovetails(two_piece.run(Settings()))[0]
    base_owners = list(base.segments)
    s.joint_overrides = {key: JointOverride(count=2)}
    j = dovetails(two_piece.run(s))[0]
    assert len(j.segments) == 2
    s.joint_overrides = {key: JointOverride(flip=True)}
    j = dovetails(two_piece.run(s))[0]
    assert [g.owner for g in j.segments] == [base.a + base.b - g.owner for g in base_owners]


def test_clearance_gap(two_piece):
    def vols(cl):
        r = two_piece.run(Settings(clearance=cl))       # the pipeline reuses its result objects
        p = {x.name: x for x in r.plates}
        return ({n: volume(p[n].jointed) for n in ("Bottom L", "Bottom R")},
                volume(common(p["Bottom L"].jointed, p["Bottom R"].jointed)))
    v0, _ = vols(0)
    v1, overlap = vols(0.2)
    assert sum(v0.values()) - sum(v1.values()) > 1      # the sockets grow by the clearance
    assert overlap < 1e-3


def test_cnc_reach(table):
    r = table.run(Settings(cnc_above=5))
    for p in r.parts:
        assert not getattr(p, "uncut", []), p.name
