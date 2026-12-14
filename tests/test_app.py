"""The app (offscreen): Materials tab, Settings… (preferences), export destination."""
import json
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tabsmith.settings import Settings, sidecar_path  # noqa: E402
from tabsmith.stepio import write_step  # noqa: E402
from tests import models  # noqa: E402


@pytest.fixture
def window(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox
    QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, str(tmp_path / "qs"))
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path / "qs"))
    app = QApplication.instance() or QApplication([])
    from tabsmith.app.mainwindow import MainWindow
    w = MainWindow()
    w.qs.clear()
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.Discard)
    yield w
    w.thread.quit()
    w.thread.wait(5000)
    w.deleteLater()
    app.processEvents()


@pytest.fixture
def mixed(tmp_path):
    p = str(tmp_path / "mixed_box.step")
    write_step(models.mixed_box(), p)       # 6 mm walls, 3 mm bottom and top
    return p


def wait(w, timeout=120):
    """Run the event loop until the pipeline has finished."""
    from PySide6.QtWidgets import QApplication
    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if w.payload is not None and not w._busy and not w._run_timer.isActive():
            return w.payload
        time.sleep(0.02)
    raise TimeoutError


def materials(w):
    t = w.materials_table
    return {t.item(r, 0).text(): t.cellWidget(r, 1).currentText() for r in range(t.rowCount())}


def test_materials_tab(window, mixed):
    w = window
    w.open_file(mixed)
    wait(w)
    assert w.left.tabText(0) == "Materials"
    assert materials(w) == {"3 mm": "Auto · Laser", "6 mm": "Auto · Laser"}
    assert {sh.process for sh in w.payload["sheets"]} == {"laser"}

    # choose CNC for 6 mm: it gets CNC sheets, and the choice is kept with the design
    row = [r for r in range(2) if w.materials_table.item(r, 0).text() == "6 mm"][0]
    combo = w.materials_table.cellWidget(row, 1)
    combo.setCurrentIndex(combo.findData("cnc"))
    wait(w)
    assert {(sh.process, sh.thickness) for sh in w.payload["sheets"]} == {("laser", 3.0), ("cnc", 6.0)}
    assert materials(w)["6 mm"] == "CNC"
    assert json.load(open(sidecar_path(mixed)))["materials"] == {"6": "cnc"}
    assert w.panel.tabs.tabText(w.panel.tabs.currentIndex()) == "CNC"

    # back to Auto
    combo = w.materials_table.cellWidget(row, 1)
    combo.setCurrentIndex(combo.findData("auto"))
    wait(w)
    assert w.settings.materials == {}


def test_threshold_is_app_wide(window, mixed, monkeypatch):
    from tabsmith.app import mainwindow
    w = window
    w.open_file(mixed)
    wait(w)

    class FakeDialog:
        def __init__(self, defaults, parent=None):
            self.s = defaults

        def exec(self):
            return True

        def result_settings(self):
            self.s.cnc_above = 4
            self.s.cnc.sheet_width = 1220
            return self.s
    monkeypatch.setattr(mainwindow, "PreferencesDialog", FakeDialog)
    w.show_preferences()
    wait(w)
    assert materials(w) == {"3 mm": "Auto · Laser", "6 mm": "Auto · CNC"}
    # the open design keeps its own sheet sizes; new defaults are for new designs
    assert w.settings.cnc.sheet_width == 2500
    assert w._default_settings().cnc.sheet_width == 1220

    # designs opened later use the threshold too, even with an older saved one
    s = Settings.load(sidecar_path(mixed))
    s.cnc_above = 20
    s.save(sidecar_path(mixed))
    w.open_file(mixed)
    wait(w)
    assert materials(w)["6 mm"] == "Auto · CNC"


def test_new_designs_use_the_defaults(window, mixed):
    w = window
    d = Settings()
    d.laser.sheet_width = 600
    d.cnc.tool_diameter = 3
    w._store_defaults(d)
    w.open_file(mixed)
    assert w.settings.laser.sheet_width == 600 and w.settings.cnc.tool_diameter == 3
    # an older sidecar (before laser/CNC) gets the CNC defaults, and its own laser settings
    json.dump({"sheet_width": 500, "kerf": 0.2}, open(sidecar_path(mixed), "w"))
    w.open_file(mixed)
    assert w.settings.laser.sheet_width == 500 and w.settings.laser.kerf == 0.2
    assert w.settings.cnc.tool_diameter == 3


def test_export_destination(window, mixed, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    w = window
    w.open_file(mixed)
    wait(w)
    assert "next to the STEP file" in w.panel.out_label.text()
    assert not w.panel.btn_out_reset.isEnabled()

    out = tmp_path / "laser files"
    out.mkdir()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(out / "parts.svg"), ""))
    w.choose_output()
    assert w._out_base() == str(out / "parts")
    assert "parts" in w.panel.out_label.text() and w.panel.btn_out_reset.isEnabled()

    # Export (and Auto-Export, which calls the same) writes there
    w.export_quick()
    assert sorted(os.listdir(out)) == ["parts_3mm.svg", "parts_6mm.svg"]

    # kept per STEP file
    w.open_file(mixed)
    assert w._out_base() == str(out / "parts")
    w.reset_output()
    assert w._out_base() == os.path.splitext(mixed)[0] + "_cut"


def test_export_destination_in_a_project(window, mixed, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    from tabsmith.project import Project
    w = window
    w.open_file(mixed)
    proj = str(tmp_path / "p.tabsmith")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (proj, ""))
    w.save_project_as()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(tmp_path / "x" / "cut.dxf"), ""))
    w.choose_output()
    assert w.isWindowModified()
    w.save_project()
    assert Project.load(proj).output == str(tmp_path / "x" / "cut")
