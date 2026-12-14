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
    assert w.panel.tabs.tabText(w.panel.tabs.currentIndex()).startswith("CNC")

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
    assert [n[:22] for n in sorted(os.listdir(out))] == ["parts_laser_3mm_sheet1", "parts_laser_6mm_sheet1"]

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


def _sheet_rects(view):
    return sum(type(i).__name__ == "QGraphicsRectItem" for i in view.scene().items())


def test_clicking_a_sheet_keeps_its_background(window, mixed):
    """PySide deleted the sheet item under the mouse after itemAt() (regression)."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    w = window
    w.settings.cnc_above = 4                   # two sheets: laser 3 mm, CNC 6 mm
    w.open_file(mixed)
    w.settings.materials["6"] = "cnc"
    w._queue_run()
    wait(w)
    w.resize(1200, 800)
    w.show()
    w.center.setCurrentIndex(1)
    w.sheets.fit()
    assert _sheet_rects(w.sheets) == 2
    vp = w.sheets.viewport()
    for x in range(20, vp.width(), 60):
        for y in range(20, vp.height(), 60):
            for t in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
                QApplication.sendEvent(vp, QMouseEvent(
                    t, QPointF(x, y), QPointF(x, y), Qt.LeftButton,
                    Qt.LeftButton if t == QEvent.MouseButtonPress else Qt.NoButton, Qt.NoModifier))
    QApplication.processEvents()
    assert _sheet_rects(w.sheets) == 2


def test_sheets_tab(window, mixed):
    w = window
    w.open_file(mixed)
    w.settings.materials["6"] = "cnc"
    w._queue_run()
    wait(w)
    t = w.sheets_table
    names = [w.left.tabText(i) for i in range(w.left.count())]
    assert names[:4] == ["Materials", "Parts", "Joints", "Sheets"]
    rows = [[t.item(r, c).text() for c in range(t.columnCount())] for r in range(t.rowCount())]
    assert [r[1:3] for r in rows] == [["Laser", "3 mm"], ["CNC", "6 mm"]]
    assert rows[1][3] == "2500 × 1250"
    used = [int(r[5].rstrip(" %")) for r in rows]
    assert 0 < used[1] < used[0] < 100
    t.selectRow(1)
    assert w.center.currentIndex() == 1
    assert w.panel.tabs.tabText(0) == "Laser · 3 mm" and w.panel.tabs.tabText(1) == "CNC · 6 mm"


def test_kerf_is_a_checkbox(window):
    from PySide6.QtWidgets import QCheckBox
    w = window
    box = w.panel.widgets["laser.kerf_in"]
    assert isinstance(box, QCheckBox) and not box.isChecked()
    assert not w.panel.widgets["laser.kerf"].isEnabled()
    box.setChecked(True)
    w.panel.apply(w.settings)
    assert w.settings.laser.kerf_in == "tabsmith"
    assert w.panel.widgets["laser.kerf"].isEnabled()
    w.settings.laser.kerf_in = "lightburn"
    w.panel.load(w.settings)
    assert not box.isChecked()


def test_relief_and_colour_settings(window):
    from tabsmith.app.settingspanel import ColorButton
    w = window
    combo = w.panel.widgets["cnc.relief"]
    assert combo.currentData() == "dogbone"
    combo.setCurrentIndex(combo.findData("tbone"))
    w.panel.widgets["cnc.relief_corners"].setCurrentIndex(w.panel.widgets["cnc.relief_corners"].findData("all"))
    btn = w.panel.widgets["cnc.inside_color"]
    assert isinstance(btn, ColorButton) and btn.value() == "#ff8000"
    btn.setValue("#00ffff")
    w.panel.widgets["laser.sheet_info"].setChecked(True)
    w.panel.apply(w.settings)
    assert (w.settings.cnc.relief, w.settings.cnc.relief_corners) == ("tbone", "all")
    assert w.settings.cnc.inside_color == "#00ffff" and w.settings.laser.sheet_info
    assert "laser.file_per_sheet" not in w.panel.widgets


def test_screw_hole_settings(window):
    w = window
    box = w.panel.widgets["cnc.screws"]
    assert not box.isChecked() and not w.panel.widgets["cnc.screw_diameter"].isEnabled()
    box.setChecked(True)
    assert w.panel.widgets["cnc.screw_diameter"].isEnabled() and w.panel.widgets["cnc.drill_color"].isEnabled()
    w.panel.widgets["cnc.screw_diameter"].setValue(5)
    w.panel.widgets["cnc.inside_layer"].setChecked(False)
    assert not w.panel.widgets["cnc.inside_color"].isEnabled()
    w.panel.apply(w.settings)
    assert w.settings.cnc.screws and w.settings.cnc.screw_diameter == 5 and not w.settings.cnc.inside_layer
    assert w.panel.widgets["cnc.pocket_color"].value() == "#00a0c0"


def test_toolbar_cannot_be_hidden(window):
    from PySide6.QtWidgets import QToolBar
    w = window
    tb = w.findChild(QToolBar, "main")
    assert w.createPopupMenu() is None
    assert not tb.toggleViewAction().isVisible()
    assert w.btn_export.toolButtonStyle().name == "ToolButtonTextOnly"


def test_dark_mode_switch(window, mixed):
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QApplication
    from tabsmith.app import theme
    w = window
    app = QApplication.instance()
    old = app.palette()
    w.open_file(mixed)
    wait(w)
    try:
        light = theme.secondary_text()
        dark = QPalette()
        for role, c in ((QPalette.Window, "#2b2b2d"), (QPalette.WindowText, "#f0f0f0"),
                        (QPalette.Base, "#1e1e1e"), (QPalette.Text, "#f0f0f0")):
            dark.setColor(role, QColor(c))
        app.setPalette(dark)
        w._theme_changed()
        sec = QColor(theme.secondary_text())
        assert sec.name() != light and sec.lightness() > 128    # readable on dark grey
        assert sec.name() in app.styleSheet()
        assert w.sheets._dark is True
    finally:
        app.setPalette(old)
        w._theme_changed()


def test_window_layout_is_remembered(window, tmp_path):
    w = window
    w.resize(640, 480)                  # the offscreen test screen is 800 x 600
    w.close()
    from tabsmith.app.mainwindow import MainWindow
    w2 = MainWindow()
    try:
        assert (w2.width(), w2.height()) == (640, 480)
    finally:
        w2.thread.quit()
        w2.thread.wait(3000)


def test_open_example_and_export_step(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from tabsmith import examples
    monkeypatch.setattr(examples, "default_target", lambda: str(tmp_path / "Examples"))
    w = window
    menu = next(a.menu() for a in w.menuBar().actions()[0].menu().actions()
                if a.menu() and a.text() == "Open Example")
    assert [a.text() for a in menu.actions()] == [e.title for e in examples.EXAMPLES]
    e = next(e for e in examples.EXAMPLES if e.stem == "cabinet")
    w.open_example(e)
    wait(w)
    assert w.project_path == str(tmp_path / "Examples" / "cabinet" / "cabinet.tabsmith")
    assert w.settings.cnc.t_joints == "dado"
    assert any(j["kind"] == "dado" for j in w.payload["joints"])
    got = []
    w.worker.exported.connect(lambda files, err: got.append((files, err)))
    w.act_export_step.trigger()
    end = time.time() + 60
    while not got and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.02)
    files, err = got[0]
    assert err == "" and files[0].endswith("cabinet_cut_assembled.step")
    assert all(os.path.exists(f) for f in files) and len(files) == 1 + len(w.payload["sheets"])
