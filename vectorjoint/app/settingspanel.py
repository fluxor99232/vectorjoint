"""Settings sidebar: every option of vectorjoint.settings.Settings.

Three tabs: General (joints and how the model is read, whatever machine cuts
it), Laser and CNC (each machine's cutting, layout and output settings).
Sections fold open and closed; which ones are open is remembered. Widgets are
keyed by attribute path: ``finger_width`` on Settings, ``laser.kerf`` on
Settings.laser, ``cnc.spacing`` on Settings.cnc."""
from __future__ import annotations

from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QLabel,
                               QLineEdit, QPushButton, QScrollArea, QSpinBox, QTabWidget, QToolButton, QVBoxLayout,
                               QWidget)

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


LABEL_WIDTH = 140      # one label column and one field width for every section, so they line up
FIELD_WIDTH = 140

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
    ("split_style", "Split joints", lambda: _combo([("auto", "Automatic"),
                                                     ("alternate", "Alternating tabs"),
                                                     ("shared", "Shared slots")]),
     "Where one part passes right through another (a raised bottom through a divider), the "
     "smaller one is cut in two halves.\n"
     "Automatic: alternating tabs where each half gets at least two tabs, otherwise shared slots "
     "(a half held by a single tab would wobble).\n"
     "Alternating tabs: the halves take turns: every other slot holds a full-length tab of one half.\n"
     "Shared slots: every slot holds a tab of each half, each reaching to the middle of the other "
     "part (half the finger clearance is left as a gap between them)."),
    ("angled_ends", "Angled fingers", lambda: _combo([("full", "Fill the slot"), ("flush", "Flush")]),
     "Where parts meet at an angle (not 90°), the laser and the CNC still cut square to the "
     "sheet, so slots are made wide enough for the slanted fingers and tabs, and shoulders are "
     "set back: small gaps are left, so glue these joints.\n"
     "Fill the slot: the end of each finger or tab reaches all the way through the other part, "
     "so one corner sticks out past its far face. Where that corner would hit another part, the "
     "finger is made flush instead.\n"
     "Flush: nothing sticks out; a small wedge of the slot stays empty.\n"
     "Split parts always fill the slot, up to the other half."),
    ("corner_owner", "3-way corners go to", lambda: _combo([("largest", "Largest part"),
                                                            ("priority", "Part priority")]),
     "Where three parts meet, one of them keeps the corner cube."),
])

EDGES = ("Edge-to-edge", [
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
])

READING = ("Reading the model", [
    ("extend_butt_joints", "Butt joints", lambda: QCheckBox("Extend into the face"),
     "For plates modelled butting: plates touching another plate's face are extended into it to form a joint."),
    ("thickness_tolerance", "Thickness tolerance", lambda: _dspin(0.001, 1, 0.01, 3),
     "How exactly faces must line up to count as one plate thickness."),
    ("cnc_above", "Cut on CNC above", lambda: _dspin(0, 200, 0.5, 2),
     "Materials thicker than this are cut on the CNC router, this thickness and thinner ones on "
     "the laser, unless you choose a machine for a material in the Materials tab.\n"
     "Applies to every design, not just this one."),
])

GENERAL = [JOINTS, EDGES, READING]


def _layout(m, bed):
    return ("Layout", [
        (f"{m}.sheet_width", "Sheet width", lambda: _dspin(10, 10000, 10, 0), f"{bed} width."),
        (f"{m}.sheet_height", "Sheet height", lambda: _dspin(0, 10000, 10, 0, special="Unlimited"),
         f"{bed} height. Unlimited = one long strip."),
        (f"{m}.spacing", "Part spacing", lambda: _dspin(0, 100, 0.5, 1),
         "Gap between parts." + (" Never less than the tool diameter." if m == "cnc" else "")),
        (f"{m}.margin", "Sheet margin", lambda: _dspin(0, 200, 0.5, 1), "Gap to the sheet edge."),
        (f"{m}.allow_rotation", "Rotation", lambda: QCheckBox("Rotate parts to fit"), ""),
        (f"{m}.group_by_thickness", "Sheets", lambda: QCheckBox("One set per thickness"), "Separate sheets for each material thickness."),
    ])


def _output(m):
    extra = [(f"{m}.inside_layer", "Inside cuts", lambda: QCheckBox("On their own layer"),
              "On: outlines on CUT_OUTSIDE, holes and slots on CUT_INSIDE, so CAM software can cut them "
              "as separate operations (e.g. inside first).\nOff: everything on one CUT layer.")] if m == "cnc" else []
    return ("Cut files", extra + [
        (f"{m}.output_format", "Format", lambda: _combo([("svg", "SVG"), ("dxf", "DXF"), ("both", "SVG + DXF")]),
         "One file per sheet. Names say what's on it, e.g. box_cut_laser_3mm_sheet1of2_750x460mm_5parts.svg"),
        (f"{m}.labels", "Part names", lambda: QCheckBox("Engrave them"), "Engrave layer with each part's name."),
        (f"{m}.label_height", "Label height", lambda: _dspin(1, 50, 0.5, 1), ""),
        (f"{m}.draw_sheet_outline", "Sheet outline", lambda: QCheckBox("Draw it"),
         "Sheet outline layer. In your laser or CAM software, make sure it isn't cut."),
        (f"{m}.sheet_info", "Sheet info", lambda: QCheckBox("Add a line of text"),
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
        ("laser.kerf_in", "Kerf compensation", lambda: ChoiceCheckBox("Offset by half the kerf", "vectorjoint", "software"),
         "On: outlines (and holes) are offset by half the kerf, so parts come out at their true "
         "size. Leave it off if your laser software compensates the kerf itself."),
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
        ("cnc.screws", "Screw holes", lambda: QCheckBox("To hold parts down"),
         "Drill these first and screw the sheet to the spoilboard through them: every part stays "
         "held down after its outline is cut, without holding tabs. Holes go on their own DRILL layer.\n"
         "Every part gets 2 at diagonally opposite corners, so it can't turn while it's cut; big parts "
         "get more (see Max. distance to a screw). Parts too narrow for a hole "
         "are listed in Issues."),
        ("cnc.screw_diameter", "Drill diameter", lambda: _dspin(0.5, 20, 0.5, 2), "Diameter of the screw holes."),
        ("cnc.screw_margin", "Distance to cuts", lambda: _dspin(0, 100, 0.5, 1),
         "Minimum distance from a hole's edge to any cut: the outline, holes, slots. "
         "Leave room for the screw head or washer."),
        ("cnc.screw_reach", "Max. distance", lambda: _dspin(20, 5000, 10, 0),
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


class Section(QWidget):
    """A heading that folds its fields open and closed; remembers its state."""

    def __init__(self, title, key, open_default=True, parent=None):
        super().__init__(parent)
        self.key = key
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.button = QToolButton()
        self.button.setText(title.upper())
        self.button.setCheckable(True)
        self.button.setAutoRaise(True)
        self.button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.button.setProperty("role", "heading")      # colour from theme.py
        self.button.setCursor(Qt.PointingHandCursor)
        self.body = QWidget()
        self.form = QFormLayout(self.body)
        self.form.setContentsMargins(0, 2, 0, 8)
        self.form.setLabelAlignment(Qt.AlignRight)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldsStayAtSizeHint)
        lay.addWidget(self.button)
        lay.addWidget(self.body)
        is_open = QSettings("VectorJoint", "VectorJoint").value(f"panel/{key}", open_default, type=bool)
        self.button.setChecked(is_open)
        self._show(is_open)
        self.button.toggled.connect(self._toggled)

    def _show(self, on):
        self.button.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
        self.body.setVisible(on)

    def _toggled(self, on):
        self._show(on)
        QSettings("VectorJoint", "VectorJoint").setValue(f"panel/{self.key}", on)

    def is_open(self):
        return self.button.isChecked()

    def set_open(self, on):
        self.button.setChecked(on)


CLOSED = {"Edge-to-edge", "Reading the model", "Cut files", "Colours"}   # rarely changed: folded at first
HINTS = {
    "General": "Applies to the whole design, whatever machine cuts it.",
    "Laser": "Applies to parts cut on the laser.",
    "CNC": "Applies to parts cut on the CNC router.",
}


class SettingsPanel(QScrollArea):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumWidth(340)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(12, 8, 12, 12)
        self.widgets = {}
        self.sections: dict[str, Section] = {}
        self.hints: dict[str, QLabel] = {}
        self._loading = False

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        for name, sections in (("General", GENERAL), ("Laser", LASER), ("CNC", CNC)):
            page = QWidget()
            pl = QVBoxLayout(page)
            pl.setContentsMargins(0, 6, 0, 0)
            pl.setSpacing(0)
            hint = QLabel(HINTS[name])
            hint.setProperty("role", "secondary")
            hint.setWordWrap(True)
            hint.setContentsMargins(2, 0, 2, 6)
            self.hints[name] = hint
            pl.addWidget(hint)
            for title, fields in sections:
                pl.addWidget(self._add_section(f"{name}/{title}", title, fields))
            pl.addStretch(1)
            self.tabs.addTab(page, name)
        lay.addWidget(self.tabs)
        lay.addStretch(1)
        self.setWidget(inner)

    def _add_section(self, key, title, fields):
        sec = Section(title, key, open_default=title not in CLOSED)
        self.sections[key] = sec
        for attr, label, factory, tip in fields:
            w = factory()
            if not isinstance(w, QCheckBox):
                w.setFixedWidth(FIELD_WIDTH)
            if tip:
                w.setToolTip(tip)
            lab = QLabel(label)
            lab.setFixedWidth(LABEL_WIDTH)
            lab.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            lab.setBuddy(w)
            self.widgets[attr] = w
            sec.form.addRow(lab, w)
            self._connect(w)
        return sec

    def label_machines(self, used: dict):
        """Say which thicknesses each machine cuts, under its tab: e.g. {'laser': '3 mm', 'cnc': ''}."""
        for proc, name, what in (("laser", "Laser", "laser"), ("cnc", "CNC", "CNC router")):
            if used.get(proc):
                self.hints[name].setText(f"Applies to parts cut on the {what}: {used[proc]}.")
            else:
                self.hints[name].setText(HINTS[name] + " (None in this design.)" if used else HINTS[name])

    def show_machine(self, process):
        self.tabs.setCurrentIndex(2 if process == "cnc" else 1)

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
