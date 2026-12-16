"""Settings… (VectorJoint ▸ Settings… on macOS, Edit ▸ Settings… elsewhere): app-wide settings and the defaults for new designs."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QLabel, QPushButton, QVBoxLayout

from ..settings import Settings
from .settingspanel import SettingsPanel


class PreferencesDialog(QDialog):
    """Edits a copy of the defaults; ``result_settings()`` returns them after OK.

    ``cnc_above`` (General ▸ Reading the model) is app-wide: every design uses
    it to pre-select Laser or CNC for materials you haven't chosen yourself.
    Everything else applies to designs opened for the first time."""

    def __init__(self, defaults: Settings, parent=None, ask_replace: bool = True):
        super().__init__(parent)
        self.setWindowTitle("VectorJoint Settings")
        self.resize(460, 720)
        self._defaults = defaults
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<b>Defaults for new designs</b>"))
        note = QLabel("Used the first time you load a model. Designs you've opened before keep "
                      "their own settings. Cut on CNC above applies to every design.")
        note.setWordWrap(True)
        note.setProperty("role", "secondary")
        lay.addWidget(note)
        self.panel = SettingsPanel()
        lay.addWidget(self.panel, 1)
        self.ask_replace = QCheckBox("Ask before Run Export replaces existing files")
        self.ask_replace.setChecked(ask_replace)
        self.ask_replace.setToolTip("With Replace Existing Files on (Run Export's menu), say which files are "
                                    "overwritten or deleted, and wait for OK")
        lay.addWidget(self.ask_replace)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.btn_reset = QPushButton("Restore Built-in Defaults")
        buttons.addButton(self.btn_reset, QDialogButtonBox.ResetRole)
        self.btn_reset.clicked.connect(lambda: self._load(Settings()))
        self._base = defaults
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self._load(defaults)

    def _load(self, s: Settings):
        self._base = s
        self.panel.load(s)

    def result_settings(self) -> Settings:
        # settings not in the panel (what Run Export writes) are kept
        s = Settings.from_dict(self._base.to_dict())
        self.panel.apply(s)
        return s
