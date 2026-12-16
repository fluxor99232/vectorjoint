"""The app (offscreen): Materials tab, Settings… (preferences), export destination."""
import json
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vectorjoint.settings import Settings, sidecar_path  # noqa: E402
from vectorjoint.stepio import write_step  # noqa: E402
from tests import models  # noqa: E402


@pytest.fixture
def window(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox
    QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, str(tmp_path / "qs"))
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path / "qs"))
    app = QApplication.instance() or QApplication([])
    from vectorjoint.app.mainwindow import MainWindow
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
    from vectorjoint.app import mainwindow
    w = window
    w.open_file(mixed)
    wait(w)

    class FakeDialog:
        def __init__(self, defaults, parent=None, ask_replace=True):
            from PySide6.QtWidgets import QCheckBox
            self.s = defaults
            self.ask_replace = QCheckBox()
            self.ask_replace.setChecked(ask_replace)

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
    # shown at the top of Run Export's menu
    assert w.btn_export_menu.menu() is not None
    assert "next to the model" in w.act_out_where.text()
    assert not w.act_out_reset.isEnabled()

    out = tmp_path / "laser files"
    out.mkdir()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(out / "parts.svg"), ""))
    w.choose_output()
    assert w._out_base() == str(out / "parts")
    assert "parts" in w.act_out_where.text() and w.act_out_reset.isEnabled()

    # Run Export (and Auto-Export, which calls the same) writes there
    w.run_export()
    assert [n[:22] for n in sorted(os.listdir(out))] == ["parts_laser_3mm_sheet1", "parts_laser_6mm_sheet1"]

    # kept per STEP file
    w.open_file(mixed)
    assert w._out_base() == str(out / "parts")
    w.reset_output()
    assert w._out_base() == os.path.splitext(mixed)[0] + "_cut"


def test_export_destination_in_a_project(window, mixed, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    from vectorjoint.project import Project
    w = window
    w.open_file(mixed)
    proj = str(tmp_path / "p.vectorjoint")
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
    w.show_view("sheets")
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
    assert w.view == "sheets" and w.sheets.isVisibleTo(w) and not w.v3.isVisibleTo(w)
    assert [w.panel.tabs.tabText(i) for i in range(3)] == ["General", "Laser", "CNC"]
    assert "3 mm" in w.panel.hints["Laser"].text() and "6 mm" in w.panel.hints["CNC"].text()


def test_kerf_is_a_checkbox(window):
    from PySide6.QtWidgets import QCheckBox
    w = window
    box = w.panel.widgets["laser.kerf_in"]
    assert isinstance(box, QCheckBox) and not box.isChecked()
    assert not w.panel.widgets["laser.kerf"].isEnabled()
    box.setChecked(True)
    w.panel.apply(w.settings)
    assert w.settings.laser.kerf_in == "vectorjoint"
    assert w.panel.widgets["laser.kerf"].isEnabled()
    w.settings.laser.kerf_in = "software"
    w.panel.load(w.settings)
    assert not box.isChecked()


def test_relief_and_colour_settings(window):
    from vectorjoint.app.settingspanel import ColorButton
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
    from vectorjoint.app import theme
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
    from vectorjoint.app.mainwindow import MainWindow
    w2 = MainWindow()
    try:
        assert (w2.width(), w2.height()) == (640, 480)
    finally:
        w2.thread.quit()
        w2.thread.wait(3000)


def test_open_example_and_export_step(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from vectorjoint import examples
    monkeypatch.setattr(examples, "default_target", lambda: str(tmp_path / "Examples"))
    w = window
    menu = next(a.menu() for a in w.menuBar().actions()[0].menu().actions()
                if a.menu() and a.text() == "Open Example")
    assert [a.text() for a in menu.actions()] == [e.title for e in examples.EXAMPLES]
    e = next(e for e in examples.EXAMPLES if e.stem == "cabinet")
    w.open_example(e)
    wait(w)
    assert w.project_path == str(tmp_path / "Examples" / "cabinet" / "cabinet.vectorjoint")
    assert w.settings.cnc.t_joints == "dado"
    assert any(j["kind"] == "dado" for j in w.payload["joints"])
    got = []
    w.worker.exported.connect(lambda files, err: got.append((files, err)))
    w.act_cut_files.trigger()                 # off
    w.act_assembled.trigger()                 # on
    w.act_sheet_models.trigger()              # on
    assert (w.settings.export_cut_files, w.settings.export_assembled, w.settings.export_sheet_models) == \
        (False, True, True)
    assert w.isWindowModified()               # kept in the project
    w.act_export.trigger()
    end = time.time() + 60
    while not w._last_export and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.02)
    files, err = got[0]
    assert err == "" and files[0].endswith("cabinet_cut_assembled.step")
    assert all(os.path.exists(f) for f in files) and len(files) == 1 + len(w.payload["sheets"])
    assert w._last_export == files and "Exported" in w.status_label.text()


def test_threshold_in_the_general_tab(window, mixed):
    """Cut on CNC above sits in General ▸ Reading the model, and stays app-wide."""
    w = window
    w.open_file(mixed)
    wait(w)
    box = w.panel.widgets["cnc_above"]
    assert w.panel.sections["General/Reading the model"].form.indexOf(box) >= 0
    box.setValue(4)
    wait(w)
    assert materials(w) == {"3 mm": "Auto · Laser", "6 mm": "Auto · CNC"}
    assert w._default_settings().cnc_above == 4


def test_sections_fold_and_line_up(window):
    from vectorjoint.app.settingspanel import FIELD_WIDTH, LABEL_WIDTH
    w = window
    sec = w.panel.sections["CNC/Colours"]
    assert not sec.is_open() and w.panel.sections["General/Joints"].is_open()
    sec.set_open(True)
    from vectorjoint.app.mainwindow import MainWindow
    w2 = MainWindow()                  # remembered
    try:
        assert w2.panel.sections["CNC/Colours"].is_open()
    finally:
        w2.thread.quit()
        w2.thread.wait(3000)
    from PySide6.QtWidgets import QCheckBox, QFormLayout
    for sec in w.panel.sections.values():
        for r in range(sec.form.rowCount()):
            lab = sec.form.itemAt(r, QFormLayout.LabelRole).widget()
            assert lab.minimumWidth() == lab.maximumWidth() == LABEL_WIDTH
            f = sec.form.itemAt(r, QFormLayout.FieldRole).widget()
            assert isinstance(f, QCheckBox) or f.minimumWidth() == f.maximumWidth() == FIELD_WIDTH


def test_issue_levels_and_swatches(window, tmp_path):
    from PySide6.QtCore import Qt
    from vectorjoint import issues
    assert issues.level("Bottom | Divider: plates meet at 45°: cut square, so the slots are wider") == "note"
    assert issues.level("'A' and 'B' overlap (2.0 mm³ near 1, 2, 3): they won't fit") == "error"
    assert issues.level("Side: 2 inside corners in slots narrower than the 6 mm tool got no relief") == "warning"
    assert issues.level("'Top' is only partly overlapped (1.00 of 3 mm)") == "warning"
    w = window
    p = str(tmp_path / "slant.step")
    write_step(models.slant_rest(), p)
    w.open_file(p)
    wait(w)
    # the angled joint's note is listed, but isn't counted as an issue
    title = w.left.tabText(w.left.indexOf(w.issues))
    texts = [w.issues.item(i).text() for i in range(w.issues.count())]
    assert any("cut square" in t for t in texts) and title == "Issues", (title, texts)
    assert texts[0] == "No issues found."
    # every part and joint shows its colour
    assert all(not w.parts_table.item(r, 1).icon().isNull() for r in range(w.parts_table.rowCount()))
    assert all(not w.joints_table.item(r, 0).icon().isNull() for r in range(w.joints_table.rowCount()))
    assert not any(w.joints_table.item(r, 0).text().startswith("⚠") for r in range(w.joints_table.rowCount()))


def test_toolbar_buttons_and_toggles(window):
    from PySide6.QtWidgets import QCheckBox, QToolBar, QToolButton
    w = window
    tb = w.findChild(QToolBar, "main")
    # check boxes switch something on or off ...
    toggles = [c.text() for c in tb.findChildren(QCheckBox)]
    assert toggles == ["Watch File", "Auto-Export"]
    # ... buttons run an action
    buttons = {b.text(): b.property("role") for b in tb.findChildren(QToolButton) if b.defaultAction()}
    assert buttons == {"Load Model": "action", "Run Export": "action"}     # Qt drops the "…"
    assert w.btn_export_menu.menu() is not None
    # Auto-Export runs when Watch File reloads the model: off without it
    w.act_watch.setChecked(False)
    assert not w.cb_autoexport.isEnabled()
    w.act_watch.setChecked(True)
    assert w.cb_autoexport.isEnabled()
    # the toolbar check box and the menu item are the same switch
    w.cb_watch.click()
    assert not w.act_watch.isChecked()
    w.act_watch.trigger()
    assert w.cb_watch.isChecked()


def test_file_menu_opens_projects_and_loads_models(window, mixed, tmp_path, monkeypatch):
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QFileDialog
    w = window
    file_menu = w.menuBar().actions()[0].menu()
    names = [a.text() for a in file_menu.actions() if a.text()]
    assert names[:6] == ["New Project", "Open Project…", "Open Recent Project", "Load Model…", "Load Recent Model",
                         "Open Example"]
    assert w.act_open_project.shortcut() == QKeySequence(QKeySequence.Open)
    assert w.act_load_model.shortcut() == QKeySequence("Ctrl+Shift+O")
    assert not w.recent_models_menu.isEnabled() and not w.recent_projects_menu.isEnabled()

    w.load_model(mixed)
    wait(w)
    proj = str(tmp_path / "p.vectorjoint")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (proj, ""))
    w.save_project_as()
    assert [a.text() for a in w.recent_models_menu.actions()] == ["mixed_box.step"]
    assert [a.text() for a in w.recent_projects_menu.actions()] == ["p.vectorjoint"]


def _click(role):
    """QMessageBox.exec that clicks the button with this role (for dialogs with custom buttons)."""
    def ex(box):
        for b in box.buttons():
            if box.buttonRole(b) == role:
                b.click()
                break
        return 0
    return ex


def _files(folder):
    return {f: os.path.getmtime(os.path.join(folder, f)) for f in os.listdir(folder)}


def test_run_export_asks_before_replacing(window, mixed, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    w = window
    w.load_model(mixed)
    wait(w)
    out = tmp_path / "out"
    out.mkdir()
    w._set_out_base(str(out / "box"))
    assert w.settings.replace_files and "Replaces" in w.act_out_replace.text()
    w.run_export()                              # nothing there yet: no question
    first = _files(out)
    assert len(first) == 2
    time.sleep(0.05)

    asked = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: asked.append(self.text()) or 0)
    w.run_export()                              # cancelled: nothing touched
    assert asked and "Replace 2 files" in asked[-1]
    assert _files(out) == first

    monkeypatch.setattr(QMessageBox, "exec", _click(QMessageBox.DestructiveRole))
    w.run_export()
    assert set(_files(out)) == set(first) and _files(out) != first
    assert "replaced 2 existing" in w.status_label.text()

    # Auto-Export doesn't ask (it was confirmed when it was switched on)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: asked.append("auto") or 0)
    n = len(asked)
    w.run_export(auto=True)
    assert len(asked) == n and "Auto-exported" in w.status_label.text()


def test_without_replace_a_new_set_is_written(window, mixed, tmp_path):
    w = window
    w.load_model(mixed)
    wait(w)
    out = tmp_path / "out"
    out.mkdir()
    w._set_out_base(str(out / "box"))
    w.act_replace.trigger()                     # off
    assert not w.settings.replace_files and "_v2" in w.act_out_replace.text()
    assert json.load(open(sidecar_path(mixed)))["replace_files"] is False
    w.run_export()
    first = _files(out)
    time.sleep(0.05)
    w.run_export()
    w.run_export(auto=True)
    now = _files(out)
    assert {f: now[f] for f in first} == first                  # never touched
    assert sorted({f.split("_laser")[0] for f in now}) == ["box", "box_v2", "box_v3"]


def test_switching_on_auto_export_with_replace_asks(window, mixed, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    w = window
    w.load_model(mixed)
    wait(w)
    asked = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: asked.append(self.text()) or 0)
    w.cb_autoexport.click()                     # cancelled
    assert asked and "without asking" in asked[-1]
    assert not w.act_autoexport.isChecked() and not w.cb_autoexport.isChecked()

    monkeypatch.setattr(QMessageBox, "exec", _click(QMessageBox.DestructiveRole))
    w.cb_autoexport.click()
    assert w.act_autoexport.isChecked()
    assert "replaces" in w.act_autoexport.toolTip()

    # turning Replace Existing Files back on while Auto-Export is on asks again
    w.act_replace.trigger()                     # off: no question
    monkeypatch.setattr(QMessageBox, "exec", lambda self: asked.append(self.text()) or 0)
    n = len(asked)
    w.act_replace.trigger()                     # on: asked, cancelled
    assert len(asked) == n + 1 and not w.settings.replace_files and not w.act_replace.isChecked()


def test_export_as(window, mixed, tmp_path, monkeypatch):
    from vectorjoint.app import exportdialog
    w = window
    w.load_model(mixed)
    wait(w)
    out = tmp_path / "elsewhere"
    out.mkdir()

    def fake_exec(dlg):
        assert dlg.formats["laser"].isVisibleTo(dlg)        # the design has laser parts only
        assert not dlg.formats["cnc"].isVisibleTo(dlg)
        dlg._set_base(str(out / "parts.svg"))
        dlg.formats["laser"].setCurrentIndex(dlg.formats["laser"].findData("dxf"))
        dlg.assembled.setChecked(True)
        return True
    monkeypatch.setattr(exportdialog.ExportDialog, "exec", fake_exec)
    got = []
    w.worker.exported.connect(lambda files, err: got.append(files))
    w.export_as()
    end = time.time() + 60
    while not w._last_export and time.time() < end:
        from PySide6.QtWidgets import QApplication
        QApplication.processEvents()
        time.sleep(0.02)
    # the choices became the design's export settings
    assert w._out_base() == str(out / "parts")
    assert w.settings.laser.output_format == "dxf" and w.settings.export_assembled
    assert w.panel.widgets["laser.output_format"].currentData() == "dxf"
    names = sorted(os.listdir(out))
    assert "parts_assembled.step" in names
    assert [n.rsplit(".", 1)[1] for n in names if "_laser_" in n] == ["dxf", "dxf"]


def test_view_tabs_and_split(window, mixed):
    from PySide6.QtCore import Qt
    w = window
    w.open_file(mixed)
    wait(w)
    w.resize(1400, 900)
    w.show()
    tabs = [w.view_tabs.tabText(i) for i in range(w.view_tabs.count())]
    assert tabs == ["3D", "Sheets", "3D and Sheets"]
    assert w.view == "3d" and not w.sheets.isVisibleTo(w) and not w.split_combo.isVisibleTo(w)
    w.view_tabs.setCurrentIndex(2)
    assert w.view == "both" and w.act_both.isChecked()
    assert w.v3.isVisibleTo(w) and w.sheets.isVisibleTo(w) and w.split_combo.isVisibleTo(w)
    assert w.views.orientation() == Qt.Horizontal
    w.act_stacked.trigger()
    assert w.views.orientation() == Qt.Vertical and w.split_combo.currentData() == "stacked"
    # selecting a sheet keeps both views
    w.sheets_table.selectRow(0)
    assert w.view == "both"
    w.act_2d.trigger()
    assert w.view_tabs.currentIndex() == 1 and not w.v3.isVisibleTo(w)
    # remembered
    from vectorjoint.app.mainwindow import MainWindow
    w2 = MainWindow()
    try:
        assert w2.view == "sheets" and w2.views.orientation() == Qt.Vertical
    finally:
        w2.thread.quit()
        w2.thread.wait(3000)


def test_new_project_and_choose_destination(window, mixed, tmp_path, monkeypatch):
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QFileDialog
    w = window
    names = [a.text() for a in w.menuBar().actions()[0].menu().actions() if a.text()]
    assert names[0] == "New Project" and "Close" not in names
    assert w.act_new.shortcut() == QKeySequence(QKeySequence.New)
    w.open_file(mixed)
    wait(w)
    menu = [a.text() for a in w.btn_export_menu.menu().actions()]
    assert "Choose Destination…" in menu and "Export Next to the Model" in menu
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(tmp_path / "out" / "x"), ""))
    w.act_out_choose.trigger()
    assert w._out_base() == str(tmp_path / "out" / "x")
    w.act_new.trigger()
    assert w.path is None and w.center.currentWidget() is w.welcome


def test_3d_view_centres_on_a_new_model(window, mixed, tmp_path):
    import numpy as np
    w = window
    w.open_file(mixed)
    wait(w)
    w.viewer._pan(200, 0)                       # the user moved the view
    moved = w.viewer.target.copy()
    w.reload()                                  # the same model again: the view stays
    w.payload = None
    wait(w)
    assert np.allclose(w.viewer.target, moved)
    other = str(tmp_path / "egg.step")
    write_step(models.egg_crate(), other)
    w.load_model(other)                         # another model: it orbits around its own centre
    w.payload = None
    wait(w)
    assert np.allclose(w.viewer.target, w.viewer.center)
    assert not np.allclose(w.viewer.target, moved)


def test_3d_view_fits_a_narrow_pane(window, mixed):
    """3D and Sheets side by side make the 3D pane narrow: fit steps back to show the model across."""
    w = window
    w.open_file(mixed)
    wait(w)
    v = w.viewer
    v.resize(600, 300)
    v.fit()
    wide = v.dist
    v.resize(300, 600)
    v.fit()
    assert v.dist == pytest.approx(wide * 2)
