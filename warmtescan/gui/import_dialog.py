"""Importeren van een map of SD-kaart, verdeeld in huizen op basis van opnametijd."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox, QHeaderView, QLabel,
                               QLineEdit, QMessageBox, QProgressDialog, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QFormLayout, QHBoxLayout, QSpinBox)

from .. import protocol
from ..project import TZ, create_project, group_sessions, scan_folder


def progress_dialog(parent, title: str) -> tuple[QProgressDialog, callable]:
    dlg = QProgressDialog(title, None, 0, 100, parent)
    dlg.setWindowModality(Qt.WindowModal)
    dlg.setMinimumDuration(0)
    dlg.setAutoClose(False)
    dlg.setValue(0)

    def cb(i, n, msg):
        dlg.setMaximum(max(n, 1))
        dlg.setValue(min(i, max(n, 1)))
        dlg.setLabelText(msg)
        QApplication.processEvents()

    return dlg, cb


class ImportDialog(QDialog):
    def __init__(self, folder: Path, storage_root: Path, default_coaches: str, parent=None,
                 gap_minutes: int = protocol.SESSION_GAP_MINUTES, clock: str = protocol.CAMERA_CLOCK_DEFAULT,
                 place: str = "Leidschendam"):
        super().__init__(parent)
        self.setWindowTitle("Beelden importeren")
        self.resize(820, 480)
        self.storage_root = storage_root
        self.folder = folder
        self.clock = clock
        self.created = []

        dlg, cb = progress_dialog(self, "Beelden inlezen…")
        self.items = scan_folder(folder, progress=cb, clock=clock)
        dlg.close()
        self.groups = []
        bad = [it for it in self.items if it.error and it.error != "geen FLIR-bestand"]

        lay = QVBoxLayout(self)
        self.info = QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        gap_row = QHBoxLayout()
        gap_row.addWidget(QLabel("Nieuw huis na een pauze van"))
        self.gap = QSpinBox()
        self.gap.setRange(5, 240)
        self.gap.setSingleStep(5)
        self.gap.setSuffix(" minuten")
        self.gap.setValue(int(gap_minutes))
        self.gap.valueChanged.connect(self._regroup)
        gap_row.addWidget(self.gap)
        gap_row.addStretch(1)
        lay.addLayout(gap_row)
        if bad:
            w = QLabel(f"<span style='color:#9a6400'>{len(bad)} bestand(en) zonder bruikbare meetgegevens: "
                       + ", ".join(it.path.name for it in bad[:8]) + ("…" if len(bad) > 8 else "") + "</span>")
            w.setWordWrap(True)
            lay.addWidget(w)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Importeren", "Datum", "Tijd", "Beelden", "Adres"])
        hh = self.table.horizontalHeader()
        for c in (0, 1, 2, 3):
            hh.setSectionResizeMode(c, QHeaderView.ResizeToContents)   # ook goed bij vergroot Windows-scherm
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        self.checks, self.addresses = [], []
        lay.addWidget(self.table)

        form = QFormLayout()
        self.coaches = QLineEdit(default_coaches)
        self.coaches.setPlaceholderText("Voornaam Achternaam, Voornaam Achternaam")
        form.addRow("Energiecoaches:", self.coaches)
        self.place = QLineEdit(place)
        form.addRow("Plaats:", self.place)
        lay.addLayout(form)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Importeren")
        bb.button(QDialogButtonBox.Cancel).setText("Annuleren")
        bb.accepted.connect(self._do_import)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.btn_ok = bb.button(QDialogButtonBox.Ok)
        self._regroup()

    def _regroup(self, *_):
        """Groepen opnieuw bepalen met de gekozen pauze; al ingevulde adressen blijven bij hun starttijd."""
        typed = {g[0].path: ed.text() for g, ed in zip(self.groups, self.addresses) if ed.text().strip()}
        self.groups = group_sessions(self.items, int(self.gap.value()))
        n_flir = sum(1 for it in self.items if not it.error)
        self.info.setText(
            f"<b>{n_flir}</b> warmtebeelden gevonden in <i>{self.folder}</i>, verdeeld over "
            f"<b>{len(self.groups)}</b> huis/huizen. Vul per huis het adres in en vink aan wat je wilt importeren.")
        self.table.clearContents()
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.groups))
        self.checks, self.addresses = [], []
        for r, g in enumerate(self.groups):
            t0 = g[0].taken_utc.astimezone(TZ)
            t1 = g[-1].taken_utc.astimezone(TZ)
            cb_ = QCheckBox()
            cb_.setChecked(True)
            self.table.setCellWidget(r, 0, cb_)
            self.table.setItem(r, 1, QTableWidgetItem(t0.strftime("%d-%m-%Y")))
            self.table.setItem(r, 2, QTableWidgetItem(f"{t0:%H:%M} – {t1:%H:%M}"))
            self.table.setItem(r, 3, QTableWidgetItem(f"{len(g)}  ({g[0].path.name} … {g[-1].path.name})"))
            ed = QLineEdit(typed.get(g[0].path, ""))
            ed.setPlaceholderText("Straat en huisnummer")
            self.table.setCellWidget(r, 4, ed)
            self.checks.append(cb_)
            self.addresses.append(ed)
        self.btn_ok.setEnabled(bool(self.groups))

    def _do_import(self):
        coaches = [c.strip() for c in self.coaches.text().split(",") if c.strip()]
        todo = [(g, self.addresses[i].text().strip()) for i, g in enumerate(self.groups) if self.checks[i].isChecked()]
        if not todo:
            self.reject()
            return
        missing = [i + 1 for i, (_, a) in enumerate(todo) if not a]
        if missing:
            QMessageBox.warning(self, "Adres ontbreekt", "Vul voor elk aangevinkt huis een adres in.")
            return
        if not coaches:
            QMessageBox.warning(self, "Coach ontbreekt", "Vul de naam van de energiecoach(es) in.")
            return
        for g, addr in todo:
            dlg, cb = progress_dialog(self, f"Kopiëren naar projectmap {addr}…")
            try:
                self.created.append(create_project(g, self.storage_root, addr, coaches,
                                                   place=self.place.text().strip(), progress=cb,
                                                   clock=self.clock))
            finally:
                dlg.close()
        self.accept()
