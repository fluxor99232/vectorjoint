"""Tabsmith project files (.tabsmith): format, paths, CLI and the app's save/open."""
import json
import os
import shutil
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tabsmith.project import Project, is_project_path  # noqa: E402
from tabsmith.settings import JointOverride, PartOverride, Settings  # noqa: E402
from tabsmith.stepio import write_step  # noqa: E402
from tests import models  # noqa: E402


@pytest.fixture
def design(tmp_path):
    """A folder with one STEP file in it."""
    d = tmp_path / "designs"
    d.mkdir()
    step = str(d / "box.step")
    write_step(models.butt_box(), step)
    return d, step


def _settings():
    s = Settings.from_dict({"laser": {"sheet_width": 600, "kerf_in": "tabsmith", "kerf_table": "3: 0.12"},
                            "materials": {"3": "cnc"}})
    s.joint_overrides["Left | Front"] = JointOverride(kind="tabs", count=5, flip=True)
    s.part_overrides["Bottom"] = PartOverride(include=False, quantity=2)
    return s


def test_round_trip(design):
    d, step = design
    path = str(d / "box.tabsmith")
    Project(step=step, settings=_settings(), output=str(d / "out" / "box_cut")).save(path)
    p = Project.load(path)
    assert p.step == step
    assert p.output == str(d / "out" / "box_cut")
    assert p.settings == _settings()
    raw = json.load(open(path))
    assert raw["format"] == "tabsmith-project"
    assert raw["step"] == "box.step"            # stored relative
    assert raw["output"] == os.path.join("out", "box_cut")


def test_default_output_is_next_to_the_step(design):
    d, step = design
    path = str(d / "box.tabsmith")
    Project(step=step).save(path)
    p = Project.load(path)
    assert p.output == ""
    assert p.out_base() == os.path.splitext(step)[0] + "_cut"


def test_moving_the_folder_keeps_the_link(design, tmp_path):
    d, step = design
    Project(step=step, settings=_settings()).save(str(d / "box.tabsmith"))
    moved = tmp_path / "elsewhere"
    shutil.move(str(d), str(moved))
    p = Project.load(str(moved / "box.tabsmith"))
    assert p.step == str(moved / "box.step")
    assert os.path.exists(p.step)


def test_moving_only_the_project_falls_back_to_the_absolute_path(design, tmp_path):
    d, step = design
    Project(step=step).save(str(d / "box.tabsmith"))
    other = tmp_path / "projects" / "deeper"
    other.mkdir(parents=True)
    shutil.move(str(d / "box.tabsmith"), str(other / "box.tabsmith"))
    assert Project.load(str(other / "box.tabsmith")).step == step


def test_missing_step_is_reported_not_raised(design):
    d, step = design
    Project(step=step).save(str(d / "box.tabsmith"))
    os.remove(step)
    p = Project.load(str(d / "box.tabsmith"))
    assert not os.path.exists(p.step)


@pytest.mark.parametrize("content", ["not json", '{"step": "x.step"}', '{"format": "tabsmith-project", "version": 99}'])
def test_bad_files_raise_ioerror(tmp_path, content):
    path = tmp_path / "bad.tabsmith"
    path.write_text(content)
    with pytest.raises(IOError):
        Project.load(str(path))


def test_is_project_path():
    assert is_project_path("a/b.tabsmith")
    assert is_project_path("B.TABSMITH")
    assert not is_project_path("b.tabsmith.json")
    assert not is_project_path("b.step")


def test_cli_runs_a_project(design, capsys):
    from tabsmith.cli import main
    d, step = design
    s = Settings()
    s.laser.output_format = "dxf"
    Project(step=step, settings=s, output=str(d / "cuts" / "mybox")).save(str(d / "box.tabsmith"))
    os.makedirs(d / "cuts")
    assert main([str(d / "box.tabsmith"), "-q"]) == 0
    assert [f for f in os.listdir(d / "cuts")] and \
        all(f.startswith("mybox_laser_3mm_sheet1of1_") and f.endswith(".dxf") for f in os.listdir(d / "cuts"))
    assert not [f for f in os.listdir(d) if f.startswith("box_cut")]
    # command line options still win
    assert main([str(d / "box.tabsmith"), "-q", "-f", "svg", "-o", str(d / "x")]) == 0
    assert [f for f in os.listdir(d) if f.startswith("x_laser_") and f.endswith(".svg")]


def test_cli_reports_a_missing_project(tmp_path, capsys):
    from tabsmith.cli import main
    assert main([str(tmp_path / "nope.tabsmith")]) == 2


# ---------------------------------------------------------------- the app

@pytest.fixture
def window(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox
    QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, str(tmp_path / "qs"))
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path / "qs"))
    app = QApplication.instance() or QApplication([])
    from tabsmith.app.mainwindow import MainWindow
    w = MainWindow()
    asked = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: asked.append(self.text()) or QMessageBox.Discard)
    w.asked = asked
    yield w
    w.thread.quit()
    w.thread.wait(5000)
    w.deleteLater()
    app.processEvents()


def test_app_save_and_open_project(window, design, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    d, step = design
    w = window
    w.open_file(step)
    assert w.project_path is None and w.path == step
    w.settings.laser.sheet_width = 321
    w._settings_edited()                       # plain STEP: goes to the sidecar, no unsaved marker
    assert os.path.exists(os.path.splitext(step)[0] + ".tabsmith.json")
    assert not w.isWindowModified()

    proj = str(d / "variant")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (proj, ""))
    assert w.save_project()                    # no project yet: asks where, adds the extension
    assert w.project_path == proj + ".tabsmith"
    assert "variant" in w.windowTitle()
    assert Project.load(w.project_path).settings.laser.sheet_width == 321

    # edits in a project mark it as unsaved and don't touch the sidecar
    sidecar_before = open(os.path.splitext(step)[0] + ".tabsmith.json").read()
    w.settings.laser.sheet_width = 500
    w._settings_edited()
    assert w.isWindowModified()
    assert open(os.path.splitext(step)[0] + ".tabsmith.json").read() == sidecar_before
    assert w.save_project()
    assert not w.isWindowModified()
    assert Project.load(w.project_path).settings.laser.sheet_width == 500

    # unsaved changes are offered for saving before opening something else
    w.settings.laser.sheet_width = 111
    w._settings_edited()
    w.open_file(step)
    assert w.asked and "variant.tabsmith" in w.asked[-1]
    assert w.project_path is None
    assert w.settings.laser.sheet_width == 321       # sidecar settings again (the edit was discarded)

    # reopening the project restores its settings
    w.open_file(proj + ".tabsmith")
    assert w.project_path == proj + ".tabsmith" and w.path == step
    assert w.settings.laser.sheet_width == 500
    assert not w.isWindowModified()
