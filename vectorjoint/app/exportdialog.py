"""File ▸ Export As…: where the export goes and what it writes.

Like Save As, the choices become the design's export settings: Run Export and
Auto-Export use them from then on."""
from __future__ import annotations

import os

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget)

from ..settings import PROCESS_NAMES

FORMATS = [("svg", "SVG"), ("dxf", "DXF"), ("both", "SVG + DXF")]


def short_path(path: str) -> str:
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home + os.sep) else path


def _note(text):
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setProperty("role", "secondary")
    return lab


class ExportDialog(QDialog):
    def __init__(self, base: str, default_base: str, settings, machines, parent=None):
        """``base``: the output base path (no extension); ``default_base``: next to the model;
        ``machines``: the machines that cut something in this design ('laser', 'cnc')."""
        super().__init__(parent)
        self.setWindowTitle("Export As")
        self.setMinimumWidth(500)
        self.base = base
        self._default = default_base
        lay = QVBoxLayout(self)

        lay.addWidget(QLabel("<b>Export to</b>"))
        row = QHBoxLayout()
        self.where = QLabel()
        self.where.setWordWrap(True)
        row.addWidget(self.where, 1)
        self.btn_choose = QPushButton("Choose…")
        self.btn_choose.clicked.connect(self._choose)
        self.btn_default = QPushButton("Next to the Model")
        self.btn_default.clicked.connect(lambda: self._set_base(self._default))
        row.addWidget(self.btn_choose)
        row.addWidget(self.btn_default)
        lay.addLayout(row)

        lay.addSpacing(8)
        lay.addWidget(QLabel("<b>What to export</b>"))
        self.cut_files = QCheckBox("Cut files, one per sheet")
        self.cut_files.setChecked(settings.export_cut_files)
        lay.addWidget(self.cut_files)
        formats = QWidget()
        fl = QFormLayout(formats)
        fl.setContentsMargins(24, 0, 0, 4)
        self.formats = {}
        for proc in ("laser", "cnc"):
            combo = QComboBox()
            for value, text in FORMATS:
                combo.addItem(text, value)
            combo.setCurrentIndex(max(0, combo.findData(settings.machine(proc).output_format)))
            self.formats[proc] = combo
            if proc in machines:
                fl.addRow(f"{PROCESS_NAMES[proc]}:", combo)
            else:
                combo.hide()
        lay.addWidget(formats)
        self.cut_files.toggled.connect(formats.setEnabled)
        formats.setEnabled(self.cut_files.isChecked())
        self.assembled = QCheckBox("Model, assembled (STEP)")
        self.assembled.setChecked(settings.export_assembled)
        self.assembled.setToolTip("The finished parts where they are in the design, in one STEP file")
        lay.addWidget(self.assembled)
        self.sheet_models = QCheckBox("Model, laid out per sheet (STEP)")
        self.sheet_models.setChecked(settings.export_sheet_models)
        self.sheet_models.setToolTip("One STEP file per sheet, with the finished parts where they lie on it")
        lay.addWidget(self.sheet_models)

        lay.addSpacing(8)
        self.replace = QCheckBox("Replace existing files")
        self.replace.setChecked(settings.replace_files)
        lay.addWidget(self.replace)
        self.replace_note = _note("")
        self.replace_note.setContentsMargins(24, 0, 0, 0)
        lay.addWidget(self.replace_note)
        self.replace.toggled.connect(self._update)

        lay.addSpacing(8)
        lay.addWidget(_note("These choices are kept with the design: Run Export and Auto-Export use them too."))

        self.buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.btn_export = self.buttons.addButton("Export", QDialogButtonBox.AcceptRole)
        self.btn_export.setDefault(True)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        for cb in (self.cut_files, self.assembled, self.sheet_models):
            cb.toggled.connect(self._update)
        self._set_base(base)

    def _set_base(self, base):
        self.base = os.path.splitext(base)[0]
        default = os.path.normpath(self.base) == os.path.normpath(self._default)
        self.where.setText(short_path(self.base) + (" (next to the model)" if default else ""))
        self.where.setToolTip(self.base)
        self.btn_default.setEnabled(not default)
        self._update()

    def _choose(self):
        p, _ = QFileDialog.getSaveFileName(self, "Export To", self.base, "All files (*)",
                                           options=QFileDialog.DontConfirmOverwrite)
        if p:
            self._set_base(p)

    def _update(self, *_):
        name = os.path.basename(self.base)
        if self.replace.isChecked():
            self.replace_note.setText(f"Overwrites the files of an earlier export named {name}… and deletes "
                                      "its old sheet files, so a sheet that no longer exists can't be cut "
                                      "by mistake.")
        else:
            self.replace_note.setText(f"Existing files are never touched: if there are any, a new numbered "
                                      f"set is written ({name}_v2…, {name}_v3…).")
        self.btn_export.setEnabled(self.cut_files.isChecked() or self.assembled.isChecked()
                                   or self.sheet_models.isChecked())

    def apply(self, settings):
        """Store the choices in ``settings`` (the destination is ``self.base``)."""
        settings.export_cut_files = self.cut_files.isChecked()
        settings.export_assembled = self.assembled.isChecked()
        settings.export_sheet_models = self.sheet_models.isChecked()
        settings.replace_files = self.replace.isChecked()
        for proc, combo in self.formats.items():
            settings.machine(proc).output_format = combo.currentData()
