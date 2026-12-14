"""Settings sidebar: every option of tabsmith.settings.Settings."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QLabel, QLineEdit,
                               QScrollArea, QSpinBox, QVBoxLayout, QWidget)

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


# (attr, label, widget factory, tooltip)
SECTIONS = [
    ("Joints", [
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
        ("corner_owner", "3-way corners go to", lambda: _combo([("largest", "Largest part"),
                                                                ("priority", "Part priority")]),
         "Where three parts meet, one of them keeps the corner cube."),
        ("extend_butt_joints", "Extend butt joints", lambda: QCheckBox("Plates that stop at a face"),
         "Shapr3D style: plates touching another plate's face are extended into it to form a joint."),
    ]),
    ("Cutting", [
        ("kerf_in", "Kerf compensation", lambda: _combo([("lightburn", "In LightBurn"),
                                                         ("tabsmith", "In Tabsmith")]),
         "In LightBurn: parts are exported at their true size and LightBurn's Kerf Offset "
         "(stored with your material settings) does the compensation.\n"
         "In Tabsmith: outlines are offset here; turn Kerf Offset off in LightBurn."),
        ("kerf_table", "Kerf by thickness", lambda: _line("3: 0.1"),
         "Kerf per material thickness, as 'thickness: kerf', separated by commas, e.g. 3: 0.1, 6: 0.15"),
        ("kerf", "Other thicknesses", lambda: _dspin(0, 1, 0.01, 3),
         "Kerf for thicknesses not in the table. Increase for a tighter fit."),
        ("thickness_tolerance", "Thickness tolerance", lambda: _dspin(0.001, 1, 0.01, 3),
         "How exactly faces must line up to count as one plate thickness."),
    ]),
    ("Layout", [
        ("sheet_width", "Sheet width", lambda: _dspin(10, 5000, 10, 0), "Laser bed or sheet width."),
        ("sheet_height", "Sheet height", lambda: _dspin(0, 5000, 10, 0, special="Unlimited"),
         "Laser bed or sheet height. Unlimited = one long strip."),
        ("spacing", "Part spacing", lambda: _dspin(0, 100, 0.5, 1), "Gap between parts."),
        ("margin", "Sheet margin", lambda: _dspin(0, 100, 0.5, 1), "Gap to the sheet edge."),
        ("allow_rotation", "", lambda: QCheckBox("Rotate parts to fit"), ""),
        ("group_by_thickness", "", lambda: QCheckBox("Separate sheets per thickness"), ""),
    ]),
    ("Output", [
        ("output_format", "Format", lambda: _combo([("svg", "SVG"), ("dxf", "DXF"), ("both", "SVG + DXF")]), ""),
        ("labels", "", lambda: QCheckBox("Engrave part names"), "Blue engrave layer with each part's name."),
        ("label_height", "Label height", lambda: _dspin(1, 50, 0.5, 1), ""),
        ("draw_sheet_outline", "", lambda: QCheckBox("Draw sheet outline"),
         "Grey outline layer. In LightBurn, switch that layer's Output off so it isn't cut."),
        ("file_per_sheet", "", lambda: QCheckBox("One file per sheet"), ""),
    ]),
]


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


def _combo(items):
    w = QComboBox()
    for data, text in items:
        w.addItem(text, data)
    return w


class SettingsPanel(QScrollArea):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumWidth(310)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(12, 8, 12, 12)
        self.widgets = {}
        self._loading = False
        for title, fields in SECTIONS:
            head = QLabel(title.upper())
            head.setStyleSheet("font-weight: 600; color: palette(mid); font-size: 11px; margin-top: 10px;")
            lay.addWidget(head)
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
        lay.addStretch(1)
        self.setWidget(inner)

    def _connect(self, w):
        if isinstance(w, QCheckBox):
            w.toggled.connect(self._emit)
        elif isinstance(w, QLineEdit):
            w.editingFinished.connect(self._emit)
        elif isinstance(w, QComboBox):
            w.currentIndexChanged.connect(self._emit)
        else:
            w.valueChanged.connect(self._emit)

    def _sync_enabled(self):
        own = self.widgets["kerf_in"].currentData() == "tabsmith"
        self.widgets["kerf_table"].setEnabled(own)
        self.widgets["kerf"].setEnabled(own)

    def _emit(self, *_):
        self._sync_enabled()
        if not self._loading:
            self.changed.emit()

    def load(self, s: Settings):
        self._loading = True
        try:
            for attr, w in self.widgets.items():
                v = getattr(s, attr)
                if isinstance(w, QCheckBox):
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
            if isinstance(w, QCheckBox):
                setattr(s, attr, w.isChecked())
            elif isinstance(w, QLineEdit):
                setattr(s, attr, w.text().strip())
            elif isinstance(w, QComboBox):
                setattr(s, attr, w.currentData())
            elif isinstance(w, QSpinBox):
                setattr(s, attr, int(w.value()))
            else:
                setattr(s, attr, float(w.value()))
