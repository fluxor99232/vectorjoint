"""Split joint styles. Where one part passes right through another, the smaller
one is cut in two halves. "alternate": the halves take turns, every other slot
holds a full-length tab of one half. "shared": every slot holds a tab of each
half, each reaching to the middle of the crossed part."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vectorjoint.occ import common, fuse_many, solids, volume  # noqa: E402
from vectorjoint.pipeline import Pipeline  # noqa: E402
from vectorjoint.settings import JointOverride, Settings  # noqa: E402
from vectorjoint.stepio import write_step  # noqa: E402
from tests import models  # noqa: E402


@pytest.fixture(scope="module")
def pipelines(tmp_path_factory):
    d = tmp_path_factory.mktemp("split")
    out = {}
    # crossing plates (the engine cuts the divider in two) and halves modelled
    # separately (the no-overlap style)
    for name in ("dividers_raised", "dividers_butt_raised"):
        p = str(d / f"{name}.step")
        write_step(models.MODELS[name](), p)
        pl = Pipeline()
        pl.load(p)
        out[name] = pl
    return out


def check_valid(res, lost=0.0):
    for i, a in enumerate(res.plates):
        for b in res.plates[i + 1:]:
            assert volume(common(a.jointed, b.jointed)) < 1e-2, (a.name, b.name)
    union = volume(fuse_many([p.extended for p in res.plates]))
    total = sum(volume(p.jointed) for p in res.plates)
    assert total <= union + 1e-3 * union
    assert union - total == pytest.approx(lost, abs=1e-3 * union)
    for p in res.plates:
        assert len([x for x in solids(p.shape) if volume(x) > 1e-3]) == 1, p.name


def shared_tabs(res):
    """(joint, its tab segments, the two halves, the crossed plate) per split joint."""
    out = []
    for jt in res.joints:
        if jt.kind != "split":
            continue
        if jt.partner >= 0:
            halves, Q = [res.plates[jt.a], res.plates[jt.partner]], res.plates[jt.b]
        else:
            P = jt.split
            Q = res.plates[jt.b if P == jt.a else jt.a]
            halves = [p for p in res.plates if p.index == P or p.split_from == P]
        tabs = [sg for sg in jt.segments if sg.shared]
        out.append((jt, tabs, halves, Q))
    return out


@pytest.mark.parametrize("name", ["dividers_raised", "dividers_butt_raised"])
def test_shared_slots(pipelines, name):
    pl = pipelines[name]
    alt = pl.run(Settings(split_style="alternate"))
    n_alt = {j.key: len(j.segments) for j in alt.joints if j.kind == "split"}
    assert all(j.split_style == "alternate" for j in alt.joints if j.kind == "split")
    s = Settings()
    s.split_style = "shared"
    res = pl.run(s)
    check_valid(res)
    assert sorted(j.key for j in res.joints if j.kind == "split") == sorted(n_alt)
    for jt, tabs, halves, Q in shared_tabs(res):
        assert jt.split_style == "shared"
        n = len(jt.segments)
        assert n % 2 == 1 and n >= 3 and len(tabs) == n // 2
        # every slot gets a tab of each half, half as long (to the crossed plate's middle)
        t_half = min(h.thickness for h in halves)
        full = sum(sg.s1 - sg.s0 for sg in tabs) * t_half * Q.thickness
        inside = [volume(common(h.jointed, common(Q.extended, jt.region))) for h in halves]
        assert inside[0] == pytest.approx(full / 2, rel=1e-3), jt.key
        assert inside[1] == pytest.approx(full / 2, rel=1e-3), jt.key


def test_shared_slots_leave_half_the_clearance_between_tabs(pipelines):
    pl = pipelines["dividers_raised"]
    s = Settings()
    s.split_style = "shared"
    s.clearance = 0.2
    res = pl.run(s)
    for jt, tabs, halves, Q in shared_tabs(res):
        t_half = min(h.thickness for h in halves)
        # each tab is 0.2 shorter along the joint (the slot is cl/2 wider each side) and
        # each half stops 0.05 short of the middle (0.1 mm gap)
        length = sum(sg.s1 - sg.s0 - 0.2 for sg in tabs)
        inside = sum(volume(common(h.jointed, common(Q.extended, jt.region))) for h in halves)
        assert inside == pytest.approx(length * t_half * (Q.thickness - 0.1), rel=2e-3), jt.key


def test_automatic_style_shares_slots_when_tabs_are_few(pipelines):
    # alternating tabs come in 4k+1 segments: with 5, each half would hang on one tab
    res = pipelines["dividers_butt_raised"].run(Settings())
    styles = {(len(j.segments), j.split_style) for j in res.joints if j.kind == "split"}
    assert (5, "alternate") not in styles
    assert any(st == "shared" for _, st in styles)
    assert all(st == "shared" or n >= 9 for n, st in styles)
    assert any(st == "alternate" and n >= 9 for n, st in styles)
    check_valid(res)
    # an explicit choice is kept
    res = pipelines["dividers_butt_raised"].run(Settings(split_style="alternate"))
    assert {j.split_style for j in res.joints if j.kind == "split"} == {"alternate"}


def test_split_style_per_joint(pipelines):
    pl = pipelines["dividers_raised"]
    res = pl.run(Settings(split_style="alternate"))
    key = next(j.key for j in res.joints if j.kind == "split")
    s = Settings(split_style="alternate")
    s.joint_overrides = {key: JointOverride(kind="split_shared")}
    res = pl.run(s)
    styles = {j.key: j.split_style for j in res.joints if j.kind == "split"}
    assert styles[key] == "shared"
    assert [k for k, v in styles.items() if v == "shared"] == [key]
    check_valid(res)
