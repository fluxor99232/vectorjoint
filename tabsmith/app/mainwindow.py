"""Main window."""
from __future__ import annotations

import os
import subprocess
import sys

from PySide6.QtCore import QEvent, QFileSystemWatcher, QSettings, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QIcon, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QFrame,
                               QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem, QMainWindow,
                               QMessageBox, QProgressBar, QPushButton, QSlider, QSplitter, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QTabWidget, QToolBar, QToolButton,
                               QVBoxLayout, QWidget)

from .. import __version__, examples
from ..export import export_all
from ..project import EXTENSION as PROJECT_EXT, Project, is_project_path
from ..settings import PROCESS_NAMES, JointOverride, PartOverride, Settings, sidecar_path
from . import theme
from .preferences import PreferencesDialog
from .settingspanel import SettingsPanel
from .sheetview import SheetView
from .viewer3d import Viewer3D
from .worker import Worker

STEP_FILTER = "STEP files (*.step *.stp *.STEP *.STP)"
PROJECT_FILTER = f"Tabsmith projects (*{PROJECT_EXT})"
OPEN_FILTER = f"Projects and STEP files (*{PROJECT_EXT} *.step *.stp *.STEP *.STP);;{PROJECT_FILTER};;{STEP_FILTER}"
OPENABLE = (PROJECT_EXT, ".step", ".stp")
KIND_ITEMS = [("auto", "Auto"), ("fingers", "Fingers"), ("tabs", "Tabs"), ("dado", "Dado"),
              ("halving", "Halving"), ("split", "Split · alternating"),
              ("split_shared", "Split · shared slots"), ("dovetail", "Dovetail keys"), ("butt", "Butt"),
              ("none", "Leave as is")]
KIND_NAMES = dict(KIND_ITEMS)

HELP_TEXT = """
<h3>How to model for Tabsmith</h3>
<ul>
<li>Every part is a flat plate of one material thickness. Different thicknesses are fine:
each gets its own sheets.</li>
<li>Where two plates meet, either let one <b>stop at the face</b> of the other (butt joint,
the natural way in Shapr3D) or let them <b>overlap</b> at the corner. Both work.</li>
<li>Plates that cross each other become <b>cross-halving</b> joints. A plate whose edge sits in the middle
of another becomes <b>tabs through slots</b>. Edge-to-edge corners become <b>finger joints</b>.
Corners where three plates meet are handled automatically.</li>
<li>If a plate passes <b>right through</b> another so that no halving slot could open to an edge
(a raised bottom through the dividers), the smaller plate is <b>split</b> into two halves whose tabs
alternate through slots in the bigger one. Choose <i>Flip</i> on that joint to split the other plate instead.
If you model the halves yourself, they get the same alternating tabs.</li>
<li>Bodies you rename in Shapr3D keep their names; unnamed ones ("Body 01") are named from
their position (Bottom, Back, Left, Shelf, Divider...). Names become the engraved labels and
keep your per-joint settings across re-exports.</li>
<li>Each material thickness is cut on the <b>laser</b> or the <b>CNC router</b>: see the
<b>Materials</b> tab. Thicker materials go to the CNC by default (Tabsmith ▸ Settings…).</li>
<li>Export as STEP into a folder and keep <b>Watch</b> on: Tabsmith reloads (and can re-export)
whenever the file changes.</li>
</ul>
<h3>Mouse and trackpad</h3>
<p>3D: drag to orbit, right-drag or shift-drag to pan, scroll or pinch to zoom; on a trackpad
two-finger scroll orbits and shift + scroll pans. Double-click fits the view. Click a part to select it.</p>
"""


class MainWindow(QMainWindow):
    requestLoad = Signal(str)
    requestRun = Signal(object)
    requestStep = Signal(str, object)   # base path, settings dict

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Tabsmith")
        self.setUnifiedTitleAndToolBarOnMac(True)
        self.resize(1440, 900)
        self.qs = QSettings("Tabsmith", "Tabsmith")
        self.path: str | None = None            # the STEP file being shown
        self.project_path: str | None = None    # the .tabsmith project, if one is open
        self.project_output = ""                # the project's output base ("" = next to the STEP)
        self._last_export = None
        self.settings = self._default_settings()
        self.payload = None
        self._busy = False
        self._pending = False
        self._export_after_run = False
        self._selected_joint = None

        # worker thread
        self.thread = QThread(self)
        self.worker = Worker()
        self.worker.moveToThread(self.thread)
        self.requestLoad.connect(self.worker.load)
        self.requestRun.connect(self.worker.run)
        self.worker.loaded.connect(self._on_loaded)
        self.worker.done.connect(self._on_done)
        self.worker.failed.connect(self._on_failed)
        self.worker.progress.connect(self._on_progress)
        self.requestStep.connect(self.worker.export_step)
        self.worker.exported.connect(self._on_step_exported)
        self.thread.start()

        self.watcher = QFileSystemWatcher(self)
        self.watcher.fileChanged.connect(self._on_file_changed)
        self.watcher.directoryChanged.connect(self._on_file_changed)
        self._reload_timer = QTimer(self, singleShot=True, interval=800, timeout=self._reload_if_stable)
        self._last_sig = None
        self._run_timer = QTimer(self, singleShot=True, interval=250, timeout=self._start_run)

        self._build_actions()
        self._build_ui()
        self._build_menus()
        self.setAcceptDrops(True)
        self._update_enabled()
        self._restore_layout()
        theme.apply()
        hints = QApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):   # Qt 6.5+
            hints.colorSchemeChanged.connect(lambda *_: self._theme_changed())

    # ------------------------------------------------------------------ setup
    def _default_settings(self) -> Settings:
        """The user's defaults for new designs (Tabsmith ▸ Settings…)."""
        raw = self.qs.value("defaults")
        if raw:
            try:
                import json
                s = Settings.from_dict(json.loads(raw))
                s.joint_overrides, s.part_overrides, s.materials = {}, {}, {}
                return s
            except Exception:
                pass
        return Settings()

    def _cnc_above(self) -> float:
        """App-wide: materials thicker than this are pre-selected for the CNC router."""
        return self._default_settings().cnc_above

    def _build_actions(self):
        st = self.style()
        A = lambda text, slot, key=None, icon=None: self._action(text, slot, key, icon)
        self.act_open = A("Open…", self.open_dialog, QKeySequence.Open, "document-open")
        self.act_save = A("Save Project", self.save_project, QKeySequence.Save)
        self.act_save.setToolTip("Save the settings and overrides of this design as a Tabsmith project")
        self.act_save_as = A("Save Project As…", self.save_project_as, QKeySequence("Ctrl+Shift+S"))
        self.act_reload = A("Reload", self.reload, QKeySequence("Ctrl+R"), "view-refresh")
        self.act_export = A("Export", self.export_quick, QKeySequence("Ctrl+E"), "document-save")
        self.act_export_as = A("Export As…", self.export_as, QKeySequence("Ctrl+Shift+E"))
        self.act_export_step = A("Export 3D (STEP)", self.export_step)
        self.act_export_step.setToolTip("The finished parts as STEP files, next to the cut files: the "
                                        "assembled model, and one file per sheet with the parts laid out")
        self.act_reveal = A("Show in Finder" if sys.platform == "darwin" else "Show Folder", self.reveal)
        self.act_watch = A("Watch File", None)
        self.act_watch.setCheckable(True)
        self.act_watch.setChecked(self.qs.value("watch", True, type=bool))
        self.act_watch.setToolTip("Reload automatically when the STEP file changes")
        self.act_watch.toggled.connect(self._watch_toggled)
        self.act_autoexport = A("Auto-Export", None)
        self.act_autoexport.setCheckable(True)
        self.act_autoexport.setChecked(self.qs.value("autoexport", False, type=bool))
        self.act_autoexport.setToolTip("Write the cut files again every time the STEP file changes")
        self.act_autoexport.toggled.connect(lambda v: self.qs.setValue("autoexport", v))
        self.act_defaults = A("Use Settings as Default for New Files", self.save_defaults)
        self.act_prefs = A("Settings…", self.show_preferences, QKeySequence.Preferences)
        self.act_prefs.setMenuRole(QAction.PreferencesRole)   # Tabsmith ▸ Settings… on macOS
        self.act_reset = A("Reset Joint Overrides", self.reset_overrides)
        self.act_help = A("How to Model…", self.show_help, QKeySequence.HelpContents)
        self.act_fit = A("Fit View", lambda: (self.viewer.fit(), self.sheets.fit()), QKeySequence("Ctrl+0"))

        self.view_group = QActionGroup(self)
        self.act_3d = A("3D", lambda: self.center.setCurrentIndex(0), QKeySequence("Ctrl+1"))
        self.act_2d = A("Sheets", lambda: self.center.setCurrentIndex(1), QKeySequence("Ctrl+2"))
        for a in (self.act_3d, self.act_2d):
            a.setCheckable(True)
            self.view_group.addAction(a)
        self.act_3d.setChecked(True)

    def _action(self, text, slot, key=None, icon=None):
        a = QAction(text, self)
        if icon:
            a.setIcon(QIcon.fromTheme(icon))
        if key:
            a.setShortcut(key)
        if slot:
            a.triggered.connect(slot)
        return a

    def _build_ui(self):
        tb = QToolBar("Main", self)
        tb.setObjectName("main")       # styled in theme.py (macOS draws checked buttons grey on grey)
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.toggleViewAction().setVisible(False)   # the only toolbar: it can't be hidden
        tb.setContextMenuPolicy(Qt.PreventContextMenu)
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)
        tb.setIconSize(QSize(18, 18))
        self.addToolBar(tb)
        tb.addAction(self.act_open)
        tb.addAction(self.act_reload)
        tb.addAction(self.act_watch)
        tb.addSeparator()
        tb.addAction(self.act_3d)
        tb.addAction(self.act_2d)
        spacer = QWidget()
        spacer.setSizePolicy(spacer.sizePolicy().horizontalPolicy().Expanding, spacer.sizePolicy().verticalPolicy())
        tb.addWidget(spacer)
        tb.addAction(self.act_autoexport)
        self.btn_export = QToolButton()
        self.btn_export.setDefaultAction(self.act_export)
        self.btn_export.setObjectName("export")
        self.btn_export.setToolButtonStyle(Qt.ToolButtonTextOnly)   # not the icon on macOS
        tb.addWidget(self.btn_export)

        # left: parts / joints / issues
        self.left = QTabWidget()
        self.left.setDocumentMode(True)
        self.parts_table = self._table(["", "Part", "Thick.", "Size (mm)", "Qty", "Priority"])
        self.parts_table.itemChanged.connect(self._part_item_changed)
        self.parts_table.itemSelectionChanged.connect(self._part_selected)
        self.joints_table = self._table(["Joint", "Type", "Count", "Flip", "Length"])
        self.joints_table.setToolTip("Select a joint to highlight it in 3D. Change its type, segment "
                                     "count or direction here; changes are kept for this design.")
        self.joints_table.itemChanged.connect(self._joint_item_changed)
        self.joints_table.itemSelectionChanged.connect(self._joint_selected)
        self.materials_table = self._table(["Thickness", "Machine", "Parts", "Sheets"])
        self.materials_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.materials_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.materials_table.setToolTip("Every sheet thickness in the design, and which machine cuts it. "
                                        "Auto follows the threshold in Tabsmith ▸ Settings.")
        self.materials_table.itemSelectionChanged.connect(self._material_selected)
        self.sheets_table = self._table(["Sheet", "Machine", "Material", "Size (mm)", "Parts", "Used"])
        self.sheets_table.setToolTip("Select a sheet to show it in the Sheets view.")
        self.sheets_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.sheets_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.sheets_table.itemSelectionChanged.connect(self._sheet_selected)
        self.issues = QListWidget()
        self.issues.setWordWrap(True)
        self.issues.setAlternatingRowColors(True)
        self.left.addTab(self.materials_table, "Materials")
        self.left.addTab(self.parts_table, "Parts")
        self.left.addTab(self.joints_table, "Joints")
        self.left.addTab(self.sheets_table, "Sheets")
        self.left.addTab(self.issues, "Issues")

        # centre: 3D / sheets / welcome
        self.viewer = Viewer3D()
        self.viewer.partClicked.connect(self._select_part)
        self.sheets = SheetView()
        self.sheets.partClicked.connect(self._select_part)

        v3 = QWidget()
        l3 = QVBoxLayout(v3)
        l3.setContentsMargins(0, 0, 0, 0)
        l3.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(10, 6, 10, 6)
        for name, label in (("iso", "Iso"), ("front", "Front"), ("top", "Top"), ("right", "Right")):
            b = QPushButton(label)
            b.setFlat(True)
            b.clicked.connect(lambda _=False, n=name: self.viewer.set_view(n))
            bar.addWidget(b)
        bar.addStretch(1)
        self.chk_names = QCheckBox("Names")
        self.chk_names.setChecked(True)
        self.chk_names.toggled.connect(lambda v: (setattr(self.viewer, "show_labels", v), self.viewer.update()))
        bar.addWidget(self.chk_names)
        bar.addSpacing(12)
        bar.addWidget(QLabel("Explode"))
        self.explode = QSlider(Qt.Horizontal)
        self.explode.setRange(0, 100)
        self.explode.setFixedWidth(160)
        self.explode.valueChanged.connect(lambda v: self.viewer.set_explode(v / 100))
        bar.addWidget(self.explode)
        barw = QWidget()
        barw.setLayout(bar)
        l3.addWidget(barw)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Plain)
        line.setStyleSheet("color: palette(midlight);")
        l3.addWidget(line)
        l3.addWidget(self.viewer, 1)

        self.center = QStackedWidget()
        self.center.addWidget(v3)
        self.center.addWidget(self.sheets)
        self.welcome = self._welcome()
        self.center.addWidget(self.welcome)
        self.center.setCurrentWidget(self.welcome)
        self.center.currentChanged.connect(self._center_changed)

        self.panel = SettingsPanel()
        self.panel.load(self.settings)
        self.panel.changed.connect(self._settings_changed)
        self.panel.chooseOutput.connect(self.choose_output)
        self.panel.resetOutput.connect(self.reset_output)

        split = QSplitter(Qt.Horizontal)
        split.addWidget(self.left)
        split.addWidget(self.center)
        split.addWidget(self.panel)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setStretchFactor(2, 0)
        split.setSizes([420, 760, 330])
        split.setChildrenCollapsible(False)
        self.setCentralWidget(split)
        self.split = split

        sb = self.statusBar()
        self.progress = QProgressBar()
        self.progress.setFixedWidth(160)
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.hide()
        self.status_label = QLabel("")
        sb.addWidget(self.status_label, 1)
        sb.addPermanentWidget(self.progress)

    def _table(self, headers):
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.verticalHeader().hide()
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed |
                          QAbstractItemView.SelectedClicked)
        t.setAlternatingRowColors(True)
        t.setShowGrid(False)
        t.setWordWrap(False)
        h = t.horizontalHeader()
        h.setHighlightSections(False)
        h.setSectionResizeMode(QHeaderView.ResizeToContents)
        h.setStretchLastSection(False)
        h.setSectionResizeMode(1 if headers[0] == "" else 0, QHeaderView.Stretch)
        return t

    def _welcome(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addStretch(1)
        title = QLabel("Drop a STEP file or Tabsmith project here")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 22px; font-weight: 600;")
        sub = QLabel("Export your design from Shapr3D as STEP. Tabsmith finds the plates, adds finger joints, "
                     "tabs and cross-halvings, and lays everything out flat for the laser cutter "
                     "or CNC router.")
        sub.setWordWrap(True)
        sub.setAlignment(Qt.AlignCenter)
        sub.setMaximumWidth(520)
        sub.setProperty("role", "secondary")
        row = QHBoxLayout()
        row.addStretch(1)
        b1 = QPushButton("Open…")
        b1.setDefault(True)
        b1.clicked.connect(self.open_dialog)
        b2 = QPushButton("How to Model")
        b2.clicked.connect(self.show_help)
        row.addWidget(b1)
        row.addWidget(b2)
        row.addStretch(1)
        lay.addWidget(title)
        lay.addSpacing(6)
        hl = QHBoxLayout()
        hl.addStretch(1)
        hl.addWidget(sub)
        hl.addStretch(1)
        lay.addLayout(hl)
        lay.addSpacing(16)
        lay.addLayout(row)
        lay.addStretch(2)
        return w

    def _build_menus(self):
        mb = self.menuBar()
        m = mb.addMenu("&File")
        m.addAction(self.act_open)
        self.recent_menu = m.addMenu("Open Recent")
        self._refresh_recent()
        ex = m.addMenu("Open Example")
        ex.setToolTipsVisible(True)
        for e in examples.available():
            a = ex.addAction(e.title)
            a.setToolTip(e.about)
            a.triggered.connect(lambda _=False, e=e: self.open_example(e))
        ex.setEnabled(bool(ex.actions()))
        m.addSeparator()
        m.addAction(self.act_save)
        m.addAction(self.act_save_as)
        m.addSeparator()
        m.addAction(self.act_reload)
        m.addAction(self.act_watch)
        m.addSeparator()
        m.addAction(self.act_export)
        m.addAction(self.act_export_as)
        m.addAction(self.act_export_step)
        m.addAction(self.act_autoexport)
        m.addAction(self.act_reveal)
        m = mb.addMenu("&Edit")
        m.addAction(self.act_reset)
        m.addAction(self.act_defaults)
        m.addSeparator()
        m.addAction(self.act_prefs)
        m = mb.addMenu("&View")
        m.addAction(self.act_3d)
        m.addAction(self.act_2d)
        m.addAction(self.act_fit)
        m = mb.addMenu("&Help")
        m.addAction(self.act_help)
        about = QAction("About Tabsmith", self)
        about.setMenuRole(QAction.AboutRole)
        about.triggered.connect(lambda: QMessageBox.about(
            self, "Tabsmith", f"<b>Tabsmith {__version__}</b><p>Finger joints and flat layouts for laser "
                              "cutting, from STEP files.</p><p>Geometry by Open CASCADE.</p>"))
        m.addAction(about)

    # ------------------------------------------------------------------ files

    def open_example(self, example):
        """Copy an example into ~/Documents/Tabsmith Examples (kept if it's already there) and open it."""
        try:
            path = examples.install(example, base=self._default_settings())
        except OSError as e:
            QMessageBox.warning(self, "Tabsmith", f"Couldn't copy the example:\n{e}")
            return
        self.open_file(path)
    def open_dialog(self):
        start = os.path.dirname(self.project_path or self.path) if self.path else \
            self.qs.value("lastdir", os.path.expanduser("~"))
        p, _ = QFileDialog.getOpenFileName(self, "Open", start, OPEN_FILTER)
        if p:
            self.open_file(p)

    def open_file(self, path):
        """Open a STEP file or a Tabsmith project."""
        path = os.path.abspath(path)
        if not os.path.exists(path):
            QMessageBox.warning(self, "Tabsmith", f"File not found:\n{path}")
            return
        if not self._maybe_save():
            return
        if is_project_path(path):
            self._open_project(path)
            return
        self.project_path = None
        self.project_output = ""
        self._open_step(path, None)

    def _open_project(self, path):
        try:
            project = Project.load(path, self._default_settings())
        except IOError as e:
            QMessageBox.warning(self, "Tabsmith", str(e))
            return
        relinked = False
        if not os.path.exists(project.step):
            box = QMessageBox(QMessageBox.Warning, "Tabsmith",
                              f"The STEP file of {os.path.basename(path)} was not found:", parent=self)
            box.setInformativeText(project.step)
            locate = box.addButton("Locate…", QMessageBox.AcceptRole)
            box.addButton(QMessageBox.Cancel)
            box.exec()
            if box.clickedButton() is not locate:
                return
            p, _ = QFileDialog.getOpenFileName(self, "Locate STEP File", os.path.dirname(path), STEP_FILTER)
            if not p:
                return
            project.step = os.path.abspath(p)
            relinked = True
        self.project_path = path
        self.project_output = project.output
        self._open_step(project.step, project.settings)
        self._add_recent(path)
        if relinked:
            self._mark_dirty()

    def _open_step(self, path, settings: Settings | None):
        """Show a STEP file, with ``settings`` (from a project) or else its sidecar."""
        if self.watcher.files():
            self.watcher.removePaths(self.watcher.files())
        if self.watcher.directories():
            self.watcher.removePaths(self.watcher.directories())
        self.path = path
        self.qs.setValue("lastdir", os.path.dirname(self.project_path or path))
        if not self.project_path:
            self._add_recent(path)
        sc = sidecar_path(path)
        if settings is not None:
            self.settings = settings
        elif os.path.exists(sc):
            try:
                self.settings = Settings.load(sc, self._default_settings())
            except Exception as e:
                self._status(f"Could not read {os.path.basename(sc)}: {e}")
                self.settings = self._default_settings()
        else:
            self.settings = self._default_settings()
        self.settings.cnc_above = self._cnc_above()
        self.panel.load(self.settings)
        self._set_clean()
        self._watch_toggled(self.act_watch.isChecked())
        self._last_sig = self._sig()
        self.payload = None
        self._last_export = None
        self._update_enabled()
        self._refresh_output()
        self._load()

    # ------------------------------------------------------------------ projects
    def _update_title(self):
        doc = self.project_path or self.path
        if not doc:
            self.setWindowTitle("Tabsmith")
            return
        self.setWindowFilePath(doc)
        name = os.path.basename(doc)
        if self.project_path:
            name = os.path.splitext(name)[0]
        # [*] shows the unsaved-changes marker
        self.setWindowTitle(f"{name}[*] — Tabsmith")

    def _set_clean(self):
        self.setWindowModified(False)
        self._update_title()

    def _mark_dirty(self):
        if self.project_path:
            self.setWindowModified(True)

    def _maybe_save(self) -> bool:
        """Offer to save an edited project. False if the user cancelled."""
        if not (self.project_path and self.isWindowModified()):
            return True
        box = QMessageBox(QMessageBox.Warning, "Tabsmith",
                          f"Save changes to {os.path.basename(self.project_path)}?", parent=self)
        box.setInformativeText("Your changes will be lost if you don't save them.")
        box.setStandardButtons(QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Save)
        r = box.exec()
        if r == QMessageBox.Save:
            return self.save_project()
        return r == QMessageBox.Discard

    def save_project(self) -> bool:
        if not self.path:
            return False
        if not self.project_path:
            return self.save_project_as()
        return self._write_project(self.project_path)

    def save_project_as(self) -> bool:
        if not self.path:
            return False
        if self.project_path:
            start = self.project_path
        else:
            start = os.path.splitext(self.path)[0] + PROJECT_EXT
        p, _ = QFileDialog.getSaveFileName(self, "Save Project", start, PROJECT_FILTER)
        if not p:
            return False
        if not is_project_path(p):
            p += PROJECT_EXT
        if not self.project_path:
            self.project_output = self.settings_out_base()
        if not self._write_project(os.path.abspath(p)):
            return False
        self._add_recent(self.project_path)
        self._refresh_output()
        return True

    def _write_project(self, path) -> bool:
        project = Project(step=self.path, settings=self.settings, output=self.project_output)
        try:
            project.save(path)
        except OSError as e:
            QMessageBox.warning(self, "Tabsmith", f"Could not save the project:\n{e}")
            return False
        self.project_path = path
        self.qs.setValue("lastdir", os.path.dirname(path))
        self._set_clean()
        self._status(f"Saved {os.path.basename(path)}")
        return True

    def _load(self):
        self._busy = True
        self._update_enabled()
        self.progress.show()
        self.requestLoad.emit(self.path)

    def reload(self):
        if self.path and os.path.exists(self.path):
            self._load()

    def _sig(self):
        try:
            st = os.stat(self.path)
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def _watch_toggled(self, on):
        self.qs.setValue("watch", on)
        if not self.path:
            return
        if on:
            self.watcher.addPath(self.path)
            self.watcher.addPath(os.path.dirname(self.path))  # survives "save by replace"
        else:
            if self.watcher.files():
                self.watcher.removePaths(self.watcher.files())
            if self.watcher.directories():
                self.watcher.removePaths(self.watcher.directories())

    def _on_file_changed(self, *_):
        if self.path and self.act_watch.isChecked():
            self._reload_timer.start()

    def _reload_if_stable(self):
        sig = self._sig()
        if sig is None:
            self._reload_timer.start()  # file being replaced
            return
        if sig == self._last_sig:
            return
        if self._busy:
            self._reload_timer.start()
            return
        # wait until the exporter has finished writing
        import time
        time.sleep(0.2)
        if self._sig() != sig:
            self._reload_timer.start()
            return
        self._last_sig = sig
        if self.path not in self.watcher.files():
            self.watcher.addPath(self.path)
        self._status("File changed — reloading")
        self._export_after_run = self.act_autoexport.isChecked()
        self._load()

    def _add_recent(self, path):
        rec = [p for p in (self.qs.value("recent", []) or []) if p != path]
        rec.insert(0, path)
        self.qs.setValue("recent", rec[:10])
        self._refresh_recent()

    def _refresh_recent(self):
        if not hasattr(self, "recent_menu"):
            return
        self.recent_menu.clear()
        rec = self.qs.value("recent", []) or []
        if isinstance(rec, str):
            rec = [rec]
        for p in rec:
            a = self.recent_menu.addAction(os.path.basename(p))
            a.setToolTip(p)
            a.triggered.connect(lambda _=False, p=p: self.open_file(p))
        self.recent_menu.setEnabled(bool(rec))

    # drag & drop
    def dragEnterEvent(self, e):
        if any(u.toLocalFile().lower().endswith(OPENABLE) for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            p = u.toLocalFile()
            if p.lower().endswith(OPENABLE):
                self.open_file(p)
                break

    # ------------------------------------------------------------------ running
    def _settings_changed(self):
        self.panel.apply(self.settings)
        self._settings_edited()
        self._queue_run()

    def _queue_run(self):
        if not self.path:
            return
        self._run_timer.start()

    def _start_run(self):
        if self._busy:
            self._pending = True
            return
        self._busy = True
        self._pending = False
        self.progress.show()
        self.requestRun.emit(self.settings.to_dict())

    def _on_loaded(self, path, n):
        self._busy = False
        self._status(f"Read {n} bodies from {os.path.basename(path)}")
        self._start_run()

    def _on_progress(self, msg, frac):
        self.progress.setValue(int(frac * 100))
        if msg:
            self._status(msg + "…")

    def _on_failed(self, msg):
        self._busy = False
        self._pending = False
        self.progress.hide()
        self._update_enabled()
        self._status("Failed")
        box = QMessageBox(QMessageBox.Warning, "Tabsmith", msg.split("\n\n")[0], parent=self)
        if "\n\n" in msg:
            box.setDetailedText(msg)
        box.exec()

    def _on_done(self, payload):
        self._busy = False
        self.payload = payload
        self.progress.hide()
        if self.center.currentWidget() is self.welcome:
            self.center.setCurrentIndex(0)
        self.viewer.set_parts(payload["meshes"])
        self.viewer.set_markers(payload.get("screws", []))
        self.sheets.set_sheets(payload["sheets"], self.settings)
        self._fill_materials()
        self._fill_parts()
        self._fill_joints()
        self._fill_sheets()
        self._fill_issues()
        self._label_machine_tabs()
        self._joint_selected()
        n_sh = len(payload["sheets"])
        kinds = {}
        for j in payload["joints"]:
            kinds[j["kind"]] = kinds.get(j["kind"], 0) + 1
        ksum = ", ".join(f"{v} {KIND_NAMES.get(k, k).lower()}" for k, v in sorted(kinds.items()))
        self._status(f"{len(payload['plates'])} parts · {len(payload['joints'])} joints"
                     f"{' (' + ksum + ')' if ksum else ''} · {n_sh} sheet{'s' if n_sh != 1 else ''}")
        self._update_enabled()
        if self._pending:
            self._start_run()
        elif self._export_after_run:
            self._export_after_run = False
            self.export_quick()

    def _update_enabled(self):
        has = self.payload is not None
        for a in (self.act_export, self.act_export_as, self.act_export_step, self.act_reveal, self.act_fit, self.act_reset):
            a.setEnabled(has)
        self.act_reload.setEnabled(bool(self.path))
        self.act_save.setEnabled(bool(self.path))
        self.act_save_as.setEnabled(bool(self.path))

    def _status(self, msg):
        self.status_label.setText(msg)

    # ------------------------------------------------------------------ tables
    def _fill_materials(self):
        t = self.materials_table
        t.setRowCount(0)
        for row, m in enumerate(self.payload.get("materials", [])):
            t.insertRow(row)
            th = QTableWidgetItem(f"{m['thickness']:g} mm")
            th.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            th.setData(Qt.UserRole, m["key"])
            th.setData(Qt.UserRole + 1, m["process"])
            th.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            t.setItem(row, 0, th)
            combo = QComboBox()
            combo.addItem(f"Auto \u00b7 {PROCESS_NAMES[m['auto_process']]}", "auto")
            combo.addItem("Laser", "laser")
            combo.addItem("CNC", "cnc")
            combo.setCurrentIndex(max(0, combo.findData(m["process"] if m["chosen"] else "auto")))
            combo.setToolTip(f"Auto: CNC for materials thicker than {self.settings.cnc_above:g} mm "
                             "(Tabsmith ▸ Settings)")
            combo.currentIndexChanged.connect(
                lambda _i, k=m["key"], c=combo: self._material_process(k, c.currentData()))
            t.setCellWidget(row, 1, combo)
            for col, v in ((2, m["parts"]), (3, m["sheets"])):
                it = QTableWidgetItem(str(v))
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                t.setItem(row, col, it)

    def _material_process(self, key, process):
        if process == "auto":
            self.settings.materials.pop(key, None)
        else:
            self.settings.materials[key] = process
        self._settings_edited()
        self._queue_run()
        self.panel.show_machine(self.settings.process_for(float(key)))

    def _material_selected(self):
        rows = self.materials_table.selectionModel().selectedRows()
        if rows:
            key = self.materials_table.item(rows[0].row(), 0).data(Qt.UserRole)
            self.panel.show_machine(self.settings.process_for(float(key)))

    def _fill_parts(self):
        t = self.parts_table
        t.blockSignals(True)
        t.setRowCount(0)
        prio = self.settings.corner_owner == "priority"
        t.setColumnHidden(5, not prio)
        for row, p in enumerate(self.payload["plates"]):
            t.insertRow(row)
            po = self.settings.part(p["name"])
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Checked if po.include else Qt.Unchecked)
            chk.setToolTip("Include in the cut files")
            t.setItem(row, 0, chk)
            name = QTableWidgetItem(p["name"])
            name.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            name.setData(Qt.UserRole, p["index"])
            if p["warnings"]:
                name.setText("⚠︎ " + p["name"])
                name.setToolTip("\n".join(p["warnings"]))
            t.setItem(row, 1, name)
            th = QTableWidgetItem(f"{p['thickness']:g}")
            th.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            th.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            t.setItem(row, 2, th)
            sz = p["size"]
            si = QTableWidgetItem(f"{sz[0]:.0f} × {sz[1]:.0f}" if sz else "–")
            si.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            si.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            t.setItem(row, 3, si)
            q = QTableWidgetItem()
            q.setData(Qt.EditRole, po.quantity)
            q.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            t.setItem(row, 4, q)
            pr = QTableWidgetItem()
            pr.setData(Qt.EditRole, po.priority)
            pr.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            t.setItem(row, 5, pr)
        t.blockSignals(False)
        self._sync_part_selection()

    def _part_item_changed(self, item):
        row = item.row()
        name = self.payload["plates"][row]["name"]
        po = self.settings.part_overrides.get(name) or PartOverride()
        if item.column() == 0:
            po.include = item.checkState() == Qt.Checked
        elif item.column() == 4:
            po.quantity = max(1, int(item.data(Qt.EditRole) or 1))
        elif item.column() == 5:
            po.priority = int(item.data(Qt.EditRole) or 0)
        else:
            return
        self.settings.part_overrides[name] = po
        self._settings_edited()
        self._queue_run()

    def _fill_joints(self):
        t = self.joints_table
        t.blockSignals(True)
        t.setRowCount(0)
        for row, j in enumerate(self.payload["joints"]):
            t.insertRow(row)
            ov = self.settings.joint(j["key"])
            name = QTableWidgetItem(f"{j['name_a']} ↔ {j['name_b']}" + (
                f"  {j['key'].split('#')[1]}" if "#" in j["key"] else ""))
            name.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            name.setData(Qt.UserRole, j["key"])
            if j["notes"]:
                name.setText("⚠︎ " + name.text())
                name.setToolTip("\n".join(j["notes"]))
            t.setItem(row, 0, name)
            combo = QComboBox()
            # what Auto does: the engine's pick (a T-joint can become a dado by the CNC setting)
            auto = j["kind"] if ov.kind == "auto" and j["kind"] in KIND_NAMES else j["auto_kind"]
            seam = j["auto_kind"] == "dovetail"
            for data, text in KIND_ITEMS:
                if (data not in ("auto", "dovetail", "none")) if seam else data == "dovetail":
                    continue
                label = f"Auto \u00b7 {KIND_NAMES[auto].lower()}" if data == "auto" else text
                combo.addItem(label, data)
            combo.setCurrentIndex(max(0, combo.findData(ov.kind)))
            combo.currentIndexChanged.connect(lambda _i, k=j["key"], c=combo: self._joint_kind(k, c.currentData()))
            t.setCellWidget(row, 1, combo)
            cnt = QTableWidgetItem()
            cnt.setData(Qt.EditRole, ov.count if ov.count else j["count"])
            cnt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            cnt.setToolTip("Number of segments along the edge (double-click to change; 0 = automatic)")
            if not ov.count:
                f = cnt.font()
                f.setItalic(True)
                cnt.setFont(f)
            t.setItem(row, 2, cnt)
            flip = QTableWidgetItem()
            flip.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            flip.setCheckState(Qt.Checked if ov.flip else Qt.Unchecked)
            flip.setToolTip("Swap which part gets the fingers / which way the halving slots go")
            t.setItem(row, 3, flip)
            ln = QTableWidgetItem(f"{j['length']:.1f}")
            ln.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            ln.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            t.setItem(row, 4, ln)
        t.blockSignals(False)
        if self._selected_joint:
            for row in range(t.rowCount()):
                if t.item(row, 0).data(Qt.UserRole) == self._selected_joint:
                    t.blockSignals(True)
                    t.selectRow(row)
                    t.blockSignals(False)

    def _ov(self, key) -> JointOverride:
        ov = self.settings.joint_overrides.get(key)
        if ov is None:
            ov = JointOverride()
            self.settings.joint_overrides[key] = ov
        return ov

    def _joint_kind(self, key, kind):
        self._ov(key).kind = kind
        self._ov(key).count = 0
        self._settings_edited()
        self._queue_run()

    def _joint_item_changed(self, item):
        key = self.joints_table.item(item.row(), 0).data(Qt.UserRole)
        j = next(j for j in self.payload["joints"] if j["key"] == key)
        if item.column() == 2:
            v = int(item.data(Qt.EditRole) or 0)
            self._ov(key).count = 0 if v == j["count"] and not self.settings.joint(key).count else max(0, v)
        elif item.column() == 3:
            self._ov(key).flip = item.checkState() == Qt.Checked
        else:
            return
        self._settings_edited()
        self._queue_run()

    def _joint_selected(self):
        if not self.payload:
            return
        rows = self.joints_table.selectionModel().selectedRows()
        regions = []
        self._selected_joint = None
        if rows:
            key = self.joints_table.item(rows[0].row(), 0).data(Qt.UserRole)
            self._selected_joint = key
            j = next((j for j in self.payload["joints"] if j["key"] == key), None)
            if j:
                regions.append((self.payload["joint_meshes"][key], (j["a"], j["b"])))
        self.viewer.set_highlight(regions)

    def _part_selected(self):
        rows = self.parts_table.selectionModel().selectedRows()
        idx = self.parts_table.item(rows[0].row(), 1).data(Qt.UserRole) if rows else -1
        self.viewer.set_selected(idx)
        self.sheets.set_selected(idx)

    def _select_part(self, idx):
        self.viewer.set_selected(idx)
        self.sheets.set_selected(idx)
        self._sync_part_selection(idx)

    def _sync_part_selection(self, idx=None):
        if idx is None:
            idx = self.viewer.selected
        t = self.parts_table
        t.blockSignals(True)
        t.clearSelection()
        for row in range(t.rowCount()):
            if t.item(row, 1).data(Qt.UserRole) == idx:
                t.selectRow(row)
        t.blockSignals(False)

    def _fill_sheets(self):
        t = self.sheets_table
        t.blockSignals(True)
        t.setRowCount(0)
        for row, info in enumerate(self.payload.get("sheet_info", [])):
            t.insertRow(row)
            cells = [f"{info['n']} of {info['total']}", PROCESS_NAMES.get(info["process"], ""),
                     f"{info['thickness']:g} mm",
                     f"{info['width']:.0f} × {info['height']:.0f}", str(info["parts"]),
                     f"{info['used'] * 100:.0f} %"]
            for col, text in enumerate(cells):
                it = QTableWidgetItem(text)
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                if col != 1:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if col == 0:
                    it.setData(Qt.UserRole, info["index"])
                t.setItem(row, col, it)
        t.blockSignals(False)

    def _sheet_selected(self):
        rows = self.sheets_table.selectionModel().selectedRows()
        if not rows:
            return
        self.center.setCurrentIndex(1)
        self.sheets.zoom_to_sheet(self.sheets_table.item(rows[0].row(), 0).data(Qt.UserRole))

    def _label_machine_tabs(self):
        """Laser/CNC tabs in the settings panel name the thicknesses each one cuts."""
        used = {"laser": [], "cnc": []}
        for m in (self.payload or {}).get("materials", []):
            used[m["process"]].append(f"{m['thickness']:g}")
        self.panel.label_machines({k: (", ".join(v) + " mm") if v else "" for k, v in used.items()})

    def _fill_issues(self):
        self.issues.clear()
        ws = self.payload["warnings"]
        for w in ws:
            QListWidgetItem("⚠︎  " + w, self.issues)
        if not ws:
            it = QListWidgetItem("No issues found.", self.issues)
            it.setFlags(Qt.NoItemFlags)
        self.left.setTabText(self.left.indexOf(self.issues), f"Issues ({len(ws)})" if ws else "Issues")

    def _center_changed(self, i):
        if i == 0:
            self.act_3d.setChecked(True)
        elif i == 1:
            self.act_2d.setChecked(True)

    # ------------------------------------------------------------------ export
    def _out_base(self):
        if self.project_path:
            return self.project_output or os.path.splitext(self.path)[0] + "_cut"
        saved = self.settings_out_base()
        if saved:
            return saved
        return os.path.splitext(self.path)[0] + "_cut"

    def settings_out_base(self):
        return self.qs.value(f"out/{self.path}", "")

    def _out_is_default(self):
        return not (self.project_output if self.project_path else self.settings_out_base())

    def _set_out_base(self, base):
        """Remember where Export and Auto-Export write: in the project, or per STEP file."""
        if self.project_path:
            if base != self.project_output:
                self.project_output = base
                self._mark_dirty()
        elif base:
            self.qs.setValue(f"out/{self.path}", base)
        else:
            self.qs.remove(f"out/{self.path}")
        self._refresh_output()

    def _refresh_output(self):
        if not self.path:
            self.panel.set_output("", True)
            return
        base = self._out_base()
        home = os.path.expanduser("~")
        shown = "~" + base[len(home):] if base.startswith(home + os.sep) else base
        default = self._out_is_default()
        self.panel.set_output(shown + ("\n(next to the STEP file)" if default else ""), default)

    def choose_output(self):
        if not self.path:
            return
        p, _ = QFileDialog.getSaveFileName(
            self, "Export Cut Files To", self._out_base(), "Cut files (*.svg *.dxf)",
            options=QFileDialog.DontConfirmOverwrite)
        if p:
            self._set_out_base(os.path.splitext(p)[0])

    def reset_output(self):
        self._set_out_base("")

    def export_quick(self):
        if not self.payload:
            return
        self._write(self._out_base())

    def export_as(self):
        if not self.payload:
            return
        fmt = self.settings.laser.output_format
        ext = "dxf" if fmt == "dxf" else "svg"
        p, _ = QFileDialog.getSaveFileName(self, "Export Cut Files", self._out_base() + "." + ext,
                                           "SVG (*.svg);;DXF (*.dxf)")
        if p:
            base = os.path.splitext(p)[0]
            self._set_out_base(base)
            self._write(base)

    def _write(self, base):
        try:
            files = export_all(self.payload["sheets"], base, self.settings)
        except Exception as e:
            QMessageBox.warning(self, "Export failed", str(e))
            return
        self._last_export = files
        folder = os.path.dirname(files[0]) if files else ""
        self._status(f"Exported {len(files)} file{'s' if len(files) != 1 else ''} to {folder}")

    def export_step(self):
        if not self.payload:
            return
        self._status("Writing STEP files…")
        self.requestStep.emit(self._out_base(), self.settings.to_dict())

    def _on_step_exported(self, files, error):
        if error:
            QMessageBox.warning(self, "STEP export failed", error)
            return
        self._last_export = list(files)
        folder = os.path.dirname(files[0]) if files else ""
        self._status(f"Exported {len(files)} STEP file{'s' if len(files) != 1 else ''} to {folder}")

    def reveal(self):
        files = self._last_export
        target = files[0] if files else self.path
        if not target:
            return
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", target])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(target)))

    # ------------------------------------------------------------------ misc
    def _settings_edited(self):
        """Settings or overrides changed: an open project is marked as edited (saved with
        Save Project), a plain STEP file's sidecar is saved right away."""
        if not self.path:
            return
        if self.project_path:
            self._mark_dirty()
            return
        try:
            self.settings.save(sidecar_path(self.path))
        except OSError as e:
            self._status(f"Could not save settings: {e}")

    def save_defaults(self):
        s = Settings.from_dict(self.settings.to_dict())
        s.cnc_above = self._cnc_above()       # app-wide, only changed in Settings…
        self._store_defaults(s)
        self._status("Saved as default settings for new files")

    def _store_defaults(self, s: Settings):
        import json
        d = s.to_dict()
        d["joint_overrides"], d["part_overrides"], d["materials"] = {}, {}, {}
        self.qs.setValue("defaults", json.dumps(d))

    def show_preferences(self):
        dlg = PreferencesDialog(self._default_settings(), self)
        if not dlg.exec():
            return
        new = dlg.result_settings()
        self._store_defaults(new)
        if self.path and abs(new.cnc_above - self.settings.cnc_above) > 1e-9:
            self.settings.cnc_above = new.cnc_above
            self._settings_edited()
            self._queue_run()

    def reset_overrides(self):
        self.settings.joint_overrides = {}
        self._settings_edited()
        self._queue_run()

    def show_help(self):
        QMessageBox.information(self, "How to Model", HELP_TEXT)

    def _restore_layout(self):
        geo = self.qs.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        state = self.qs.value("splitter")
        if state is not None:
            self.split.restoreState(state)

    def _theme_changed(self):
        """Light/dark mode switched while running."""
        theme.apply()
        self.sheets.restyle()
        self.viewer.update()

    def changeEvent(self, e):
        if e.type() in (QEvent.ApplicationPaletteChange, QEvent.PaletteChange, QEvent.ThemeChange):
            QTimer.singleShot(0, self._theme_changed)
        super().changeEvent(e)

    def createPopupMenu(self):
        return None     # no "hide toolbar" menu

    def closeEvent(self, e):
        if not self._maybe_save():
            e.ignore()
            return
        self.qs.setValue("geometry", self.saveGeometry())
        self.qs.setValue("splitter", self.split.saveState())
        self.thread.quit()
        self.thread.wait(3000)
        super().closeEvent(e)
