"""Cut files: one per sheet, descriptive names, layers, colours, sheet info."""
import os
import re
import sys
import xml.dom.minidom

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vectorjoint.export import (assembled_path, export_all, planned_files, replaced_files, sheet_numbers,  # noqa: E402
                             versioned_base)
from vectorjoint.pipeline import Pipeline  # noqa: E402
from vectorjoint.settings import Settings  # noqa: E402
from vectorjoint.stepio import write_step  # noqa: E402
from tests import models  # noqa: E402


@pytest.fixture(scope="module")
def mixed(tmp_path_factory):
    p = str(tmp_path_factory.mktemp("mixed") / "mixed_box.step")
    write_step(models.mixed_box(), p)
    pl = Pipeline()
    pl.load(p)
    return pl


def _settings():
    s = Settings(cnc_above=4)                          # 3 mm laser, 6 mm CNC
    s.laser.sheet_width, s.laser.sheet_height = 300, 250   # several laser sheets
    s.laser.output_format = "both"
    return s


def test_one_file_per_sheet_with_descriptive_names(mixed, tmp_path):
    s = _settings()
    s.laser.kerf_in, s.laser.kerf_table = "vectorjoint", "3: 0.12"
    res = mixed.run(s)
    files = export_all(res.sheets, str(tmp_path / "box_cut"), s)
    laser = [sh for sh in res.sheets if sh.process == "laser"]
    assert len(laser) > 1
    assert len(files) == 2 * len(laser) + 1
    names = sorted(os.path.basename(f) for f in files)
    for k, sh in enumerate(laser, 1):
        stem = (f"box_cut_laser_3mm_sheet{k}of{len(laser)}_{sh.width:.0f}x{sh.height:.0f}mm_"
                f"{len(sh.parts)}part{'s' if len(sh.parts) != 1 else ''}_kerf0.12mm")
        assert stem + ".svg" in names and stem + ".dxf" in names
    cnc = [n for n in names if "_cnc_" in n]
    assert len(cnc) == 1 and re.fullmatch(r"box_cut_cnc_6mm_sheet1of1_2500x1250mm_\d+parts?_tool6mm\.dxf", cnc[0])
    for f in files:
        if f.endswith(".svg"):
            xml.dom.minidom.parse(f)


def test_old_exports_are_replaced(mixed, tmp_path):
    s = _settings()
    res = mixed.run(s)
    first = set(export_all(res.sheets, str(tmp_path / "box"), s))
    keep = [tmp_path / "box.svg", tmp_path / "box_notes.txt", tmp_path / "other_laser_3mm_sheet1of1_1x1mm_1part.svg"]
    for k in keep:
        k.write_text("mine")
    s.laser.sheet_width, s.laser.sheet_height = 750, 460      # fewer sheets now
    res = mixed.run(s)
    second = set(export_all(res.sheets, str(tmp_path / "box"), s))
    on_disk = {str(tmp_path / f) for f in os.listdir(tmp_path)}
    assert second <= on_disk
    assert not ((first - second) & on_disk)                   # stale sheets are gone
    assert all(k.exists() for k in keep)                      # other files are untouched


def test_cut_files_leave_step_files_alone(mixed, tmp_path):
    s = _settings()
    res = mixed.run(s)
    base = str(tmp_path / "box")
    steps = [p[:-4] + ".step" for p in export_all(res.sheets, base, s)] + [assembled_path(base)]
    for p in steps:
        open(p, "w").write("model")
    export_all(res.sheets, base, s)
    assert all(os.path.exists(p) for p in steps)


def test_versions_and_what_an_export_replaces(mixed, tmp_path):
    s = _settings()
    res = mixed.run(s)
    base = str(tmp_path / "box")
    assert versioned_base(base) == base
    plan = planned_files(res.sheets, base, s, cut_files=True, assembled=True)
    assert replaced_files(res.sheets, base, s, True, True) == ([], [])
    written = export_all(res.sheets, base, s)
    assert set(written) <= set(plan) and plan[-1] == assembled_path(base)
    assert versioned_base(base) == base + "_v2"
    stale = tmp_path / "box_laser_3mm_sheet9of9_1x1mm_1part.svg"
    stale.write_text("old")
    overwritten, deleted = replaced_files(res.sheets, base, s, True, False)
    assert sorted(overwritten) == sorted(written) and deleted == [str(stale)]
    # only the kinds of files an export writes count
    assert replaced_files(res.sheets, base, s, False, True) == ([], [])
    export_all(res.sheets, base + "_v2", s)
    assert versioned_base(base) == base + "_v3"


def test_layers_and_colours(mixed, tmp_path):
    import ezdxf
    s = _settings()
    s.laser.cut_color = "#123456"
    s.cnc.cut_color, s.cnc.inside_color, s.cnc.engrave_color = "#00ff00", "#ff00ff", "#0000ff"
    s.cnc.labels = True
    s.cnc.draw_sheet_outline = True
    s.cnc.output_format = "both"
    res = mixed.run(s)
    files = export_all(res.sheets, str(tmp_path / "c"), s)
    cnc_dxf = [f for f in files if "_cnc_" in f and f.endswith(".dxf")][0]
    doc = ezdxf.readfile(cnc_dxf)
    layers = {ly.dxf.name: ly.rgb for ly in doc.layers}
    assert layers["CUT_OUTSIDE"] == (0, 255, 0) and layers["CUT_INSIDE"] == (255, 0, 255)
    assert layers["ENGRAVE"] == (0, 0, 255) and "SHEET" in layers
    used = {e.dxf.layer for e in doc.modelspace()}
    assert {"CUT_OUTSIDE", "ENGRAVE", "SHEET"} <= used
    laser_svg = open([f for f in files if "_laser_" in f and f.endswith(".svg")][0]).read()
    assert 'id="CUT" fill="none" stroke="#123456"' in laser_svg
    cnc_svg = open([f for f in files if "_cnc_" in f and f.endswith(".svg")][0]).read()
    assert 'id="CUT_OUTSIDE" fill="none" stroke="#00ff00"' in cnc_svg


def test_inside_cuts_are_holes(tmp_path):
    """A slot through the middle of a plate is an inside cut on the CNC."""
    s = Settings(cnc_above=1)
    p = str(tmp_path / "shelf.step")
    write_step(models.shelf(), p)                 # 6 mm, tabs through slots
    pl = Pipeline()
    pl.load(p)
    res = pl.run(s)
    from vectorjoint.export import _cut_layers
    inside = sum(len(loops) for sh in res.sheets for name, _, loops in _cut_layers(sh, s.cnc) if name == "CUT_INSIDE")
    holes = sum(len(p.loops) - p.outer_count for sh in res.sheets for p in sh.parts)
    assert inside == holes > 0


def test_sheet_info_layer(mixed, tmp_path):
    import ezdxf
    s = _settings()
    s.laser.sheet_info = True
    s.cnc.sheet_info = False
    res = mixed.run(s)
    files = export_all(res.sheets, str(tmp_path / "i"), s)
    nums = sheet_numbers(res.sheets)
    sh = [x for x in res.sheets if x.process == "laser"][0]
    n, total = nums[sh.index]
    svg = open([f for f in files if f"sheet{n}of{total}" in f and "_laser_" in f and f.endswith(".svg")][0], encoding="utf-8").read()
    assert f"Laser · 3 mm · sheet {n} of {total} · 300 × 250 mm" in svg and 'id="INFO"' in svg
    dxf = [f for f in files if "_laser_" in f and f.endswith(".dxf")][0]
    texts = [e for e in ezdxf.readfile(dxf).modelspace() if e.dxftype() == "TEXT"]
    assert texts and texts[0].dxf.layer == "INFO" and texts[0].dxf.insert[1] > sh.height   # above the sheet
    cnc = [f for f in files if "_cnc_" in f][0]
    assert not [e for e in ezdxf.readfile(cnc).modelspace() if e.dxftype() == "TEXT"]


def test_an_old_file_that_cant_be_deleted_stops_the_export(tmp_path, monkeypatch):
    """On Windows a file open in another program can't be deleted: the export stops with a
    clear message instead of leaving a stale sheet behind."""
    from vectorjoint import export
    old = tmp_path / "box_cut_laser_3mm_sheet2of2_750x460mm_3parts.svg"
    old.write_text("<svg/>")
    real_remove = os.remove

    def remove(p):
        if os.path.basename(p) == old.name:
            raise PermissionError(13, "in use")
        real_remove(p)
    monkeypatch.setattr(export.os, "remove", remove)
    with pytest.raises(IOError, match="couldn't be deleted.*" + re.escape(old.name)):
        export.remove_old_files([str(old), str(tmp_path / "gone.svg")])


def test_part_names_without_a_window(tmp_path):
    """The command line (no window, no QApplication) still outlines part names: on Windows
    Qt's 'offscreen' platform finds no fonts, so text.py uses the system's own."""
    import subprocess
    env = {k: v for k, v in os.environ.items() if k not in ("QT_QPA_PLATFORM", "QT_QPA_FONTDIR")}
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = subprocess.run([sys.executable, "-c", "from vectorjoint.text import text_polylines; "
                          "print(len(text_polylines('Bottom', 5, 0, 0)))"],
                         cwd=root, env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert int(out.stdout.strip().splitlines()[-1]) >= 6        # B o t t o m: at least one loop each
