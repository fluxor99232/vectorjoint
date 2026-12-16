"""Main window."""
from __future__ import annotations

import os

from PySide6.QtCore import QEvent, QFileSystemWatcher, QSettings, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QKeySequence, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QFrame,
                               QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem, QMainWindow, QMenu,
                               QMessageBox, QProgressBar, QPushButton, QSizePolicy, QSlider, QSplitter,
                               QStackedWidget, QStyle, QTableWidget, QTableWidgetItem, QTabWidget, QToolBar,
                               QToolButton, QVBoxLayout, QWidget)

from .. import __version__, examples, issues
from ..export import export_all, replaced_files, versioned_base
from ..project import EXTENSION as PROJECT_EXT, Project, is_project_path
from ..settings import PROCESS_NAMES, JointOverride, PartOverride, Settings, sidecar_path
from . import system, theme
from .exportdialog import ExportDialog, short_path
from .preferences import PreferencesDialog
from .settingspanel import SettingsPanel
from .sheetview import SheetView
from .viewer3d import PALETTE, Viewer3D
from .worker import Worker

MODEL_EXTS = (".step", ".stp")                 # the model formats Load Model reads
MODEL_FILTER = "Models (STEP) (*.step *.stp *.STEP *.STP)"
PROJECT_FILTER = f"VectorJoint projects (*{PROJECT_EXT})"
OPENABLE = (PROJECT_EXT,) + MODEL_EXTS
KIND_ITEMS = [("auto", "Auto"), ("fingers", "Fingers"), ("tabs", "Tabs"), ("dado", "Dado"),
              ("halving", "Halving"), ("split", "Split · alternating"),
              ("split_shared", "Split · shared slots"), ("dovetail", "Dovetail keys"), ("butt", "Butt"),
              ("none", "Leave as is")]
KIND_NAMES = dict(KIND_ITEMS)
VIEWS = ("3d", "sheets", "both")       # the centre's tabs

HELP_TEXT = """
<h3>How to model for VectorJoint</h3>
<ul>
<li>Every part is a flat plate of one material thickness. Different thicknesses are fine:
each gets its own sheets.</li>
<li>Where two plates meet, either let one <b>stop at the face</b> of the other (butt joint,
the natural way to model) or let them <b>overlap</b> at the corner. Both work.</li>
<li>Plates that cross each other become <b>cross-halving</b> joints. A plate whose edge sits in the middle
of another becomes <b>tabs through slots</b>. Edge-to-edge corners become <b>finger joints</b>.
Corners where three plates meet are handled automatically.</li>
<li>If a plate passes <b>right through</b> another so that no halving slot could open to an edge
(a raised bottom through the dividers), the smaller plate is <b>split</b> into two halves whose tabs
alternate through slots in the bigger one. Choose <i>Flip</i> on that joint to split the other plate instead.
If you model the halves yourself, they get the same alternating tabs.</li>
<li>Bodies you name in your CAD program keep their names; unnamed ones ("Body 01") are named from
their position (Bottom, Back, Left, Shelf, Divider...). Names become the engraved labels and
keep your per-joint settings across re-exports.</li>
<li>Each material thickness is cut on the <b>laser</b> or the <b>CNC router</b>: see the
<b>Materials</b> tab. Thicker materials go to the CNC by default (SETTINGS_MENU).</li>
<li>Export as STEP into a folder and keep <b>Watch File</b> on: VectorJoint reloads the model
whenever the file changes, and with <b>Auto-Export</b> on it also exports again.</li>
</ul>
<h3>Mouse and trackpad</h3>
<p>3D: drag to orbit, right-drag or shift-drag to pan, scroll or pinch to zoom; on a trackpad
two-finger scroll orbits and shift + scroll pans. Double-click fits the view. Click a part to select it.</p>
""".replace("SETTINGS_MENU", system.SETTINGS_MENU)


def part_color(index: int) -> str:
    """The colour a part has in the 3D view."""
    return PALETTE[index % len(PALETTE)] if index is not None and index >= 0 else "#888888"


def swatch(*colors) -> QIcon:
    """A small rounded colour square per colour, side by side (a joint shows both parts)."""
    size, gap, scale = 12, 3, 2
    pm = QPixmap((len(colors) * (size + gap) - gap) * scale, size * scale)
    pm.setDevicePixelRatio(scale)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QColor(0, 0, 0, 70))
    for i, c in enumerate(colors):
        p.setBrush(QColor(c))
        p.drawRoundedRect(i * (size + gap) + 0.5, 0.5, size - 1, size - 1, 3, 3)
    p.end()
    return QIcon(pm)


class MainWindow(QMainWindow):
    requestLoad = Signal(str)
    requestRun = Signal(object)
    requestStep = Signal(str, object, bool, bool)   # base path, settings dict, assembled, per sheet

    def __init__(self):
        super().__init__()
        self.setWindowTitle("VectorJoint")
        self.setUnifiedTitleAndToolBarOnMac(True)
        self.resize(1440, 900)
        self.qs = QSettings("VectorJoint", "VectorJoint")
        self.path: str | None = None            # the model file being shown
        self.project_path: str | None = None    # the .vectorjoint project, if one is open
        self.project_output = ""                # the project's output base ("" = next to the model)
        self._last_export = None
        self._export_files = []                 # what the export in progress has written so far
        self._export_auto = False
        self._new_model = False                 # the next result is of a model just opened: fit the 3D view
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
        self.act_autoexport.setEnabled(self.act_watch.isChecked())
        self._refresh_output()
        self.setAcceptDrops(True)
        self._update_enabled()
        self._restore_layout()
        theme.apply()
        hints = QApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):   # Qt 6.5+
            hints.colorSchemeChanged.connect(lambda *_: self._theme_changed())

    # ------------------------------------------------------------------ setup
    def _default_settings(self) -> Settings:
        """The user's defaults for new designs (Settings…)."""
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
        self.act_open_project = A("Open Project…", self.open_project_dialog, QKeySequence.Open)
        self.act_open_project.setToolTip("Open a VectorJoint project: a model with its settings and export destination")
        self.act_load_model = A("Load Model…", self.load_model_dialog, QKeySequence("Ctrl+Shift+O"))
        self.act_load_model.setToolTip("Load a model (STEP). With a project open, the project uses it from now on")
        self.act_new = A("New Project", self.new_project, QKeySequence.New)
        self.act_new.setToolTip("Start over: back to the start screen, to load a model")
        self.act_save = A("Save Project", self.save_project, QKeySequence.Save)
        self.act_save.setToolTip("Save the settings and overrides of this design as a VectorJoint project")
        self.act_save_as = A("Save Project As…", self.save_project_as, QKeySequence("Ctrl+Shift+S"))
        self.act_reload = A("Reload Model", self.reload, QKeySequence("Ctrl+R"), "view-refresh")
        self.act_export = A("Run Export", self.run_export, QKeySequence("Ctrl+E"))
        self.act_export_as = A("Export As…", self.export_as, QKeySequence("Ctrl+Shift+E"))
        self.act_export_as.setToolTip("Choose where to export and what, then export")
        # what Run Export and Auto-Export write: kept with the design
        self.act_cut_files = self._export_option("Cut Files (SVG/DXF)", "export_cut_files",
                                                 "One file per sheet, in the format set on the Laser and CNC tabs")
        self.act_assembled = self._export_option("Model, Assembled (STEP)", "export_assembled",
                                                 "The finished parts where they are in the design, in one STEP file")
        self.act_sheet_models = self._export_option("Model, Laid Out per Sheet (STEP)", "export_sheet_models",
                                                    "One STEP file per sheet, with the finished parts where they "
                                                    "lie on it (z = 0, same coordinates as the DXF)")
        self.act_replace = self._export_option("Replace Existing Files", "replace_files", "")
        self.act_reveal = A(system.REVEAL_TEXT, self.reveal)
        self.act_watch = A("Watch File", None)
        self.act_watch.setCheckable(True)
        self.act_watch.setChecked(self.qs.value("watch", True, type=bool))
        self.act_watch.setToolTip("Reload the model automatically when its file changes")
        self.act_watch.toggled.connect(self._watch_toggled)
        self.act_autoexport = A("Auto-Export", None)
        self.act_autoexport.setCheckable(True)
        self.act_autoexport.setChecked(self.qs.value("autoexport", False, type=bool))
        self.act_autoexport.triggered.connect(self._autoexport_triggered)
        self.act_autoexport.toggled.connect(lambda v: (self.qs.setValue("autoexport", v), self._refresh_output()))
        self.act_defaults = A("Use Settings as Default for New Files", self.save_defaults)
        self.act_prefs = A("Settings…", self.show_preferences, QKeySequence.Preferences)
        self.act_prefs.setMenuRole(QAction.PreferencesRole)   # VectorJoint ▸ Settings… on macOS
        self.act_reset = A("Reset Joint Overrides", self.reset_overrides)
        self.act_help = A("How to Model…", self.show_help, QKeySequence.HelpContents)
        self.act_fit = A("Fit View", lambda: (self.viewer.fit(), self.sheets.fit()), QKeySequence("Ctrl+0"))

        # the centre shows the 3D view, the sheets, or both (side by side or stacked)
        self.view_group = QActionGroup(self)
        self.act_3d = A("3D", lambda: self.show_view("3d"), QKeySequence("Ctrl+1"))
        self.act_2d = A("Sheets", lambda: self.show_view("sheets"), QKeySequence("Ctrl+2"))
        self.act_both = A("3D and Sheets", lambda: self.show_view("both"), QKeySequence("Ctrl+3"))
        for a in (self.act_3d, self.act_2d, self.act_both):
            a.setCheckable(True)
            self.view_group.addAction(a)
        self.split_group = QActionGroup(self)
        self.act_side = A("Side by Side", lambda: self.set_split("side"))
        self.act_stacked = A("Stacked", lambda: self.set_split("stacked"))
        for a in (self.act_side, self.act_stacked):
            a.setCheckable(True)
            self.split_group.addAction(a)

    def _export_option(self, text, attr, tip):
        a = QAction(text, self)
        a.setCheckable(True)
        a.setToolTip(tip)
        a.triggered.connect(lambda on, attr=attr: self._set_export_option(attr, on))
        return a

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
        # [Load Model] ☐ Watch File          ☐ Auto-Export [Run Export|▾]
        # Buttons run an action; check boxes switch something on or off.
        tb.setIconSize(QSize(16, 16))
        self.btn_load = self._tool_button(self.act_load_model, "action")
        tb.addWidget(self.btn_load)
        self.cb_watch = self._toggle(self.act_watch)
        tb.addWidget(self.cb_watch)
        tb.addWidget(self._spacer())
        self.cb_autoexport = self._toggle(self.act_autoexport)
        tb.addWidget(self.cb_autoexport)
        # Run Export and its menu: two halves of one button, like a macOS split button
        group = QWidget()
        gl = QHBoxLayout(group)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.setSpacing(0)
        self.btn_export = self._tool_button(self.act_export, "action")
        self.btn_export.setObjectName("export")
        self.btn_export.setProperty("side", "left")
        self.btn_export_menu = QToolButton()
        self.btn_export_menu.setObjectName("exportmenu")
        self.btn_export_menu.setProperty("role", "action")
        self.btn_export_menu.setProperty("side", "right")
        self.btn_export_menu.setText("▾")
        self.btn_export_menu.setToolTip("Where to export, what, and Export As…")
        self.btn_export_menu.setPopupMode(QToolButton.InstantPopup)
        self.btn_export_menu.setMenu(self._export_menu())
        gl.addWidget(self.btn_export)
        gl.addWidget(self.btn_export_menu)
        tb.addWidget(group)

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
                                        f"Auto follows the threshold in {system.SETTINGS_MENU}")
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
        bar.setContentsMargins(8, 4, 10, 4)
        bar.setSpacing(2)
        for name, label in (("iso", "Iso"), ("front", "Front"), ("top", "Top"), ("right", "Right")):
            b = QToolButton()               # compact, so 3D and Sheets fit side by side
            b.setText(label)
            b.setAutoRaise(True)
            b.setToolTip(f"Look at the model from the {label.lower()}" if name != "iso" else "Isometric view")
            b.clicked.connect(lambda _=False, n=name: self.viewer.set_view(n))
            bar.addWidget(b)
        bar.addStretch(1)
        self.chk_names = QCheckBox("Names")
        self.chk_names.setChecked(True)
        self.chk_names.toggled.connect(lambda v: (setattr(self.viewer, "show_labels", v), self.viewer.update()))
        bar.addWidget(self.chk_names)
        bar.addSpacing(8)
        bar.addWidget(QLabel("Explode"))
        self.explode = QSlider(Qt.Horizontal)
        self.explode.setRange(0, 100)
        self.explode.setMinimumWidth(60)
        self.explode.setMaximumWidth(160)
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

        # 3D | Sheets | 3D and Sheets: tabs like the side panels' (a tab widget whose pages stay
        # empty), above a splitter holding both views
        self.view_tabs = QTabWidget()
        self.view_tabs.setDocumentMode(True)
        for text in ("3D", "Sheets", "3D and Sheets"):
            self.view_tabs.addTab(QWidget(), text)
        self.view_tabs.setFixedHeight(self.view_tabs.tabBar().sizeHint().height())
        self.view_tabs.currentChanged.connect(lambda i: self.show_view(VIEWS[i]))
        self.split_combo = QComboBox()
        self.split_combo.addItem("Side by Side", "side")
        self.split_combo.addItem("Stacked", "stacked")
        self.split_combo.setToolTip("How 3D and Sheets share the space")
        self.split_combo.currentIndexChanged.connect(lambda i: self.set_split(self.split_combo.itemData(i)))
        self.view_tabs.setCornerWidget(self.split_combo, Qt.TopRightCorner)
        self.views = QSplitter(Qt.Horizontal)
        self.views.setChildrenCollapsible(False)
        self.sheets.setMinimumSize(200, 150)
        self.views.addWidget(v3)
        self.views.addWidget(self.sheets)
        self.views.splitterMoved.connect(lambda *_: self._remember_views())
        self.content = QWidget()
        cl = QVBoxLayout(self.content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(self.view_tabs)
        cl.addWidget(self.views, 1)
        self.v3 = v3

        self.center = QStackedWidget()
        self.center.addWidget(self.content)
        self.welcome = self._welcome()
        self.center.addWidget(self.welcome)
        self.center.setCurrentWidget(self.welcome)
        self.set_split(self.qs.value("split", "side"))
        self.show_view(self.qs.value("view", "3d"))

        self.panel = SettingsPanel()
        self.panel.load(self.settings)
        self.panel.changed.connect(self._settings_changed)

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

    def _tool_button(self, action, role):
        b = QToolButton()
        b.setDefaultAction(action)
        b.setToolButtonStyle(Qt.ToolButtonTextOnly)    # not the icon on macOS
        b.setProperty("role", role)                     # styled in theme.py
        return b

    def _toggle(self, action):
        """A check box in the toolbar for a checkable action: it shows that it switches something
        on or off, unlike the buttons, which run an action."""
        cb = QCheckBox(action.text())
        cb.setObjectName("toggle")
        cb.setToolTip(action.toolTip())
        cb.setChecked(action.isChecked())
        cb.clicked.connect(lambda: action.trigger())                 # the action decides (and may refuse)
        action.toggled.connect(lambda on: cb.setChecked(on))
        action.changed.connect(lambda: (cb.setChecked(action.isChecked()), cb.setEnabled(action.isEnabled()),
                                        cb.setToolTip(action.toolTip())))
        return cb

    def _spacer(self):
        w = QWidget()
        w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        return w

    def _export_menu(self):
        """Run Export's menu: where the files go, what Run Export and Auto-Export write, Export As…"""
        m = QMenu(self)
        m.setToolTipsVisible(True)
        self.act_out_where = m.addAction("")
        self.act_out_where.setEnabled(False)
        self.act_out_replace = m.addAction("")
        self.act_out_replace.setEnabled(False)
        self.act_out_choose = m.addAction("Choose Destination…", self.choose_output)
        self.act_out_choose.setToolTip("Choose the folder and file name Run Export and Auto-Export write to")
        self.act_out_reset = m.addAction("Export Next to the Model", self.reset_output)
        m.addAction(self.act_export_as)
        m.addSeparator()
        m.addAction("Run Export and Auto-Export write:").setEnabled(False)   # (macOS menus show no section titles)
        m.addAction(self.act_cut_files)
        m.addAction(self.act_assembled)
        m.addAction(self.act_sheet_models)
        m.addSeparator()
        m.addAction(self.act_replace)
        m.addSeparator()
        m.addAction(self.act_reveal)
        return m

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
        self.welcome_logo = QLabel()
        self.welcome_logo.setAlignment(Qt.AlignCenter)
        self.welcome_logo.setPixmap(theme.logo("lockup", 56))
        self.welcome_logo.setAccessibleName("VectorJoint")
        lay.addWidget(self.welcome_logo)
        lay.addSpacing(28)
        title = QLabel("Drop a model or a VectorJoint project here")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 22px; font-weight: 600;")
        sub = QLabel("Export your design from your CAD program as STEP. VectorJoint finds the plates, adds finger joints, "
                     "tabs and cross-halvings, and lays everything out flat for the laser cutter "
                     "or CNC router.")
        sub.setWordWrap(True)
        sub.setAlignment(Qt.AlignCenter)
        sub.setMaximumWidth(520)
        sub.setProperty("role", "secondary")
        row = QHBoxLayout()
        row.addStretch(1)
        b1 = QPushButton("Load Model…")
        b1.setDefault(True)
        b1.clicked.connect(self.load_model_dialog)
        b2 = QPushButton("Open Project…")
        b2.clicked.connect(self.open_project_dialog)
        b3 = QPushButton("How to Model")
        b3.clicked.connect(self.show_help)
        row.addWidget(b1)
        row.addWidget(b2)
        row.addWidget(b3)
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
        m.setToolTipsVisible(True)
        m.addAction(self.act_new)
        m.addAction(self.act_open_project)
        self.recent_projects_menu = m.addMenu("Open Recent Project")
        m.addAction(self.act_load_model)
        self.recent_models_menu = m.addMenu("Load Recent Model")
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
        m.addAction(self.act_autoexport)
        m.addAction(self.act_reveal)
        if not system.IS_MAC:          # macOS has Quit in the app menu
            m.addSeparator()
            quit_ = m.addAction("Quit" if not system.IS_WINDOWS else "Exit")
            quit_.setShortcut(QKeySequence.Quit)
            quit_.setMenuRole(QAction.QuitRole)
            quit_.triggered.connect(self.close)
        m = mb.addMenu("&Edit")
        m.addAction(self.act_reset)
        m.addAction(self.act_defaults)
        m.addSeparator()
        m.addAction(self.act_prefs)
        m = mb.addMenu("&View")
        m.addAction(self.act_3d)
        m.addAction(self.act_2d)
        m.addAction(self.act_both)
        sub = m.addMenu("Show 3D and Sheets")
        sub.addAction(self.act_side)
        sub.addAction(self.act_stacked)
        m.addSeparator()
        m.addAction(self.act_fit)
        m = mb.addMenu("&Help")
        m.addAction(self.act_help)
        about = QAction("About VectorJoint", self)
        about.setMenuRole(QAction.AboutRole)
        about.triggered.connect(self.show_about)
        m.addAction(about)

    # ------------------------------------------------------------------ files

    def open_example(self, example):
        """Copy an example into Documents/VectorJoint Examples (kept if it's already there) and open it."""
        try:
            path = examples.install(example, base=self._default_settings())
        except OSError as e:
            QMessageBox.warning(self, "VectorJoint", f"Couldn't copy the example:\n{e}")
            return
        self.open_file(path)

    def _start_dir(self):
        return os.path.dirname(self.project_path or self.path) if self.path else \
            self.qs.value("lastdir", os.path.expanduser("~"))

    def open_project_dialog(self):
        p, _ = QFileDialog.getOpenFileName(self, "Open Project", self._start_dir(), PROJECT_FILTER)
        if p:
            self.open_project(p)

    def load_model_dialog(self):
        p, _ = QFileDialog.getOpenFileName(self, "Load Model", self._start_dir(), MODEL_FILTER)
        if p:
            self.load_model(p)

    def open_file(self, path):
        """A project is opened, a model loaded (dropped files, Finder's Open With, the command line)."""
        if is_project_path(path):
            self.open_project(path)
        else:
            self.load_model(path)

    def _exists(self, path) -> bool:
        if os.path.exists(path):
            return True
        QMessageBox.warning(self, "VectorJoint", f"File not found:\n{path}")
        return False

    def open_project(self, path):
        path = os.path.abspath(path)
        if self._exists(path) and self._maybe_save():
            self._open_project(path)

    def load_model(self, path):
        """Show a model. With a project open, the project uses this model from now on (its settings
        and overrides stay; Save Project keeps the change). Otherwise the model's own settings are used."""
        path = os.path.abspath(path)
        if not self._exists(path):
            return
        self._add_recent(path)
        if self.project_path:
            if os.path.normcase(path) == os.path.normcase(self.path or ""):
                self.reload()
                return
            self._open_step(path, self.settings)
            self._mark_dirty()
            self._status(f"The project now uses {os.path.basename(path)} (Save Project to keep this)")
            return
        self.project_path = None
        self.project_output = ""
        self._open_step(path, None)

    def new_project(self):
        """Start over: back to the start screen (offers to save an edited project first)."""
        if not self.path or not self._maybe_save():
            return
        self._watch_paths(False)
        self.path = None
        self.project_path = None
        self.project_output = ""
        self.payload = None
        self._last_export = None
        self._export_after_run = False
        self.settings = self._default_settings()
        self.panel.load(self.settings)
        for t in (self.parts_table, self.joints_table, self.materials_table, self.sheets_table):
            t.setRowCount(0)
        self.issues.clear()
        self.left.setTabText(self.left.indexOf(self.issues), "Issues")
        self.center.setCurrentWidget(self.welcome)
        self.setWindowFilePath("")
        self._set_clean()
        self._update_enabled()
        self._refresh_output()
        self._status("")

    def _open_project(self, path):
        try:
            project = Project.load(path, self._default_settings())
        except IOError as e:
            QMessageBox.warning(self, "VectorJoint", str(e))
            return
        relinked = False
        if not os.path.exists(project.step):
            box = QMessageBox(QMessageBox.Warning, "VectorJoint",
                              f"The model of {os.path.basename(path)} was not found:", parent=self)
            box.setInformativeText(project.step)
            locate = box.addButton("Locate…", QMessageBox.AcceptRole)
            box.addButton(QMessageBox.Cancel)
            box.exec()
            if box.clickedButton() is not locate:
                return
            p, _ = QFileDialog.getOpenFileName(self, "Locate Model", os.path.dirname(path), MODEL_FILTER)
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
        """Show a model, with ``settings`` (from a project) or else its sidecar."""
        if self.watcher.files():
            self.watcher.removePaths(self.watcher.files())
        if self.watcher.directories():
            self.watcher.removePaths(self.watcher.directories())
        self._new_model = True
        self.path = path
        self.qs.setValue("lastdir", os.path.dirname(self.project_path or path))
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
            self.setWindowTitle("VectorJoint")
            return
        self.setWindowFilePath(doc)
        name = os.path.basename(doc)
        if self.project_path:
            name = os.path.splitext(name)[0]
        # [*] shows the unsaved-changes marker
        self.setWindowTitle(f"{name}[*] — VectorJoint")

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
        box = QMessageBox(QMessageBox.Warning, "VectorJoint",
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
            start = os.path.splitext(self.project_path)[0] + PROJECT_EXT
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
            QMessageBox.warning(self, "VectorJoint", f"Could not save the project:\n{e}")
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
        self.act_autoexport.setEnabled(on)      # Auto-Export runs when Watch File reloads the model
        self._refresh_output()
        if not self.path:
            return
        self._watch_paths(on)

    def _watch_paths(self, on):
        if on and self.path:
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
        self._export_after_run = self.act_autoexport.isChecked() and self.act_autoexport.isEnabled()
        self._load()

    def _add_recent(self, path):
        """Projects and models share one list; the File menu shows them in two submenus."""
        rec = [p for p in (self.qs.value("recent", []) or []) if p != path]
        rec.insert(0, path)
        self.qs.setValue("recent", rec[:20])
        self._refresh_recent()

    def _refresh_recent(self):
        if not hasattr(self, "recent_projects_menu"):
            return
        rec = self.qs.value("recent", []) or []
        if isinstance(rec, str):
            rec = [rec]
        for menu, want_project in ((self.recent_projects_menu, True), (self.recent_models_menu, False)):
            menu.clear()
            paths = [p for p in rec if is_project_path(p) == want_project][:10]
            for p in paths:
                a = menu.addAction(os.path.basename(p))
                a.setToolTip(p)
                a.triggered.connect(lambda _=False, p=p: self.open_file(p))
            menu.setEnabled(bool(paths))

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
        if abs(self.settings.cnc_above - self._cnc_above()) > 1e-9:
            d = self._default_settings()        # app-wide: every design uses it
            d.cnc_above = self.settings.cnc_above
            self._store_defaults(d)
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
        if not self.path:               # closed while it loaded
            self.progress.hide()
            return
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
        box = QMessageBox(QMessageBox.Warning, "VectorJoint", msg.split("\n\n")[0], parent=self)
        if "\n\n" in msg:
            box.setDetailedText(msg)
        box.exec()

    def _on_done(self, payload):
        self._busy = False
        if not self.path:               # closed while it ran
            self.progress.hide()
            return
        self.payload = payload
        self.progress.hide()
        if self.center.currentWidget() is self.welcome:
            self.center.setCurrentWidget(self.content)
        # a different model: centre the view on it (orbit around it); the same one reloaded or
        # re-run: keep the view as it is
        self.viewer.set_parts(payload["meshes"], keep_view=not self._new_model)
        self._new_model = False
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
            self.run_export(auto=True)

    def _update_enabled(self):
        has = self.payload is not None
        for a in (self.act_export, self.act_export_as, self.act_reveal, self.act_fit, self.act_reset):
            a.setEnabled(has)
        for a in (self.act_cut_files, self.act_assembled, self.act_sheet_models, self.act_replace):
            a.setEnabled(bool(self.path))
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
                             f"({system.SETTINGS_MENU})")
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
            name.setIcon(swatch(part_color(p["index"])))
            if p["warnings"]:
                if any(issues.level(w) != "note" for w in p["warnings"]):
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
            name.setIcon(swatch(part_color(j["a"]), part_color(j["b"])))
            if j["notes"]:
                if any(issues.level(n) != "note" for n in j["notes"]):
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
        if self.view == "3d":
            self.show_view("sheets")
        self.sheets.zoom_to_sheet(self.sheets_table.item(rows[0].row(), 0).data(Qt.UserRole))

    def _label_machine_tabs(self):
        """Laser/CNC tabs in the settings panel name the thicknesses each one cuts."""
        used = {"laser": [], "cnc": []}
        for m in (self.payload or {}).get("materials", []):
            used[m["process"]].append(f"{m['thickness']:g}")
        self.panel.label_machines({k: (", ".join(v) + " mm") if v else "" for k, v in used.items()})

    def _fill_issues(self):
        """Errors, then warnings, then notes. Only errors and warnings count in the tab's title."""
        self.issues.clear()
        ws = self.payload["warnings"]
        by = {lv: [w for w in ws if issues.level(w) == lv] for lv in issues.LEVELS}
        icons = {"error": QStyle.SP_MessageBoxCritical, "warning": QStyle.SP_MessageBoxWarning,
                 "note": QStyle.SP_MessageBoxInformation}
        titles = {"error": "Errors", "warning": "Warnings", "note": "Notes (for information)"}
        for lv in issues.LEVELS:
            if not by[lv]:
                continue
            head = QListWidgetItem(f"{titles[lv]} · {len(by[lv])}", self.issues)
            head.setFlags(Qt.NoItemFlags)
            f = head.font()
            f.setBold(True)
            head.setFont(f)
            icon = self.style().standardIcon(icons[lv])
            for w in by[lv]:
                it = QListWidgetItem(icon, w, self.issues)
                it.setData(Qt.UserRole, lv)
        if not by["error"] and not by["warning"]:
            it = QListWidgetItem("No issues found.", self.issues)
            it.setFlags(Qt.NoItemFlags)
            if by["note"]:
                self.issues.insertItem(0, self.issues.takeItem(self.issues.count() - 1))
        n = len(by["error"]) + len(by["warning"])
        self.left.setTabText(self.left.indexOf(self.issues), f"Issues ({n})" if n else "Issues")

    def show_view(self, view):
        """The centre: "3d", "sheets" or "both" (side by side or stacked, see ``set_split``)."""
        if view not in VIEWS:
            view = "3d"
        self.view = view
        self.qs.setValue("view", view)
        self.v3.setVisible(view != "sheets")
        self.sheets.setVisible(view != "3d")
        self.split_combo.setVisible(view == "both")
        for v, tab, act in zip(VIEWS, range(3), (self.act_3d, self.act_2d, self.act_both)):
            if v == view:
                self.view_tabs.blockSignals(True)
                self.view_tabs.setCurrentIndex(tab)
                self.view_tabs.blockSignals(False)
                act.setChecked(True)
        if view == "both":
            self._restore_views()

    def set_split(self, how):
        """How 3D and Sheets share the centre when both are shown: "side" by side or "stacked"."""
        how = how if how in ("side", "stacked") else "side"
        self.qs.setValue("split", how)
        self.views.setOrientation(Qt.Horizontal if how == "side" else Qt.Vertical)
        (self.act_side if how == "side" else self.act_stacked).setChecked(True)
        self.split_combo.blockSignals(True)
        self.split_combo.setCurrentIndex(0 if how == "side" else 1)
        self.split_combo.blockSignals(False)
        self._restore_views()

    def _split_key(self):
        return "views/" + ("side" if self.views.orientation() == Qt.Horizontal else "stacked")

    def _remember_views(self):
        if self.view == "both":
            self.qs.setValue(self._split_key(), self.views.saveState())

    def _restore_views(self):
        QTimer.singleShot(0, self._apply_views)     # once the pane just shown has been laid out

    def _apply_views(self):
        if getattr(self, "view", None) != "both":
            return
        state = self.qs.value(self._split_key())
        if state is not None and self.views.restoreState(state) and min(self.views.sizes()) > 80:
            return
        horizontal = self.views.orientation() == Qt.Horizontal
        total = (self.views.width() if horizontal else self.views.height()) or 1000
        self.views.setSizes([total // 2, total - total // 2])

    # ------------------------------------------------------------------ export
    def _default_out_base(self):
        return os.path.splitext(self.path)[0] + "_cut"

    def _out_base(self):
        if self.project_path:
            return self.project_output or self._default_out_base()
        return self.settings_out_base() or self._default_out_base()

    def settings_out_base(self):
        return self.qs.value(f"out/{self.path}", "")

    def _out_is_default(self):
        return not (self.project_output if self.project_path else self.settings_out_base())

    def _set_out_base(self, base):
        """Remember where Run Export and Auto-Export write: in the project, or per model file."""
        if base and os.path.normpath(base) == os.path.normpath(self._default_out_base()):
            base = ""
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
        """Show where Run Export writes and what it does to existing files: in its menu and tooltips."""
        if not hasattr(self, "act_out_where"):
            return
        s = self.settings
        for a, on in ((self.act_cut_files, s.export_cut_files), (self.act_assembled, s.export_assembled),
                      (self.act_sheet_models, s.export_sheet_models), (self.act_replace, s.replace_files)):
            a.setChecked(on)
        if not self.path:
            self.act_out_where.setText("Export to: load a model first")
            self.act_out_where.setToolTip("")
            self.act_out_replace.setText("")
            self.act_out_replace.setVisible(False)
            self.act_out_reset.setEnabled(False)
            self.act_out_choose.setEnabled(False)
            self.act_replace.setToolTip("")
            return
        base = self._out_base()
        shown = short_path(base)
        name = os.path.basename(base)
        default = self._out_is_default()
        self.act_out_where.setText(f"Export to {shown}" + (" (next to the model)" if default else ""))
        self.act_out_where.setToolTip(base)
        self.act_out_replace.setVisible(True)
        if s.replace_files:
            self.act_out_replace.setText("⚠︎ Replaces the files of the last export")
            self.act_replace.setToolTip(
                f"On: Run Export and Auto-Export overwrite the files of the last export ({name}…) and delete "
                "its old sheet files, so a sheet that no longer exists can't be cut by mistake. Off: a new "
                f"numbered set is written ({name}_v2…), existing files are never touched.")
        else:
            self.act_out_replace.setText(f"Never replaces files: writes a new set ({name}_v2…)")
            self.act_replace.setToolTip(
                f"Off: when there are files from an earlier export, a new numbered set is written ({name}_v2…, "
                f"{name}_v3…). On: the files of the last export are overwritten, and its old sheet files deleted.")
        self.act_out_reset.setEnabled(not default)
        self.act_out_choose.setEnabled(True)
        what = self._what_text()
        self.btn_export.setToolTip(f"Write {what} to {shown}" if what else
                                   "Nothing to export: choose what in this button's menu")
        auto = "Every time the model changes (Watch File), export again"
        if not self.act_watch.isChecked():
            auto += ". Needs Watch File"
        elif self.act_autoexport.isChecked():
            auto += (": ⚠︎ replaces the files of the last export" if s.replace_files
                     else ": writes a new numbered set each time")
        self.act_autoexport.setToolTip(auto)

    def _what(self):
        s = self.settings
        return s.export_cut_files, s.export_assembled, s.export_sheet_models

    def _what_text(self):
        cut, asm, sheets = self._what()
        parts = (["the cut files"] if cut else []) + (["the assembled model"] if asm else []) + \
            (["the model per sheet"] if sheets else [])
        return ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1] if parts else ""

    def _set_export_option(self, attr, on):
        """One of the check boxes in Run Export's menu."""
        if not self.path:
            self._refresh_output()
            return
        if attr == "replace_files" and on and self.act_autoexport.isChecked() and \
                not self._confirm_auto_replace("Replace Existing Files"):
            self.act_replace.setChecked(False)
            return
        setattr(self.settings, attr, on)
        self._settings_edited()
        self._refresh_output()

    def reset_output(self):
        self._set_out_base("")

    def choose_output(self):
        """Pick where Run Export writes, without exporting."""
        if not self.path:
            return
        p, _ = QFileDialog.getSaveFileName(self, "Export To", self._out_base(), "All files (*)",
                                           options=QFileDialog.DontConfirmOverwrite)
        if p:
            self._set_out_base(os.path.splitext(p)[0])

    # Files outside VectorJoint are only overwritten or deleted with Replace Existing Files on,
    # and only after the user said so: per Run Export (unless they chose not to be asked again),
    # and for Auto-Export once, when it is switched on.
    def _confirm_replace(self, base) -> bool:
        """Run Export with Replace Existing Files: say what is overwritten and deleted. False: cancelled."""
        overwritten, deleted = replaced_files(self.payload["sheets"], base, self.settings, *self._what())
        if not (overwritten or deleted) or not self.qs.value("ask_replace", True, type=bool):
            return True
        n = len(overwritten) + len(deleted)
        box = QMessageBox(QMessageBox.Warning, "Run Export",
                          f"Replace {n} file{'s' if n != 1 else ''} from an earlier export?", parent=self)
        lines = []
        if overwritten:
            lines.append(f"{len(overwritten)} file{'s are' if len(overwritten) != 1 else ' is'} overwritten.")
        if deleted:
            lines.append(f"{len(deleted)} old sheet file{'s are' if len(deleted) != 1 else ' is'} deleted: "
                         "sheets this design doesn't have any more, so they can't be cut by mistake.")
        lines.append(f"In {short_path(os.path.dirname(base))}. To keep them, turn off Replace Existing Files "
                     "in Run Export's menu: a new numbered set is written instead.")
        box.setInformativeText("\n\n".join(lines))
        box.setDetailedText("\n".join([f"Overwritten: {os.path.basename(f)}" for f in overwritten] +
                                      [f"Deleted: {os.path.basename(f)}" for f in deleted]))
        replace = box.addButton("Replace", QMessageBox.DestructiveRole)
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Cancel)
        again = QCheckBox("Don't ask again")
        box.setCheckBox(again)
        box.exec()
        if box.clickedButton() is not replace:
            return False
        if again.isChecked():
            self.qs.setValue("ask_replace", False)
        return True

    def _confirm_auto_replace(self, what) -> bool:
        """Auto-Export together with Replace Existing Files overwrites and deletes files without asking."""
        box = QMessageBox(QMessageBox.Warning, what,
                          "Auto-Export will replace files without asking", parent=self)
        box.setInformativeText(
            "Every time the model file changes, Auto-Export overwrites the files of the last export and "
            "deletes its old sheet files, in every design you open with Replace Existing Files on.\n\n"
            "To keep earlier exports, turn off Replace Existing Files in Run Export's menu: each export then "
            "writes a new numbered set.")
        ok = box.addButton("Replace Automatically", QMessageBox.DestructiveRole)
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Cancel)
        box.exec()
        return box.clickedButton() is ok

    def _autoexport_triggered(self, on):
        if on and self.settings.replace_files and self.path and not self._confirm_auto_replace("Auto-Export"):
            self.act_autoexport.setChecked(False)

    def run_export(self, auto=False):
        """Write what's checked in Run Export's menu to the export destination (Auto-Export too)."""
        if not self.payload:
            return
        cut, asm, sheets = self._what()
        if not (cut or asm or sheets):
            msg = "Nothing to export: choose what in Run Export's menu"
            self._status(msg)
            if not auto:
                QMessageBox.information(self, "Run Export", msg + ".")
            return
        base = self._out_base()
        if self.settings.replace_files:
            if not auto and not self._confirm_replace(base):
                return
            replaced = sum(map(len, replaced_files(self.payload["sheets"], base, self.settings, cut, asm, sheets)))
        else:
            base = versioned_base(base)
            replaced = 0
        self._export_auto = auto
        self._export_files = []
        self._export_replaced = replaced
        if cut:
            try:
                self._export_files = export_all(self.payload["sheets"], base, self.settings)
            except Exception as e:
                QMessageBox.warning(self, "Export failed", str(e))
                return
        if asm or sheets:
            self._status("Writing STEP files…")
            self.requestStep.emit(base, self.settings.to_dict(), asm, sheets)
        else:
            self._export_finished()

    def _on_step_exported(self, files, error):
        if error:
            QMessageBox.warning(self, "STEP export failed", error)
        self._export_files = self._export_files + list(files)
        self._export_finished()

    def _export_finished(self):
        files = self._export_files
        if not files:
            return
        self._last_export = list(files)
        folder = short_path(os.path.dirname(files[0]))
        msg = f"{'Auto-exported' if self._export_auto else 'Exported'} {len(files)} file{'s' if len(files) != 1 else ''} to {folder}"
        if self._export_replaced:
            msg += f" (replaced {self._export_replaced} existing)"
        self._status(msg)

    def export_as(self):
        """Choose where to export and what (these become the design's export settings), then export."""
        if not self.payload:
            return
        machines = {getattr(sh, "process", "laser") for sh in self.payload["sheets"]}
        dlg = ExportDialog(self._out_base(), self._default_out_base(), self.settings, machines, self)
        if not dlg.exec():
            return
        if dlg.replace.isChecked() and not self.settings.replace_files and self.act_autoexport.isChecked() \
                and not self._confirm_auto_replace("Export As"):
            dlg.replace.setChecked(False)
        dlg.apply(self.settings)
        self.panel.load(self.settings)          # the formats are on the Laser and CNC tabs
        self._set_out_base(dlg.base)
        self._settings_edited()
        self._refresh_output()
        self.run_export()

    def reveal(self):
        files = self._last_export
        target = files[0] if files else self.path
        if not target:
            return
        system.reveal(target)

    # ------------------------------------------------------------------ misc
    def _settings_edited(self):
        """Settings or overrides changed: an open project is marked as edited (saved with
        Save Project), a plain model's sidecar is saved right away."""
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
        dlg = PreferencesDialog(self._default_settings(), self,
                                ask_replace=self.qs.value("ask_replace", True, type=bool))
        if not dlg.exec():
            return
        self.qs.setValue("ask_replace", dlg.ask_replace.isChecked())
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

    def show_about(self):
        box = QMessageBox(self)
        box.setWindowTitle("About VectorJoint")
        box.setIconPixmap(theme.logo("mark", 64))
        box.setText(f"<b>VectorJoint {__version__}</b>")
        box.setTextFormat(Qt.RichText)
        box.setInformativeText(
            "Finger joints and flat layouts for laser cutting and CNC routing, from 3D models.<br><br>"
            "Open source under the MIT license. Built with Qt (LGPL v3) and Open CASCADE "
            "(LGPL v2.1): see <a href='https://github.com/fluxor99232/vectorjoint/blob/main/"
            "THIRD-PARTY-NOTICES.md'>third-party notices</a>. The license texts are in the "
            "<i>licenses</i> folder that comes with the app.")
        box.setTextInteractionFlags(Qt.TextBrowserInteraction)
        for label in box.findChildren(QLabel):
            label.setOpenExternalLinks(True)
        box.exec()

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
        self.welcome_logo.setPixmap(theme.logo("lockup", 56))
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
