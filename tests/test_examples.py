"""The examples in File ▸ Open Example: every one is there, installs as a
project with its settings, and processes."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vectorjoint import examples  # noqa: E402
from vectorjoint.pipeline import Pipeline  # noqa: E402
from vectorjoint.project import Project  # noqa: E402
from vectorjoint.settings import Settings  # noqa: E402


def test_every_example_is_shipped():
    assert [e.stem for e in examples.available()] == [e.stem for e in examples.EXAMPLES]


def test_install_keeps_an_existing_copy(tmp_path):
    e = examples.EXAMPLES[0]
    path = examples.install(e, str(tmp_path))
    with open(path) as f:
        d = json.load(f)
    assert d["step"] == f"{e.stem}.step" and "step_absolute" not in d
    d["settings"]["min_fingers"] = 7                  # the user changed it
    with open(path, "w") as f:
        json.dump(d, f)
    assert examples.install(e, str(tmp_path)) == path
    assert Project.from_dict(json.load(open(path)), path).settings.min_fingers == 7


@pytest.mark.parametrize("e", examples.EXAMPLES, ids=lambda e: e.stem)
def test_examples_open_with_their_settings(tmp_path, e):
    base = Settings()
    base.laser.sheet_width = 999                       # the user's defaults are the base
    path = examples.install(e, str(tmp_path), base)
    with open(path) as f:
        prj = Project.from_dict(json.load(f), path)
    assert os.path.exists(prj.step)
    assert prj.settings.laser.sheet_width == 999
    pl = Pipeline()
    pl.load(prj.step)
    res = pl.run(prj.settings)
    assert res.parts
    kinds = {j.kind for j in res.joints}
    if e.stem == "cabinet":
        assert "dado" in kinds and prj.settings.cnc.relief == "tbone"
    if e.stem == "dividers_raised":
        assert {j.split_style for j in res.joints if j.kind == "split"} == {"shared"}
    if e.stem in ("two_piece_box", "table_top"):
        assert "dovetail" in kinds
