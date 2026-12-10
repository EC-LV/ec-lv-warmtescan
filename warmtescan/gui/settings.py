"""Instellingen van het programma (per gebruiker bewaard), met de protocolwaarden als standaard."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from .. import protocol

UI_SCALES = (("Normaal (100%)", 1.0), ("Groter (125%)", 1.25), ("Groot (150%)", 1.5))
GAP_MIN, GAP_MAX = 5, 240


def qs() -> QSettings:
    return QSettings("EC-LV", "Warmtescan")


def _get(key, default, typ):
    try:
        v = qs().value(key, default)
        return typ(v) if v not in (None, "") else default
    except (TypeError, ValueError):
        return default


def default_root() -> Path:
    return Path.home() / "Documents" / "EC-LV Warmtescans"


def session_gap() -> int:
    return max(GAP_MIN, min(GAP_MAX, _get("session_gap_minutes", protocol.SESSION_GAP_MINUTES, int)))


def camera_clock() -> str:
    v = _get("camera_clock", protocol.CAMERA_CLOCK_DEFAULT, str)
    return v if v in protocol.CAMERA_CLOCK_OPTIONS else protocol.CAMERA_CLOCK_DEFAULT


def default_coaches() -> str:
    return _get("coaches", "", str)


def default_place() -> str:
    return _get("default_place", "Leidschendam", str)


def storage_root() -> Path:
    return Path(_get("storage_root", str(default_root()), str))


def auto_update_check() -> bool:
    return str(_get("auto_update_check", "true", str)).lower() in ("true", "1", "yes")


def ui_scale() -> float:
    return _get("ui_scale", 1.0, float)


def huischeck_key() -> str:
    return _get("huischeck_key", "", str)


class SettingsDialog(QDialog):
    """Bestand › Instellingen. Geeft via .scale_changed door of het programma moet herstarten."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Instellingen")
        self.setMinimumWidth(560)
        self.scale_changed = False
        lay = QVBoxLayout(self)
        form = QFormLayout()

        self.gap = QSpinBox()
        self.gap.setRange(GAP_MIN, GAP_MAX)
        self.gap.setSingleStep(5)
        self.gap.setSuffix(" minuten")
        self.gap.setValue(session_gap())
        form.addRow("Nieuw huis na een pauze van:", self.gap)
        form.addRow("", self._hint(f"Bij het importeren begint een nieuw huis als er langer dan deze tijd tussen twee "
                                   f"opnames zit. Protocol: {protocol.SESSION_GAP_MINUTES} minuten. "
                                   "Je kunt het ook per import aanpassen."))

        self.clock = QComboBox()
        for k, v in protocol.CAMERA_CLOCK_OPTIONS.items():
            self.clock.addItem(v, k)
        self.clock.setCurrentIndex(max(0, self.clock.findData(camera_clock())))
        form.addRow("Cameraklok staat op:", self.clock)
        form.addRow("", self._hint("Standaard voor nieuwe imports; per project aan te passen in stap 1."))

        self.coaches = QLineEdit(default_coaches())
        self.coaches.setPlaceholderText("bijv. Jan Jansen, Petra de Vries (leeg = niets voorinvullen)")
        form.addRow("Energiecoaches:", self.coaches)
        form.addRow("", self._hint("Wordt bij het importeren voorgesteld. Pas je de namen daar aan, dan onthoudt het "
                                   "programma de nieuwe namen voor de volgende keer."))

        self.place = QLineEdit(default_place())
        form.addRow("Standaard plaats:", self.place)

        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        self.root = QLineEdit(str(storage_root()))
        b = QPushButton("Bladeren…")
        b.clicked.connect(self._browse)
        rl.addWidget(self.root, 1)
        rl.addWidget(b)
        form.addRow("Opslagmap projecten:", row)

        self.key = QLineEdit(huischeck_key())
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("leeg = Huischeck niet gebruiken")
        if protocol.SHOW_HUISCHECK:
            form.addRow("Sleutel Huischeck:", self.key)

        self.cb_updates = QCheckBox("Bij het starten (hooguit eens per dag) kijken of er een nieuwe versie is")
        self.cb_updates.setChecked(auto_update_check())
        form.addRow("Updates:", self.cb_updates)

        self.scale = QComboBox()
        cur = ui_scale()
        for label, f in UI_SCALES:
            self.scale.addItem(label, f)
        self.scale.setCurrentIndex(min(range(len(UI_SCALES)), key=lambda i: abs(UI_SCALES[i][1] - cur)))
        form.addRow("Grootte programma:", self.scale)
        form.addRow("", self._hint("Vergroot tekst, knoppen en beelden. Werkt na herstarten; het rapport verandert niet."))
        lay.addLayout(form)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults)
        bb.button(QDialogButtonBox.Ok).setText("Opslaan")
        bb.button(QDialogButtonBox.Cancel).setText("Annuleren")
        bb.button(QDialogButtonBox.RestoreDefaults).setText("Protocolwaarden")
        bb.button(QDialogButtonBox.RestoreDefaults).clicked.connect(self._defaults)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    @staticmethod
    def _hint(text):
        lb = QLabel(text)
        lb.setWordWrap(True)
        lb.setStyleSheet("color:#5f6b73")
        return lb

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Map waarin projecten worden opgeslagen", self.root.text())
        if d:
            self.root.setText(d)

    def _defaults(self):
        self.gap.setValue(protocol.SESSION_GAP_MINUTES)
        self.clock.setCurrentIndex(max(0, self.clock.findData(protocol.CAMERA_CLOCK_DEFAULT)))

    def _save(self):
        s = qs()
        s.setValue("session_gap_minutes", int(self.gap.value()))
        s.setValue("camera_clock", self.clock.currentData())
        s.setValue("auto_update_check", "true" if self.cb_updates.isChecked() else "false")
        s.setValue("coaches", self.coaches.text().strip())
        s.setValue("default_place", self.place.text().strip())
        if self.root.text().strip():
            s.setValue("storage_root", self.root.text().strip())
        s.setValue("huischeck_key", self.key.text().strip())
        new = float(self.scale.currentData())
        self.scale_changed = abs(new - ui_scale()) > 0.01
        s.setValue("ui_scale", new)
        s.sync()
        self.accept()
