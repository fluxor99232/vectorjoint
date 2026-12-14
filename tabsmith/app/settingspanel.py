"""Settings sidebar: every option of tabsmith.settings.Settings.

Shared joint settings on top, then a Laser and a CNC tab with each machine's
cutting, layout and output settings. Widgets are keyed by attribute path:
``finger_width`` on Settings, ``laser.kerf`` on Settings.laser, ``cnc.spacing``
on Settings.cnc."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QScrollArea, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from ..settings import Settings


def _dspin(lo, hi, step, decimals=2, suffix=" mm", special=None):
    w = QDoubleSpinBox()
    w.setRange(lo, hi)
    w.setSingleStep(step)
    w.setDecimals(decimals)
    w.setSuffix(suffix)
    w.setKeyboardTracking(False)
    if special:
        w.setSpecialValueText(special)
    w.setAlignment(Qt.AlignRight)
    return w


def _spin(lo, hi):
    w = QSpinBox()
    w.setRange(lo, hi)
    w.setKeyboardTracking(False)
    w.setAlignment(Qt.AlignRight)
    return w


def _line(placeholder=""):
    w = QLineEdit()
    w.setPlaceholderText(placeholder)
    w.setAlignment(Qt.AlignRight)
    return w


class ChoiceCheckBox(QCheckBox):
    """A checkbox for a setting stored as one of two strings."""

    def __init__(self, text, on, off):
        super().__init__(text)
        self.on, self.off = on, off

    def value(self):
        return self.on if self.isChecked() else self.off

    def set_value(self, v):
        self.setChecked(v == self.on)


class ColorButton(QPushButton):
    """A colour swatch with its hex code; click to pick another colour."""
    valueChanged = Signal(str)

    def __init__(self):
        super().__init__()
        self._value = "#000000"
        self.clicked.connect(self._pick)
        self.setCursor(Qt.PointingHandCursor)

    def value(self):
        return self._value

    def setValue(self, v):
        c = QColor(v)
        if not c.isValid():
            return
        self._value = c.name()
        text = "#ffffff" if c.lightness() < 140 else "#000000"
        self.setText(self._value.upper())
        self.setStyleSheet(f"QPushButton {{ background: {self._value}; color: {text}; border: 1px solid #888; "
                           f"border-radius: 4px; padding: 3px; font-family: Menlo, monospace; }}")

    def _pick(self):
        c = QColorDialog.getColor(QColor(self._value), self, "Layer Colour")
        if c.isValid() and c.name() != self._value:
            self.setValue(c.name())
            self.valueChanged.emit(self._value)


def _combo(items):
    w = QComboBox()
    for data, text in items:
        w.addItem(text, data)
    return w


# (attr, label, widget factory, tooltip)
JOINTS = ("Joints", [
    ("finger_width", "Finger width", lambda: _dspin(0, 500, 1, 1, special="Auto"),
     "Target finger length along the edge. Auto = 3 × material thickness (at least 6 mm)."),
    ("min_fingers", "Minimum fingers", lambda: _spin(1, 99),
     "Edges get at least this many fingers when they are long enough."),
    ("tab_width", "Tab width", lambda: _dspin(0, 500, 1, 1, special="Same as fingers"),
     "Length of tabs in tab-and-slot (T) joints."),
    ("clearance", "Finger clearance", lambda: _dspin(0, 2, 0.02, 2),
     "Extra gap on each side of every finger, along the edge. Use kerf for press-fit tuning."),
    ("halving_split", "Halving split", lambda: _dspin(0.1, 0.9, 0.05, 2, suffix=""),
     "Where cross-halving slots meet: 0.5 = half way."),
    ("split_style", "Split joints", lambda: _combo([("alternate", "Alternating tabs"),
                                                     ("shared", "Shared slots")]),
     "Where one part passes right through another (a raised bottom through a divider), the "
     "smaller one is cut in two halves.\n"
     "Alternating tabs: the halves take turns: every other slot holds a full-length tab of one half.\n"
     "Shared slots: every slot holds a tab of each half, each reaching to the middle of the other "
     "part (half the finger clearance is left as a gap between them)."),
    ("seam_joints", "Edge-to-edge joints", lambda: _combo([("dovetail", "Dovetail keys"), ("none", "None")]),
     "Two parts of the same thickness lying in one plane and meeting edge to edge (a panel made of "
     "two pieces) are joined by dovetail-shaped keys, like puzzle pieces. Keys only go where they "
     "keep clear of the seam's ends, other joints, holes and edges by at least a key's depth. All "
     "their corners are rounded: by the tool radius on the CNC, by about a third of the thickness "
     "on the laser. The key count and side can be changed per joint (Joints list: Flip); Leave as "
     "is turns them off for one seam."),
    ("dovetail_style", "Dovetail keys", lambda: _combo([("one_side", "All on one part"),
                                                        ("alternate", "Alternating")]),
     "All on one part (default): the bigger part gets all the keys and the other part only "
     "sockets, so its edge stays straight and parts nest closer on the sheet. Flip (Joints list) "
     "swaps the parts.\nAlternating: the keys take turns from one part into the other."),
    ("dovetail_depth", "Dovetail depth", lambda: _dspin(0, 500, 1, 1, special="Auto"),
     "How far a key reaches into the other part. Auto: 2.5 × thickness, at least 8 mm and 8 "
     "corner radii."),
    ("dovetail_width", "Dovetail width", lambda: _dspin(0, 500, 1, 1, special="Auto"),
     "Width of a key at its widest (its end); it narrows to 1/1.4 of that at the seam. "
     "Auto: 1.4 × depth."),
    ("corner_owner", "3-way corners go to", lambda: _combo([("largest", "Largest part"),
                                                            ("priority", "Part priority")]),
     "Where three parts meet, one of them keeps the corner cube."),
    ("extend_butt_joints", "Extend butt joints", lambda: QCheckBox("Plates that stop at a face"),
     "Shapr3D style: plates touching another plate's face are extended into it to form a joint."),
    ("thickness_tolerance", "Thickness tolerance", lambda: _dspin(0.001, 1, 0.01, 3),
     "How exactly faces must line up to count as one plate thickness."),
])


def _layout(m, bed):
    return ("Layout", [
        (f"{m}.sheet_width", "Sheet width", lambda: _dspin(10, 10000, 10, 0), f"{bed} width."),
        (f"{m}.sheet_height", "Sheet height", lambda: _dspin(0, 10000, 10, 0, special="Unlimited"),
         f"{bed} height. Unlimited = one long strip."),
        (f"{m}.spacing", "Part spacing", lambda: _dspin(0, 100, 0.5, 1),
         "Gap between parts." + (" Never less than the tool diameter." if m == "cnc" else "")),
        (f"{m}.margin", "Sheet margin", lambda: _dspin(0, 200, 0.5, 1), "Gap to the sheet edge."),
        (f"{m}.allow_rotation", "", lambda: QCheckBox("Rotate parts to fit"), ""),
        (f"{m}.group_by_thickness", "", lambda: QCheckBox("Separate sheets per thickness"), ""),
    ])


def _output(m):
    extra = [(f"{m}.inside_layer", "", lambda: QCheckBox("Inside cuts on their own layer"),
              "On: outlines on CUT_OUTSIDE, holes and slots on CUT_INSIDE, so CAM software can cut them "
              "as separate operations (e.g. inside first).\nOff: everything on one CUT layer.")] if m == "cnc" else []
    return ("Output", extra + [
        (f"{m}.output_format", "Format", lambda: _combo([("svg", "SVG"), ("dxf", "DXF"), ("both", "SVG + DXF")]),
         "One file per sheet. Names say what's on it, e.g. box_cut_laser_3mm_sheet1of2_750x460mm_5parts.svg"),
        (f"{m}.labels", "", lambda: QCheckBox("Engrave part names"), "Engrave layer with each part's name."),
        (f"{m}.label_height", "Label height", lambda: _dspin(1, 50, 0.5, 1), ""),
        (f"{m}.draw_sheet_outline", "", lambda: QCheckBox("Draw sheet outline"),
         "Sheet outline layer. In LightBurn or your CAM software, make sure it isn't cut."),
        (f"{m}.sheet_info", "", lambda: QCheckBox("Sheet info text"),
         "A line above each sheet saying what it is (machine, material, sheet number, size, parts), "
         "on its own INFO layer. For reference only: it lies outside the sheet. Don't cut or engrave it."),
    ])


def _colors(m):
    cuts = [(f"{m}.cut_color", "Outside cuts" if m == "cnc" else "Cuts", ColorButton,
             "Layer CUT_OUTSIDE: part outlines." if m == "cnc" else "Layer CUT: all cut lines.")]
    if m == "cnc":
        cuts.append((f"{m}.inside_color", "Inside cuts", ColorButton,
                     "Layer CUT_INSIDE: holes and slots, which CAM software cuts on the inside of the line."))
        cuts.append((f"{m}.drill_color", "Screw holes", ColorButton, "Layer DRILL: screw holes."))
        cuts.append((f"{m}.pocket_color", "Pockets", ColorButton,
                     "Layers POCKET_A_<depth>mm and POCKET_B_<depth>mm: pockets milled to that depth "
                     "from side A (facing up) or B (facing down)."))
    return ("Colours", cuts + [
        (f"{m}.engrave_color", "Part names", ColorButton, "Layer ENGRAVE."),
        (f"{m}.outline_color", "Sheet outline", ColorButton, "Layer SHEET."),
        (f"{m}.info_color", "Sheet info", ColorButton, "Layer INFO."),
    ])


LASER = [
    ("Cutting", [
        ("laser.kerf_in", "Kerf", lambda: ChoiceCheckBox("Compensate in Tabsmith", "tabsmith", "lightburn"),
         "Off: parts are exported at their true size and LightBurn's Kerf Offset "
         "(stored with your material settings) does the compensation.\n"
         "On: outlines are offset here by half the kerf; turn Kerf Offset off in LightBurn."),
        ("laser.kerf_table", "Kerf by thickness", lambda: _line("3: 0.1"),
         "Kerf per material thickness, as 'thickness: kerf', separated by commas, e.g. 3: 0.1, 6: 0.15"),
        ("laser.kerf", "Other thicknesses", lambda: _dspin(0, 1, 0.01, 3),
         "Kerf for thicknesses not in the table. Increase for a tighter fit."),
    ]),
    _layout("laser", "Laser bed or sheet"),
    _output("laser"),
    _colors("laser"),
]

CNC = [
    ("Cutting", [
        ("cnc.tool_diameter", "Tool diameter", lambda: _dspin(0.1, 50, 0.5, 3),
         "End mill diameter. Parts are spaced at least this far apart so the tool fits between "
         "them. Parts are exported at their true size: let your CAM software offset the tool path."),
        ("cnc.relief", "Corner reliefs", lambda: _combo([("dogbone", "Dogbone"), ("tbone", "T-bone"),
                                                        ("none", "None")]),
         "A round tool can't cut sharp inside corners, so fingers and tabs wouldn't seat. A relief "
         "removes a circle of the tool's size at each inside corner.\n"
         "Dogbone: diagonally into the corner.\n"
         "T-bone: along the shorter edge, so the longer wall stays straight.\n"
         "Slots narrower than the tool can't be cut at all: they're marked orange and listed in Issues."),
        ("cnc.relief_corners", "Relief at", lambda: _combo([("joints", "Joint corners"),
                                                           ("all", "All inside corners")]),
         "Joint corners: only where parts fit together; other cutouts keep rounded corners.\n"
         "All inside corners: every sharp inside corner, e.g. for square cutouts."),
    ]),
    ("Joints", [
        ("cnc.t_joints", "T-joints", lambda: _combo([("tabs", "Tabs and slots"), ("dado", "Hidden dado")]),
         "How a part whose edge ends on the face of a CNC part is joined to it.\n"
         "Tabs and slots: tabs go through slots cut in the other part.\n"
         "Hidden dado: the edge sits in a groove milled into the other part's face. The groove "
         "stops short of both ends of the joint, so it never reaches an edge or another joint and "
         "nothing shows from outside: the inserted part keeps a tongue in the middle and its "
         "shoulders sit on the face. Grooves go on the pocket layers; their corners get corner "
         "reliefs like any joint (T-bones stay out of sight).\n"
         "Joints where this doesn't work (the other part is cut on the laser, the groove would be "
         "narrower than the tool or run along an edge, the joint is too short) stay tabs and slots. "
         "Each joint can be changed in the Joints list."),
        ("cnc.dado_depth", "Dado depth", lambda: _dspin(5, 90, 1, 0, " %"),
         "Groove depth as a share of the grooved part's thickness. A third is common; deeper "
         "grooves hold better but weaken the grooved part."),
        ("cnc.dado_setback", "Dado setback", lambda: _dspin(0, 200, 1, 1),
         "How far tongue and groove stop short of each end of the joint, i.e. the material left "
         "between the groove and the edge. At least the tool radius plus 2 mm, so a corner relief "
         "never gets close to the edge."),
    ]),
    ("Screw holes", [
        ("cnc.screws", "", lambda: QCheckBox("Screw holes to hold parts down"),
         "Drill these first and screw the sheet to the spoilboard through them: every part stays "
         "held down after its outline is cut, without holding tabs. Holes go on their own DRILL layer.\n"
         "Every part gets 2 at diagonally opposite corners, so it can't turn while it's cut; big parts "
         "get more (see Max. distance to a screw). Parts too narrow for a hole "
         "are listed in Issues."),
        ("cnc.screw_diameter", "Drill diameter", lambda: _dspin(0.5, 20, 0.5, 2), "Diameter of the screw holes."),
        ("cnc.screw_margin", "Distance to cuts", lambda: _dspin(0, 100, 0.5, 1),
         "Minimum distance from a hole's edge to any cut: the outline, holes, slots. "
         "Leave room for the screw head or washer."),
        ("cnc.screw_reach", "Max. distance to a screw", lambda: _dspin(20, 5000, 10, 0),
         "No point of a part is farther than this from a screw. Parts up to about this size get "
         "just the 2 corner holes; longer or larger parts get more, spread evenly."),
    ]),
    _layout("cnc", "Stock sheet"),
    _output("cnc"),
    _colors("cnc"),
]


def get_attr(obj, path):
    for part in path.split("."):
        obj = getattr(obj, part)
    return obj


def set_attr(obj, path, value):
    *head, last = path.split(".")
    for part in head:
        obj = getattr(obj, part)
    setattr(obj, last, value)


class SettingsPanel(QScrollArea):
    changed = Signal()
    chooseOutput = Signal()
    resetOutput = Signal()

    def __init__(self, parent=None, export_location=True):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumWidth(330)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(12, 8, 12, 12)
        self.widgets = {}
        self._loading = False

        if export_location:
            lay.addWidget(self._head("Export to"))
            self.out_label = QLabel()
            self.out_label.setProperty("role", "secondary")
            self.out_label.setWordWrap(True)
            self.out_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            lay.addWidget(self.out_label)
            row = QHBoxLayout()
            self.btn_out = QPushButton("Choose…")
            self.btn_out.setToolTip("Where Export and Auto-Export write the cut files")
            self.btn_out.clicked.connect(self.chooseOutput)
            self.btn_out_reset = QPushButton("Next to STEP File")
            self.btn_out_reset.clicked.connect(self.resetOutput)
            row.addWidget(self.btn_out)
            row.addWidget(self.btn_out_reset)
            row.addStretch(1)
            lay.addLayout(row)
            self.set_output("", True)

        self._add_section(lay, *JOINTS)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        for name, sections in (("Laser", LASER), ("CNC", CNC)):
            page = QWidget()
            pl = QVBoxLayout(page)
            pl.setContentsMargins(0, 0, 0, 0)
            for title, fields in sections:
                self._add_section(pl, title, fields)
            pl.addStretch(1)
            self.tabs.addTab(page, name)
        lay.addSpacing(10)
        lay.addWidget(self.tabs)
        lay.addStretch(1)
        self.setWidget(inner)

    def _head(self, title):
        head = QLabel(title.upper())
        head.setProperty("role", "heading")     # colour from theme.py
        return head

    def _add_section(self, lay, title, fields):
        lay.addWidget(self._head(title))
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        form.setFieldGrowthPolicy(QFormLayout.FieldsStayAtSizeHint)
        for attr, label, factory, tip in fields:
            w = factory()
            if not isinstance(w, QCheckBox):
                w.setFixedWidth(130)
            if tip:
                w.setToolTip(tip)
            self.widgets[attr] = w
            form.addRow(label, w)
            self._connect(w)
        lay.addLayout(form)

    def set_output(self, text, is_default):
        """Show where the cut files go."""
        if not hasattr(self, "out_label"):
            return
        self.out_label.setText(text or "Open a design first")
        self.out_label.setToolTip(text)
        self.out_label.setProperty("role", "secondary" if is_default else "")
        self.out_label.style().unpolish(self.out_label)
        self.out_label.style().polish(self.out_label)
        self.btn_out.setEnabled(bool(text))
        self.btn_out_reset.setEnabled(bool(text) and not is_default)

    def label_machines(self, used: dict):
        """Tab titles name the thicknesses each machine cuts, e.g. 'Laser · 3 mm'."""
        for i, proc in enumerate(("laser", "cnc")):
            name = ("Laser", "CNC")[i]
            self.tabs.setTabText(i, f"{name} · {used[proc]}" if used.get(proc) else name)

    def show_machine(self, process):
        self.tabs.setCurrentIndex(1 if process == "cnc" else 0)

    def _connect(self, w):
        if isinstance(w, ColorButton):
            w.valueChanged.connect(self._emit)
        elif isinstance(w, QCheckBox):
            w.toggled.connect(self._emit)
        elif isinstance(w, QLineEdit):
            w.editingFinished.connect(self._emit)
        elif isinstance(w, QComboBox):
            w.currentIndexChanged.connect(self._emit)
        else:
            w.valueChanged.connect(self._emit)

    def _sync_enabled(self):
        own = self.widgets["laser.kerf_in"].isChecked()
        self.widgets["laser.kerf_table"].setEnabled(own)
        self.widgets["laser.kerf"].setEnabled(own)
        for m in ("laser", "cnc"):
            self.widgets[f"{m}.label_height"].setEnabled(self.widgets[f"{m}.labels"].isChecked())
        self.widgets["cnc.inside_color"].setEnabled(self.widgets["cnc.inside_layer"].isChecked())
        screws = self.widgets["cnc.screws"].isChecked()
        for k in ("screw_diameter", "screw_margin", "screw_reach", "drill_color"):
            self.widgets[f"cnc.{k}"].setEnabled(screws)

    def _emit(self, *_):
        self._sync_enabled()
        if not self._loading:
            self.changed.emit()

    def load(self, s: Settings):
        self._loading = True
        try:
            for attr, w in self.widgets.items():
                v = get_attr(s, attr)
                if isinstance(w, ColorButton):
                    w.setValue(v)
                elif isinstance(w, ChoiceCheckBox):
                    w.set_value(v)
                elif isinstance(w, QCheckBox):
                    w.setChecked(bool(v))
                elif isinstance(w, QLineEdit):
                    w.setText(str(v))
                elif isinstance(w, QComboBox):
                    i = w.findData(v)
                    w.setCurrentIndex(max(0, i))
                else:
                    w.setValue(v)
        finally:
            self._loading = False
        self._sync_enabled()

    def apply(self, s: Settings):
        for attr, w in self.widgets.items():
            if isinstance(w, ColorButton):
                v = w.value()
            elif isinstance(w, ChoiceCheckBox):
                v = w.value()
            elif isinstance(w, QCheckBox):
                v = w.isChecked()
            elif isinstance(w, QLineEdit):
                v = w.text().strip()
            elif isinstance(w, QComboBox):
                v = w.currentData()
            elif isinstance(w, QSpinBox):
                v = int(w.value())
            else:
                v = float(w.value())
            set_attr(s, attr, v)
