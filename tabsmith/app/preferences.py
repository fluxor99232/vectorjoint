"""Tabsmith ▸ Settings… (Preferences): app-wide settings and the defaults for new designs."""
from __future__ import annotations

from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QLabel, QPushButton, QVBoxLayout)

from ..settings import Settings
from .settingspanel import SettingsPanel, _dspin


class PreferencesDialog(QDialog):
    """Edits a copy of the defaults; ``result_settings()`` returns them after OK.

    ``cnc_above`` is app-wide: every design uses it to pre-select Laser or CNC
    for materials you haven't chosen yourself. Everything else applies to
    designs opened for the first time."""

    def __init__(self, defaults: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tabsmith Settings")
        self.resize(460, 720)
        self._defaults = defaults
        lay = QVBoxLayout(self)

        head = QLabel("<b>Machines</b>")
        lay.addWidget(head)
        form = QFormLayout()
        self.cnc_above = _dspin(0, 200, 0.5, 2)
        self.cnc_above.setToolTip(
            "Thicker materials are pre-selected for the CNC router, this thickness and thinner ones "
            "for the laser. Change it per material in the Materials tab.")
        self.cnc_above.setFixedWidth(130)
        form.setFieldGrowthPolicy(QFormLayout.FieldsStayAtSizeHint)
        form.addRow("CNC for materials thicker than", self.cnc_above)
        lay.addLayout(form)
        note = QLabel("Applies to every design, except materials you set to Laser or CNC yourself.")
        note.setWordWrap(True)
        note.setStyleSheet("color: palette(mid);")
        lay.addWidget(note)

        lay.addSpacing(8)
        lay.addWidget(QLabel("<b>Defaults for new designs</b>"))
        note = QLabel("Used the first time you open a STEP file. Designs you've opened before keep "
                      "their own settings.")
        note.setWordWrap(True)
        note.setStyleSheet("color: palette(mid);")
        lay.addWidget(note)
        self.panel = SettingsPanel(export_location=False)
        lay.addWidget(self.panel, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.btn_reset = QPushButton("Restore Built-in Defaults")
        buttons.addButton(self.btn_reset, QDialogButtonBox.ResetRole)
        self.btn_reset.clicked.connect(lambda: self._load(Settings()))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self._load(defaults)

    def _load(self, s: Settings):
        self.cnc_above.setValue(s.cnc_above)
        self.panel.load(s)

    def result_settings(self) -> Settings:
        s = Settings()
        self.panel.apply(s)
        s.cnc_above = float(self.cnc_above.value())
        return s
