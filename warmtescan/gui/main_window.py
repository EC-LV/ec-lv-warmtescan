"""Hoofdvenster: vijf stappen van import tot rapport."""

from __future__ import annotations

import os
import subprocess
import sys
import traceback
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QObject, QSettings, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (QInputDialog, QToolButton, QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
                               QPushButton, QRadioButton, QButtonGroup, QSpinBox, QSplitter, QTabWidget,
                               QTextBrowser, QVBoxLayout, QWidget, QDialog, QProgressDialog, QApplication)

from .. import checks as chk
from .. import weather as wx
from .. import woning
from .. import updater
from .. import protocol, texts
from ..palettes import PALETTE_NAMES
from ..project import Project
from ..report import export
from ..thermal import ImageCache, guess_kind, marker_temperature, process, render, visual_with_markers
from ..version import APP_NAME, APP_VERSION
from .import_dialog import ImportDialog, progress_dialog
from .widgets import ThermalView, pil_to_pixmap

LEVEL_COLORS = {"ok": "#2e7d32", "info": "#5f6b73", "warn": "#9a6400", "error": "#b3261e"}
THUMB_H = 180          # hoogte miniaturen in pixels; QIcon schaalt naar iconSize
LEVEL_ICONS = {"ok": "✓", "info": "i", "warn": "!", "error": "✕"}


from . import settings as cfg
from .settings import UI_SCALES, SettingsDialog

ui_scale_setting = cfg.ui_scale


def _open_path(p: Path):
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))


def nfmt(v, dec=1):
    return "–" if v is None or v != v else f"{v:.{dec}f}".replace(".", ",")


class _UpdateSignal(QObject):
    result = Signal(object)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("EC-LV", "Warmtescan")
        self.cache = ImageCache()
        self.prj: Project | None = None
        self.dirty = False
        self._loading = False
        self._temps_cache: dict = {}
        self.cur_photo = None
        self.resize(1280, 820)

        self._build_menu()
        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)
        self.tabs.addTab(self._build_house_tab(), "1  Huis en meting")
        self.tabs.addTab(self._build_select_tab(), "2  Beelden kiezen")
        self.tabs.addTab(self._build_describe_tab(), "3  Beelden beschrijven")
        self.tabs.addTab(self._build_summary_tab(), "4  Samenvatting")
        self.tabs.addTab(self._build_report_tab(), "5  Controle en rapport")
        self.tabs.currentChanged.connect(self._tab_changed)
        self.statusBar().showMessage(f"{APP_NAME} {APP_VERSION} · protocol {protocol.PROTOCOL_VERSION}")

        self._update_signal = _UpdateSignal()
        self._update_signal.result.connect(self._update_result)
        if cfg.auto_update_check():
            QTimer.singleShot(6000, lambda: self.check_updates(manual=False))

        self._autosave = QTimer(self)
        self._autosave.setInterval(4000)
        self._autosave.setSingleShot(True)
        self._autosave.timeout.connect(self.save)
        self._set_enabled(False)
        self._update_title()

    # ------------------------------------------------------------------ menu
    def _build_menu(self):
        m = self.menuBar().addMenu("&Bestand")
        for text, slot, key in [("Beelden importeren (map of SD-kaart)…", self.import_folder, "Ctrl+I"),
                                ("Project openen…", self.open_project, QKeySequence.Open),
                                ("Opslaan", self.save, QKeySequence.Save),
                                ("Projectmap openen", self.open_folder, None)]:
            a = QAction(text, self)
            if key:
                a.setShortcut(key)
            a.triggered.connect(slot)
            m.addAction(a)
        self.recent_menu = m.addMenu("Recente projecten")
        self._fill_recent()
        m.addSeparator()
        a = QAction("Instellingen…", self)
        a.setShortcut("Ctrl+,")
        a.triggered.connect(self.open_settings)
        m.addAction(a)
        a = QAction("Verbindingen testen", self)
        a.triggered.connect(self.test_connections)
        m.addAction(a)
        a = QAction("Afsluiten", self)
        a.triggered.connect(self.close)
        m.addAction(a)
        v = self.menuBar().addMenu("&Beeld")
        cur = ui_scale_setting()
        for label, f in UI_SCALES:
            a = QAction(label, self)
            a.setCheckable(True)
            a.setChecked(abs(cur - f) < 0.01)
            a.triggered.connect(lambda checked=False, f=f: self.set_ui_scale(f))
            v.addAction(a)
        self._scale_actions = v.actions()
        h = self.menuBar().addMenu("&Help")
        a = QAction("Controleren op updates…", self)
        a.triggered.connect(lambda: self.check_updates(manual=True))
        h.addAction(a)
        a = QAction("Over dit programma", self)
        a.triggered.connect(self.about)
        h.addAction(a)

    # ------------------------------------------------------------------ updates
    def check_updates(self, manual: bool = False):
        """Kijk op GitHub of er een nieuwere versie is. Automatisch: hooguit eens per 20 uur, stil bij fouten."""
        import threading
        import time
        if not manual:
            last = float(self.settings.value("update_last_check", 0) or 0)
            if time.time() - last < 20 * 3600:
                return
            self.settings.setValue("update_last_check", time.time())
        if manual:
            self.statusBar().showMessage("Zoeken naar updates…", 4000)

        def work():
            try:
                rel = updater.latest()
                self._update_signal.result.emit((manual, rel, None))
            except Exception as exc:
                self._update_signal.result.emit((manual, None, str(exc)))
        threading.Thread(target=work, daemon=True).start()

    def _update_result(self, payload):
        manual, rel, err = payload
        if err:
            if manual:
                QMessageBox.warning(self, "Updates", f"Kon niet controleren op updates:\n{err}")
            return
        if rel is None or not updater.is_newer(rel.version):
            if manual:
                QMessageBox.information(self, "Updates", f"U heeft de nieuwste versie ({APP_VERSION}).")
            return
        if not manual and self.settings.value("update_skip", "") == rel.version:
            return
        box = QMessageBox(self)
        box.setWindowTitle("Update beschikbaar")
        box.setIcon(QMessageBox.Information)
        box.setText(f"Versie {rel.version} is beschikbaar. U heeft versie {APP_VERSION}.")
        notes = rel.notes if len(rel.notes) < 1200 else rel.notes[:1200] + "…"
        box.setInformativeText((notes + "\n\n" if notes else "") +
                               "Projecten en instellingen blijven bewaard. Het programma sluit even af en start "
                               "daarna vanzelf opnieuw.")
        b_now = box.addButton("Nu bijwerken", QMessageBox.AcceptRole)
        box.addButton("Later", QMessageBox.RejectRole)
        b_skip = box.addButton("Deze versie overslaan", QMessageBox.DestructiveRole)
        box.exec()
        if box.clickedButton() is b_skip:
            self.settings.setValue("update_skip", rel.version)
        elif box.clickedButton() is b_now:
            self._do_update(rel)

    def _do_update(self, rel):
        if not updater.can_self_update():
            QMessageBox.information(self, "Updates",
                                    "Dit programma is niet via Installeren.bat geïnstalleerd en kan zichzelf niet "
                                    "bijwerken. De downloadpagina wordt geopend.")
            QDesktopServices.openUrl(QUrl(rel.html_url))
            return
        if self.prj:
            self.save()
        dlg = QProgressDialog("Update downloaden…", None, 0, 100, self)
        dlg.setWindowTitle("Bijwerken")
        dlg.setMinimumDuration(0)
        dlg.setValue(0)

        def prog(done, total):
            if total:
                dlg.setValue(int(done * 100 / total))
            QApplication.processEvents()
        try:
            wd = updater.work_dir()
            z = updater.download(rel, wd, progress=prog)
            dlg.setLabelText("Uitpakken…")
            QApplication.processEvents()
            ps1 = updater.extract(z, wd / "uitgepakt")
            updater.start_installer(ps1)
        except Exception as exc:
            dlg.close()
            QMessageBox.warning(self, "Bijwerken", f"Bijwerken is niet gelukt:\n{exc}\n\nUw programma is niet veranderd.")
            return
        dlg.close()
        self.dirty = False
        QApplication.quit()

    def _fill_recent(self):
        self.recent_menu.clear()
        for p in self.settings.value("recent", [], list) or []:
            a = QAction(p, self)
            a.triggered.connect(lambda checked=False, p=p: self.load_project(Path(p)))
            self.recent_menu.addAction(a)

    def storage_root(self) -> Path:
        return cfg.storage_root()

    def open_settings(self):
        dlg = SettingsDialog(self)
        if dlg.exec() and dlg.scale_changed:
            f = cfg.ui_scale()
            for act, (_, g) in zip(self._scale_actions, UI_SCALES):
                act.setChecked(abs(g - f) < 0.01)
            self._ask_restart(f)

    def set_ui_scale(self, f: float):
        """Vergroting opslaan; Qt past die alleen bij het opstarten toe, dus het programma herstart."""
        for a, (_, g) in zip(self._scale_actions, UI_SCALES):
            a.setChecked(abs(g - f) < 0.01)
        if abs(cfg.ui_scale() - f) < 0.01:
            return
        self.settings.setValue("ui_scale", f)
        self.settings.sync()
        self._ask_restart(f)

    def _ask_restart(self, f: float):
        r = QMessageBox.question(self, "Grootte van het programma",
                                 f"Het programma wordt {int(round(f * 100))}% groot weergegeven.\n"
                                 "Dat werkt na herstarten. Nu herstarten?\n(Uw werk wordt eerst opgeslagen.)")
        if r != QMessageBox.Yes:
            self.statusBar().showMessage("Nieuwe grootte werkt bij de volgende start.", 6000)
            return
        if self.prj:
            self.save()
        args = [] if getattr(sys, "frozen", False) else ["-m", "warmtescan"]
        if self.prj and getattr(self.prj, "path", None):
            args.append(str(self.prj.path))
        from PySide6.QtCore import QProcess
        root = str(Path(__file__).resolve().parents[2])      # map met main.py, zodat 'warmtescan' te vinden is
        ok = QProcess.startDetached(sys.executable, args, root)
        ok = ok[0] if isinstance(ok, tuple) else ok
        if ok:
            self.dirty = False
            self.close()
        else:
            QMessageBox.information(self, "Grootte van het programma", "Sluit het programma en start het opnieuw.")

    def test_connections(self):
        import urllib.request
        from .. import protocol as pr
        tests = [("Weer (Open-Meteo)", pr.OPEN_METEO_URL + "?latitude=52.08&longitude=4.39&start_date=2026-01-10"
                  "&end_date=2026-01-10&hourly=temperature_2m"),
                 ("Adres (PDOK)", pr.PDOK_LOCATIE_URL + "?q=Leidschendam&rows=1"),
                 ("BAG (PDOK)", pr.PDOK_BAG_WFS_URL + "?service=WFS&request=GetCapabilities"),
                 ("Luchtfoto (PDOK)", pr.PDOK_LUCHTFOTO_WMS_URL + "?service=WMS&request=GetCapabilities")]
        lines = []
        for name, url in tests:
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "EC-LV-Warmtescan"}),
                                            timeout=10) as r:
                    lines.append(f"✓ {name}: bereikbaar ({r.status})")
            except Exception as exc:
                lines.append(f"✕ {name}: {exc}")
        if protocol.SHOW_HUISCHECK:
            lines.append("Huischeck: " + ("sleutel ingesteld" if cfg.huischeck_key() else "geen sleutel"))
        QMessageBox.information(self, "Verbindingen", "\n".join(lines))

    def about(self):
        QMessageBox.about(self, APP_NAME,
                          f"<b>{APP_NAME} {APP_VERSION}</b><br>Protocol {protocol.PROTOCOL_VERSION}<br><br>"
                          "Maakt uniforme warmtescanrapporten voor de energiecoaches van "
                          f"{texts.ORGANISATION}.<br><br>Opslagmap: {self.storage_root()}")

    # ------------------------------------------------------------- tab 1
    def _build_house_tab(self):
        w = QWidget()
        lay = QHBoxLayout(w)
        left = QGroupBox("Huis")
        f = QFormLayout(left)
        self.ed_address = QLineEdit()
        self.ed_place = QLineEdit()
        self.ed_resident = QLineEdit()
        self.ed_resident.setPlaceholderText("optioneel; komt op het voorblad")
        self.ed_coaches = QLineEdit()
        self.ed_coaches.setPlaceholderText("namen gescheiden door komma's")
        self.lb_date = QLabel("–")
        f.addRow("Adres:", self.ed_address)
        f.addRow("Plaats:", self.ed_place)
        f.addRow("Bewoner:", self.ed_resident)
        f.addRow("Energiecoaches:", self.ed_coaches)
        f.addRow("Datum (uit de beelden):", self.lb_date)
        self.cb_clock = QComboBox()
        for k, v in protocol.CAMERA_CLOCK_OPTIONS.items():
            self.cb_clock.addItem(v, k)
        self.cb_clock.currentIndexChanged.connect(self._house_changed)
        f.addRow("Cameraklok staat op:", self.cb_clock)
        self.lb_times = QLabel("–")
        f.addRow("Opnametijden (NL):", self.lb_times)
        self.cb_huischeck = QCheckBox("Ook Huischeck gebruiken (energielabel, monument)")
        self.cb_huischeck.toggled.connect(self._house_changed)
        f.addRow(self.cb_huischeck)
        self.cb_huischeck.setVisible(protocol.SHOW_HUISCHECK)
        b_fetch = QPushButton("Woning- en weergegevens ophalen")
        b_fetch.clicked.connect(self.fetch_external)
        f.addRow(b_fetch)
        self.lb_external = QLabel("Nog niet opgehaald.")
        self.lb_external.setWordWrap(True)
        self.lb_external.setStyleSheet("color:#5f6b73")
        f.addRow(self.lb_external)

        mid = QGroupBox("Meting")
        g = QFormLayout(mid)
        self.sp_out = self._temp_spin(-30, 30)
        self.sp_out.setSpecialValueText("niet ingevuld (wordt weerbron)")
        self.sp_in = self._temp_spin(0, 35)
        self.sp_rh = QSpinBox()
        self.sp_rh.setRange(0, 100)
        self.sp_rh.setSuffix(" %")
        self.sp_rh.setSpecialValueText("uit camera")
        g.addRow("Buitentemperatuur:", self.sp_out)
        self.sp_out.setToolTip("Eigen meting. Leeg laten: het programma vult hem in uit de weerbron.")
        g.addRow("Binnentemperatuur:", self.sp_in)
        g.addRow("Relatieve luchtvochtigheid:", self.sp_rh)
        self.cl_widgets = {}
        for key, label, kind in protocol.CHECKLIST:
            if kind == "getal":
                wdg = QSpinBox()
                wdg.setRange(-1, 72)
                wdg.setSpecialValueText("niet ingevuld")
                wdg.setValue(-1)
                wdg.valueChanged.connect(self._house_changed)
            elif kind == "janee":
                wdg = QComboBox()
                wdg.addItems(["niet ingevuld", "ja", "nee"])
                wdg.currentIndexChanged.connect(self._house_changed)
            elif kind.startswith("vrij:"):
                wdg = QComboBox()
                wdg.setEditable(True)            # vaste keuzes, of zelf iets typen ('anders')
                wdg.addItems(["niet ingevuld"] + kind.split(":", 1)[1].split(","))
                wdg.lineEdit().setPlaceholderText("of typ zelf, bijv. 'sinds 14:00'")
                wdg.currentTextChanged.connect(self._house_changed)
            else:
                wdg = QComboBox()
                wdg.addItems(["niet ingevuld"] + kind.split(":", 1)[1].split(","))
                wdg.currentIndexChanged.connect(self._house_changed)
            self.cl_widgets[key] = (wdg, kind)
            g.addRow(label + ":", wdg)

        right = QGroupBox("Weergave (protocol)")
        r = QFormLayout(right)
        self.sp_so_lo, self.sp_so_hi = self._temp_spin(-30, 40), self._temp_spin(-30, 40)
        self.sp_si_lo, self.sp_si_hi = self._temp_spin(-30, 40), self._temp_spin(-30, 40)
        r.addRow("Schaal buiten van:", self.sp_so_lo)
        r.addRow("tot:", self.sp_so_hi)
        r.addRow("Schaal binnen van:", self.sp_si_lo)
        r.addRow("tot:", self.sp_si_hi)
        self.cb_palette = QComboBox()
        for k, v in PALETTE_NAMES.items():
            self.cb_palette.addItem(v, k)
        r.addRow("Kleurenpalet:", self.cb_palette)
        self.lb_deviation = QLabel()
        self.lb_deviation.setWordWrap(True)
        r.addRow(self.lb_deviation)
        btn = QPushButton("Protocolwaarden herstellen")
        btn.clicked.connect(self._reset_protocol_view)
        r.addRow(btn)
        note = QLabel("Alle temperaturen worden opnieuw berekend met emissiviteit "
                      f"{nfmt(protocol.EMISSIVITY, 2)} en de gemeten buiten- of binnentemperatuur als "
                      "gereflecteerde temperatuur. Een afwijkende schaal of palet komt in de technische bijlage.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#5f6b73")
        r.addRow(note)

        for ed in (self.ed_address, self.ed_place, self.ed_resident, self.ed_coaches):
            ed.textEdited.connect(self._house_changed)
        for sp in (self.sp_out, self.sp_in, self.sp_so_lo, self.sp_so_hi, self.sp_si_lo, self.sp_si_hi):
            sp.valueChanged.connect(self._house_changed)
        self.sp_rh.valueChanged.connect(self._house_changed)
        self.cb_palette.currentIndexChanged.connect(self._house_changed)
        lay.addWidget(left, 3)
        lay.addWidget(mid, 3)
        lay.addWidget(right, 2)
        return w

    def _temp_spin(self, lo, hi):
        s = QDoubleSpinBox()
        s.setRange(lo - 0.1, hi)
        s.setDecimals(1)
        s.setSingleStep(0.5)
        s.setSuffix(" °C")
        s.setSpecialValueText("niet ingevuld")
        s.setValue(lo - 0.1)
        return s

    @staticmethod
    def _spin_val(s):
        return None if s.value() <= s.minimum() + 1e-9 else round(s.value(), 1)

    def fetch_external(self):
        if not self.prj:
            return
        self._house_changed()
        msgs = []
        dlg, cb = progress_dialog(self, "Gegevens ophalen…")
        try:
            try:
                if not protocol.SHOW_HUISCHECK:
                    self.prj.use_huischeck = False
                msgs += woning.fetch_all(self.prj, cfg.huischeck_key(), progress=cb)
            except Exception as exc:
                msgs.append(f"Woninggegevens niet opgehaald: {exc}")
            cb(4, 4, "Weergegevens ophalen")
            try:
                self.prj.weather = wx.fetch(self.prj)
                msgs.append("Weergegevens opgehaald.")
                filled = wx.fill_from_weather(self.prj)
                if filled:
                    msgs.append("Uit de weerbron ingevuld (lege velden): " + ", ".join(filled) + ".")
            except Exception as exc:
                msgs.append(f"Weergegevens niet opgehaald: {exc}")
        finally:
            dlg.close()
        self._apply_bag_orientations()
        self.dirty = True
        self.save()
        self.load_project(self.prj.path)        # velden opnieuw tonen met de ingevulde waarden
        QMessageBox.information(self, "Gegevens ophalen", "\n".join(msgs))

    def _apply_bag_orientations(self):
        """Stel gevelrichting voor uit het label, als BAG maar één gevel van die soort kent (alleen lege velden)."""
        gevels = [g["dir"] for g in ((self.prj.house or {}).get("bag") or {}).get("gevels", [])]
        if len(gevels) == 1:
            for ph in self.prj.photos:
                if not ph.orientation and ph.kind == "buiten":
                    ph.orientation = [gevels[0]]

    def _show_external(self):
        p = self.prj
        if not p:
            return
        parts = []
        bag = (p.house or {}).get("bag") or {}
        if bag:
            parts.append(f"Bouwjaar {bag.get('bouwjaar')}. {woning.era_note(bag.get('bouwjaar'))}")
            parts.append("Buitengevels: " + ", ".join(f"{g['dir']} ({g['length']:.0f} m)" for g in bag.get("gevels", [])))
        hc = (p.house or {}).get("huischeck") or {}
        if hc:
            parts.append(f"Energielabel {hc.get('energielabel') or 'onbekend'}; monument: {hc.get('monument')}")
        if p.weather:
            a = wx.assess(p)
            parts.append(f"<b>Weer: {a.verdict}</b> — " + " ".join(a.reasons))
        self.lb_external.setText("<br>".join(parts) if parts else "Nog niet opgehaald.")
        self._update_aerial()

    def _aerial_path(self):
        rel = ((self.prj.house or {}) if self.prj else {}).get("luchtfoto")
        if not rel:
            return None
        f = Path(self.prj.path) / rel
        return f if f.exists() else None

    def _update_aerial(self):
        """Luchtfoto naast de kompasknoppen in stap 3, en de bestaande buitengevels vet op de knoppen."""
        f = self._aerial_path()
        if f is None:
            self.desc_aerial.clear()
            self.desc_aerial.setText("Geen luchtfoto:\nhaal in stap 1 de\nwoninggegevens op")
            self.desc_aerial.setStyleSheet("color:#5f6b73; font-size:8pt")
        else:
            pm = QPixmap(str(f))
            w_, h_ = pm.width(), pm.height()          # midden uitsnijden: de woning en de richtingslabels
            pm = pm.copy(int(w_ * 0.2), int(h_ * 0.2), int(w_ * 0.6), int(h_ * 0.6))
            self.desc_aerial.setStyleSheet("")
            self.desc_aerial.setPixmap(pm.scaled(140, 140, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        gevels = {g["dir"] for g in ((self.prj.house or {}).get("bag") or {}).get("gevels", [])} if self.prj else set()
        for k, b in self.dir_buttons.items():
            fnt = b.font()
            fnt.setBold(k in gevels)
            b.setFont(fnt)
            b.setToolTip("Buitengevel volgens de BAG" if k in gevels else "")

    def _show_aerial_large(self):
        f = self._aerial_path()
        if f is None:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Bovenaanzicht met gevelrichtingen")
        lay = QVBoxLayout(dlg)
        lb = QLabel()
        lb.setPixmap(QPixmap(str(f)).scaled(560, 560, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        lay.addWidget(lb)
        bag = (self.prj.house or {}).get("bag") or {}
        if bag.get("gevels"):
            lay.addWidget(QLabel("Buitengevels: " + ", ".join(f"{g['dir']} ({g['length']:.0f} m)" for g in bag["gevels"])))
        dlg.exec()

    def _reset_protocol_view(self):
        self.sp_so_lo.setValue(protocol.SCALE_OUTDOOR[0])
        self.sp_so_hi.setValue(protocol.SCALE_OUTDOOR[1])
        self.sp_si_lo.setValue(protocol.SCALE_INDOOR[0])
        self.sp_si_hi.setValue(protocol.SCALE_INDOOR[1])
        self.cb_palette.setCurrentIndex(self.cb_palette.findData(protocol.DEFAULT_PALETTE))

    def _house_changed(self, *a):
        if self._loading or not self.prj:
            return
        p = self.prj
        p.address = self.ed_address.text()
        p.place = self.ed_place.text()
        p.resident = self.ed_resident.text()
        p.coaches = [c.strip() for c in self.ed_coaches.text().split(",") if c.strip()]
        new_out = self._spin_val(self.sp_out)
        if new_out != p.outdoor_temp:
            p.outdoor_temp_source = "gemeten" if new_out is not None else ""
        p.outdoor_temp = new_out
        p.indoor_temp = self._spin_val(self.sp_in)
        p.relative_humidity = self.sp_rh.value() / 100 if self.sp_rh.value() > 0 else None
        for key, (wdg, kind) in self.cl_widgets.items():
            if kind == "getal":
                p.checklist[key] = None if wdg.value() < 0 else wdg.value()
            elif kind == "janee":
                p.checklist[key] = {0: None, 1: True, 2: False}[wdg.currentIndex()]
            else:
                txt = wdg.currentText().strip()
                newv = None if (not txt or txt == "niet ingevuld") else txt
                if newv != p.checklist.get(key) and key in p.weather_filled:
                    p.weather_filled = [k for k in p.weather_filled if k != key]   # coach heeft het aangepast
                p.checklist[key] = newv
        lo, hi = self._spin_val(self.sp_so_lo), self._spin_val(self.sp_so_hi)
        if lo is not None and hi is not None and hi > lo:
            p.scale_outdoor = [lo, hi]
        lo, hi = self._spin_val(self.sp_si_lo), self._spin_val(self.sp_si_hi)
        if lo is not None and hi is not None and hi > lo:
            p.scale_indoor = [lo, hi]
        p.palette = self.cb_palette.currentData()
        p.use_huischeck = self.cb_huischeck.isChecked()
        clock = self.cb_clock.currentData()
        if clock and clock != p.camera_clock:
            p.camera_clock = clock
            p.retime()
        self.lb_date.setText(p.scan_date or "–")
        t0, t1 = p.time_range()
        self.lb_times.setText(f"{t0:%H:%M} – {t1:%H:%M}" if t0 else "–")
        dev = []
        if tuple(p.scale_outdoor) != tuple(protocol.SCALE_OUTDOOR) or tuple(p.scale_indoor) != tuple(protocol.SCALE_INDOOR):
            dev.append("schaal")
        if p.palette != protocol.DEFAULT_PALETTE:
            dev.append("palet")
        self.lb_deviation.setText("<span style='color:#9a6400'>Afwijkend van protocol: " + ", ".join(dev) + "</span>"
                                  if dev else "<span style='color:#2e7d32'>Volgens protocol</span>")
        self._temps_cache.clear()
        self.mark_dirty()

    # ------------------------------------------------------------- tab 2
    def _build_select_tab(self):
        w = QWidget()
        lay = QHBoxLayout(w)
        sp = QSplitter()
        leftw = QWidget()
        ll = QVBoxLayout(leftw)
        bar = QHBoxLayout()
        self.lb_sel = QLabel()
        b_all = QPushButton("Alles selecteren")
        b_none = QPushButton("Niets selecteren")
        b_all.clicked.connect(lambda: self._select_all(True))
        b_none.clicked.connect(lambda: self._select_all(False))
        bar.addWidget(self.lb_sel)
        bar.addStretch(1)
        bar.addWidget(b_all)
        bar.addWidget(b_none)
        ll.addLayout(bar)
        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setIconSize(QSize(2 * 160 + 5, 120))
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setSpacing(8)
        self.grid.setMovement(QListWidget.Static)
        self.grid.itemChanged.connect(self._grid_item_changed)
        self.grid.currentRowChanged.connect(self._grid_current)
        ll.addWidget(self.grid)
        hint = QLabel("Vink de beelden aan die in het rapport komen. Alle beelden gebruiken al de vaste schaal, "
                      "zodat je kunt zien wat de bewoner straks ziet.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#5f6b73")
        ll.addWidget(hint)
        sp.addWidget(leftw)

        rightw = QWidget()
        rl = QVBoxLayout(rightw)
        self.sel_view = ThermalView()
        self.sel_view.editable = False
        self.sel_visual = QLabel()
        self.sel_visual.setAlignment(Qt.AlignCenter)
        self.sel_visual.setMinimumHeight(180)
        kind_box = QHBoxLayout()
        self.rb_out, self.rb_in = QRadioButton("Buiten"), QRadioButton("Binnen")
        self.kind_group = QButtonGroup(self)
        self.kind_group.addButton(self.rb_out)
        self.kind_group.addButton(self.rb_in)
        self.rb_out.toggled.connect(self._kind_changed)
        kind_box.addWidget(QLabel("Opname:"))
        kind_box.addWidget(self.rb_out)
        kind_box.addWidget(self.rb_in)
        kind_box.addStretch(1)
        self.sel_checks = QTextBrowser()
        self.sel_checks.setMaximumHeight(170)
        self.lb_hover1 = QLabel(" ")
        rl.addWidget(self.sel_view, 3)
        rl.addWidget(self.lb_hover1)
        rl.addLayout(kind_box)
        rl.addWidget(self.sel_visual, 2)
        rl.addWidget(QLabel("<b>Controle</b>"))
        rl.addWidget(self.sel_checks)
        self.sel_view.hovered.connect(lambda t: self.lb_hover1.setText(" " if t != t else f"Temperatuur onder cursor: {nfmt(t)} °C"))
        sp.addWidget(rightw)
        sp.setSizes([760, 480])
        lay.addWidget(sp)
        return w

    def _photo_temps(self, ph):
        key = (ph.file, ph.kind, self.prj.outdoor_temp, self.prj.indoor_temp, self.prj.relative_humidity)
        if key not in self._temps_cache:
            img = self.cache.get(self.prj.photo_path(ph))
            self._temps_cache[key] = process(img, ph.kind, self.prj.outdoor_temp, self.prj.indoor_temp,
                                             self.prj.relative_humidity).temps
        return self._temps_cache[key]

    def _thumb_icon(self, ph):
        """Miniatuur: warmtebeeld en gewone foto naast elkaar (zelfde hoogte)."""
        try:
            t = self._photo_temps(ph)
            lo, hi = self.prj.scale_for(ph)
            ir = render(t, lo, hi, self.prj.palette, factor=1).convert("RGB")
        except Exception:
            return QIcon()
        h = THUMB_H
        ir = ir.resize((max(1, round(ir.width * h / ir.height)), h), Image.LANCZOS)
        vis = self._visual_thumb(ph, h)
        if vis is None:
            return QIcon(pil_to_pixmap(ir))
        gap = 6
        out = Image.new("RGB", (ir.width + gap + vis.width, h), (255, 255, 255))
        out.paste(ir, (0, 0))
        out.paste(vis, (ir.width + gap, 0))
        return QIcon(pil_to_pixmap(out))

    def _visual_thumb(self, ph, h):
        key = ("vis", ph.file, h)
        if key not in self._temps_cache:
            try:
                img = self.cache.get(self.prj.photo_path(ph))
                v = visual_with_markers(img, [], show_fov=True)
                if v is not None:
                    v = v.resize((max(1, round(v.width * h / v.height)), h), Image.LANCZOS)
                self._temps_cache[key] = v
            except Exception:
                self._temps_cache[key] = None
        return self._temps_cache[key]

    def _fill_grid(self):
        self._loading = True
        self.grid.clear()
        dlg, cb = progress_dialog(self, "Voorbeelden maken…")
        for i, ph in enumerate(self.prj.photos):
            cb(i, len(self.prj.photos), f"Voorbeeld {ph.name}")
            lvl = "error" if not ph.radiometric else chk.worst(chk.photo_checks(self.prj, ph, self.cache))
            tl = ph.taken_local
            text = f"{ph.name}\n{tl:%H:%M} · {ph.kind}" if tl else ph.name
            if lvl in ("warn", "error"):
                text += f"  {LEVEL_ICONS[lvl]}"
            it = QListWidgetItem(self._thumb_icon(ph) if ph.radiometric else QIcon(), text)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if ph.selected else Qt.Unchecked)
            if not ph.radiometric:
                it.setFlags(it.flags() & ~Qt.ItemIsUserCheckable)
            it.setForeground(QColor(LEVEL_COLORS[lvl] if lvl in ("warn", "error") else "#1f2a30"))
            self.grid.addItem(it)
        dlg.close()
        self._loading = False
        self._update_sel_label()

    def _update_sel_label(self):
        n = len(self.prj.selected_photos) if self.prj else 0
        tot = len(self.prj.photos) if self.prj else 0
        self.lb_sel.setText(f"<b>{n}</b> van {tot} beelden geselecteerd")

    def _select_all(self, on):
        self._loading = True
        for i in range(self.grid.count()):
            it = self.grid.item(i)
            if it.flags() & Qt.ItemIsUserCheckable:
                it.setCheckState(Qt.Checked if on else Qt.Unchecked)
                self.prj.photos[i].selected = on
        self._loading = False
        self._update_sel_label()
        self.mark_dirty()

    def _grid_item_changed(self, it):
        if self._loading:
            return
        i = self.grid.row(it)
        self.prj.photos[i].selected = it.checkState() == Qt.Checked
        self._update_sel_label()
        self.mark_dirty()

    def _grid_current(self, row):
        if row < 0 or not self.prj:
            return
        ph = self.prj.photos[row]
        self._loading = True
        (self.rb_in if ph.kind == "binnen" else self.rb_out).setChecked(True)
        self._loading = False
        self._show_select_photo(ph)

    def _show_select_photo(self, ph):
        if not ph.radiometric:
            self.sel_view.set_image(None, None, [])
            self.sel_checks.setHtml(f"<span style='color:#b3261e'>{ph.read_error}</span>")
            return
        t = self._photo_temps(ph)
        lo, hi = self.prj.scale_for(ph)
        self.sel_view.set_image(render(t, lo, hi, self.prj.palette, factor=2), t, [])
        img = self.cache.get(self.prj.photo_path(ph))
        if img.visual is not None:
            v = img.visual.copy()
            v.thumbnail((480, 360))
            self.sel_visual.setPixmap(pil_to_pixmap(v))
        else:
            self.sel_visual.setText("Geen gewone foto in dit bestand")
        self.sel_checks.setHtml(self._checks_html(chk.photo_checks(self.prj, ph, self.cache)))

    def _kind_changed(self, *a):
        if self._loading or not self.prj:
            return
        row = self.grid.currentRow()
        if row < 0:
            return
        ph = self.prj.photos[row]
        ph.kind = "binnen" if self.rb_in.isChecked() else "buiten"
        ph.kind_auto = False
        self.grid.item(row).setIcon(self._thumb_icon(ph))
        self._show_select_photo(ph)
        self.mark_dirty()

    # ------------------------------------------------------------- tab 3
    def _build_describe_tab(self):
        w = QWidget()
        lay = QHBoxLayout(w)
        sp = QSplitter()
        self.desc_list = QListWidget()
        # één kolom: warmtebeeld + foto naast elkaar, tekst eronder (past ook bij vergroot programma)
        self.desc_list.setViewMode(QListWidget.IconMode)
        self.desc_list.setFlow(QListWidget.TopToBottom)
        self.desc_list.setWrapping(False)
        self.desc_list.setMovement(QListWidget.Static)
        self.desc_list.setResizeMode(QListWidget.Adjust)
        self.desc_list.setWordWrap(True)
        self.desc_list.setSpacing(4)
        self.desc_list.setIconSize(QSize(2 * 96 + 4, 72))
        self.desc_list.setMinimumWidth(2 * 96 + 4 + 34)
        self.desc_list.setMaximumWidth(300)
        self.desc_list.currentRowChanged.connect(self._desc_current)
        sp.addWidget(self.desc_list)

        center = QWidget()
        cl = QVBoxLayout(center)
        self.desc_view = ThermalView()
        self.desc_view.markerAdded.connect(self._marker_added)
        self.desc_view.markerRemoved.connect(self._marker_removed)
        self.lb_hover = QLabel(" ")
        self.desc_view.hovered.connect(lambda t: self.lb_hover.setText(" " if t != t else f"Temperatuur onder cursor: {nfmt(t)} °C"))
        hb = QHBoxLayout()
        hb.addWidget(QLabel("Klik = meetpunt toevoegen, rechtsklik = meetpunt verwijderen."))
        hb.addStretch(1)
        b_clear = QPushButton("Meetpunten wissen")
        b_clear.clicked.connect(self._markers_clear)
        hb.addWidget(b_clear)
        self.lb_markers = QLabel()
        self.lb_markers.setWordWrap(True)
        cl.addWidget(self.desc_view, 1)
        cl.addWidget(self.lb_hover)
        cl.addLayout(hb)
        cl.addWidget(self.lb_markers)
        ov = QHBoxLayout()
        self.cb_override = QCheckBox("Afwijkende schaal voor dit beeld:")
        self.sp_ov_lo, self.sp_ov_hi = self._temp_spin(-30, 40), self._temp_spin(-30, 40)
        self.cb_override.toggled.connect(self._override_changed)
        self.sp_ov_lo.valueChanged.connect(self._override_changed)
        self.sp_ov_hi.valueChanged.connect(self._override_changed)
        ov.addWidget(self.cb_override)
        ov.addWidget(self.sp_ov_lo)
        ov.addWidget(QLabel("tot"))
        ov.addWidget(self.sp_ov_hi)
        ov.addStretch(1)
        cl.addLayout(ov)
        sp.addWidget(center)

        right = QWidget()
        rl = QFormLayout(right)
        self.desc_visual = QLabel()
        self.desc_visual.setAlignment(Qt.AlignCenter)
        rl.addRow(self.desc_visual)
        self.ed_label = QLineEdit()
        self.ed_label.setPlaceholderText("bijv. Voorgevel, garagedeur")
        self.cb_finding = QComboBox()
        self.cb_finding.addItem("— kies —", "")
        for k in texts.FINDING_ORDER:
            self.cb_finding.addItem(texts.FINDINGS[k][0], k)
        self.cb_assess = QComboBox()
        self.cb_assess.addItem("— kies —", "")
        for k in ["geen", "aandacht", "verbeterkans", "onbekend"]:
            self.cb_assess.addItem(texts.ASSESSMENTS[k][0], k)
        self.ed_comment = QPlainTextEdit()
        self.ed_comment.setPlaceholderText("Wat zie je, en verwijs naar de meetpunten (1), (2)…")
        self.ed_advice = QPlainTextEdit()
        self.ed_advice.setMaximumHeight(90)
        b_std = QPushButton("Standaardtekst invullen")
        b_std.clicked.connect(self._fill_standard_text)
        cw = QWidget()
        cg = QGridLayout(cw)
        cg.setSpacing(2)
        self.dir_buttons = {}
        pos = {"NW": (0, 0), "N": (0, 1), "NO": (0, 2), "W": (1, 0), "nvt": (1, 1), "O": (1, 2),
               "ZW": (2, 0), "Z": (2, 1), "ZO": (2, 2)}
        for k, (r_, c_) in pos.items():
            b = QToolButton()
            b.setText("n.v.t." if k == "nvt" else k)
            b.setCheckable(True)
            b.setMinimumSize(44, 30)
            b.clicked.connect(lambda checked=False, k=k: self._dir_clicked(k))
            cg.addWidget(b, r_, c_)
            self.dir_buttons[k] = b
        b_same = QPushButton("Zelfde als vorige")
        b_same.clicked.connect(self._dir_same_as_previous)
        cg.addWidget(b_same, 0, 3, 3, 1)
        # luchtfoto met de gevelrichtingen (uit stap 1) als geheugensteun; klik = groter
        self.desc_aerial = QLabel()
        self.desc_aerial.setAlignment(Qt.AlignCenter)
        self.desc_aerial.setCursor(Qt.PointingHandCursor)
        self.desc_aerial.setToolTip("Bovenaanzicht met de richting van de gevels. Klik voor een grotere weergave.")
        self.desc_aerial.mousePressEvent = lambda e: self._show_aerial_large()
        cg.addWidget(self.desc_aerial, 0, 4, 3, 1)
        rl.addRow("Gevel kijkt naar:", cw)
        self.cb_ref = QComboBox()
        self.cb_ref.currentIndexChanged.connect(self._ref_changed)
        rl.addRow("Referentiepunt:", self.cb_ref)
        rl.addRow("Plek:", self.ed_label)
        rl.addRow("Bevinding:", self.cb_finding)
        rl.addRow("Beoordeling:", self.cb_assess)
        rl.addRow(b_std)
        rl.addRow("Toelichting:", self.ed_comment)
        rl.addRow("Advies:", self.ed_advice)
        self.ed_label.textEdited.connect(self._desc_changed)
        self.ed_comment.textChanged.connect(self._desc_changed)
        self.ed_advice.textChanged.connect(self._desc_changed)
        self.cb_finding.currentIndexChanged.connect(self._finding_changed)
        self.cb_assess.currentIndexChanged.connect(self._desc_changed)
        sp.addWidget(right)
        sp.setSizes([240, 620, 420])
        lay.addWidget(sp)
        return w

    def _fill_desc_list(self):
        self._loading = True
        self.desc_list.clear()
        self._desc_photos = sorted(self.prj.selected_photos, key=lambda p: p.taken_utc)
        for i, ph in enumerate(self._desc_photos, start=1):
            it = QListWidgetItem(self._thumb_icon(ph), self._desc_item_text(i, ph))
            self.desc_list.addItem(it)
        self._loading = False
        if self._desc_photos:
            self.desc_list.setCurrentRow(0)
            self._desc_current(0)
        else:
            self.cur_photo = None
            self.desc_view.set_image(None, None, [])

    @staticmethod
    def _desc_item_text(i, ph):
        done = "✓ " if (ph.comment.strip() or ph.finding) and ph.assessment else ""
        return f"{done}Beeld {i}\n{ph.label or ph.name}"

    def _desc_current(self, row):
        if row < 0 or row >= len(getattr(self, "_desc_photos", [])):
            return
        ph = self._desc_photos[row]
        self.cur_photo = ph
        self._loading = True
        self.ed_label.setText(ph.label)
        self.cb_finding.setCurrentIndex(max(0, self.cb_finding.findData(ph.finding)))
        self.cb_assess.setCurrentIndex(max(0, self.cb_assess.findData(ph.assessment)))
        self.ed_comment.setPlainText(ph.comment)
        self.ed_advice.setPlainText(ph.advice)
        self.cb_override.setChecked(bool(ph.scale_override))
        self._sync_dir_buttons(ph)
        self._fill_ref_combo(ph)
        lo, hi = self.prj.scale_for(ph)
        self.sp_ov_lo.setValue(lo)
        self.sp_ov_hi.setValue(hi)
        self._loading = False
        self._refresh_desc_view()

    def _refresh_desc_view(self):
        ph = self.cur_photo
        if ph is None:
            return
        t = self._photo_temps(ph)
        lo, hi = self.prj.scale_for(ph)
        self.desc_view.set_image(render(t, lo, hi, self.prj.palette, factor=3, markers=ph.markers), t, ph.markers)
        v = visual_with_markers(self.cache.get(self.prj.photo_path(ph)), ph.markers)
        if v is not None:
            v.thumbnail((400, 300))
            self.desc_visual.setPixmap(pil_to_pixmap(v))
        if ph.markers:
            vals = [marker_temperature(t, m[0], m[1]) for m in ph.markers]
            ref = ph.reference if 0 < ph.reference <= len(vals) else 0
            def lab(i, v):
                if ref and i == ref:
                    return f"<b>{i}</b> {nfmt(v)} °C (ref.)"
                if ref:
                    dlt = v - vals[ref - 1]
                    return f"<b>{i}</b> {nfmt(v)} °C ({'+' if dlt >= 0 else '−'}{nfmt(abs(dlt))})"
                return f"<b>{i}</b> {nfmt(v)} °C"
            self.lb_markers.setText("Meetpunten: " + "   ".join(lab(i, v) for i, v in enumerate(vals, 1)))
        else:
            self.lb_markers.setText("Nog geen meetpunten.")

    def _sync_dir_buttons(self, ph):
        for k, b in self.dir_buttons.items():
            b.setChecked(k in ph.orientation)

    def _dir_clicked(self, k):
        ph = self.cur_photo
        if ph is None:
            return
        if k == "nvt":
            ph.orientation = [] if ph.orientation == ["nvt"] else ["nvt"]
        else:
            cur = [o for o in ph.orientation if o != "nvt"]
            if k in cur:
                cur.remove(k)
            else:
                cur = (cur + [k])[-2:]          # hoogstens twee richtingen (hoekopname)
            ph.orientation = cur
            # zelfde label -> zelfde richting (alleen waar nog niets is ingevuld)
            if ph.label.strip():
                for other in self.prj.photos:
                    if other is not ph and other.label.strip().lower() == ph.label.strip().lower() \
                            and not other.orientation:
                        other.orientation = list(cur)
        self._sync_dir_buttons(ph)
        self.mark_dirty()

    def _dir_same_as_previous(self):
        row = self.desc_list.currentRow()
        if row <= 0 or self.cur_photo is None:
            return
        self.cur_photo.orientation = list(self._desc_photos[row - 1].orientation)
        self._sync_dir_buttons(self.cur_photo)
        self.mark_dirty()

    def _fill_ref_combo(self, ph):
        was = self._loading
        self._loading = True
        self.cb_ref.clear()
        self.cb_ref.addItem("geen", 0)
        for i in range(1, len(ph.markers) + 1):
            self.cb_ref.addItem(f"punt {i}", i)
        self.cb_ref.setCurrentIndex(max(0, self.cb_ref.findData(ph.reference if ph.reference <= len(ph.markers) else 0)))
        self._loading = was

    def _ref_changed(self, *a):
        if self._loading or self.cur_photo is None:
            return
        self.cur_photo.reference = self.cb_ref.currentData() or 0
        self._refresh_desc_view()
        self.mark_dirty()

    def _marker_added(self, x, y):
        if self.cur_photo is None:
            return
        if len(self.cur_photo.markers) >= 9:
            self.statusBar().showMessage("Maximaal 9 meetpunten per beeld.", 4000)
            return
        self.cur_photo.markers.append([round(x, 4), round(y, 4)])
        self._fill_ref_combo(self.cur_photo)
        self._refresh_desc_view()
        self.mark_dirty()

    def _marker_removed(self, idx):
        if self.cur_photo is None:
            return
        self.cur_photo.markers.pop(idx)
        if self.cur_photo.reference == idx + 1:
            self.cur_photo.reference = 0
        elif self.cur_photo.reference > idx + 1:
            self.cur_photo.reference -= 1
        self._fill_ref_combo(self.cur_photo)
        self._refresh_desc_view()
        self.mark_dirty()

    def _markers_clear(self):
        if self.cur_photo is None:
            return
        self.cur_photo.markers.clear()
        self.cur_photo.reference = 0
        self._fill_ref_combo(self.cur_photo)
        self._refresh_desc_view()
        self.mark_dirty()

    def _override_changed(self, *a):
        if self._loading or self.cur_photo is None:
            return
        lo, hi = self._spin_val(self.sp_ov_lo), self._spin_val(self.sp_ov_hi)
        if self.cb_override.isChecked() and lo is not None and hi is not None and hi > lo:
            self.cur_photo.scale_override = [lo, hi]
        else:
            self.cur_photo.scale_override = None
        self._refresh_desc_view()
        self.mark_dirty()

    def _finding_changed(self, *a):
        if self._loading or self.cur_photo is None:
            return
        key = self.cb_finding.currentData()
        ph = self.cur_photo
        ph.finding = key or ""
        if key and not ph.assessment:
            self.cb_assess.setCurrentIndex(self.cb_assess.findData(texts.FINDINGS[key][3]))
        if key and not ph.comment.strip() and not ph.advice.strip():
            self._fill_standard_text()
        self._desc_changed()

    def _fill_standard_text(self):
        key = self.cb_finding.currentData()
        if not key or self.cur_photo is None:
            return
        _, comment, advice, _ = texts.FINDINGS[key]
        if self.ed_comment.toPlainText().strip() and self.ed_comment.toPlainText().strip() != comment:
            if QMessageBox.question(self, "Standaardtekst",
                                    "De huidige toelichting vervangen door de standaardtekst?") != QMessageBox.Yes:
                return
        self.ed_comment.setPlainText(comment)
        self.ed_advice.setPlainText(advice)

    def _desc_changed(self, *a):
        if self._loading or self.cur_photo is None:
            return
        ph = self.cur_photo
        ph.label = self.ed_label.text()
        ph.finding = self.cb_finding.currentData() or ""
        ph.assessment = self.cb_assess.currentData() or ""
        ph.comment = self.ed_comment.toPlainText()
        ph.advice = self.ed_advice.toPlainText()
        row = self.desc_list.currentRow()
        if row >= 0:
            self.desc_list.item(row).setText(self._desc_item_text(row + 1, ph))
        self.mark_dirty()

    # ------------------------------------------------------------- tab 4
    def _build_summary_tab(self):
        w = QWidget()
        lay = QGridLayout(w)
        fixed = QTextBrowser()
        fixed.setMaximumHeight(170)
        fixed.setHtml("<p style='color:#5f6b73'><i>Vaste inleiding (staat altijd in het rapport):</i></p>" +
                      "".join(f"<p>{p.format(datum='[datum]')}</p>" for p in texts.INTRO))
        self.ed_intro = QPlainTextEdit()
        self.ed_intro.setPlaceholderText("Eigen aanvulling op de inleiding (optioneel), bijv. de aanleiding van de scan.")
        self.ed_concl = QPlainTextEdit()
        self.ed_concl.setPlaceholderText("Samenvatting: wat zijn de belangrijkste bevindingen? Lege regel = nieuwe alinea.")
        self.ed_adv = QPlainTextEdit()
        self.ed_adv.setPlaceholderText("Advies: wat raad je de bewoner aan, in volgorde van belang?")
        lay.addWidget(fixed, 0, 0, 1, 2)
        lay.addWidget(QLabel("<b>Aanvulling inleiding</b>"), 1, 0)
        lay.addWidget(self.ed_intro, 2, 0, 1, 2)
        lay.addWidget(QLabel("<b>Samenvatting</b>"), 3, 0)
        lay.addWidget(self.ed_concl, 4, 0, 1, 2)
        lay.addWidget(QLabel("<b>Advies</b>"), 5, 0)
        lay.addWidget(self.ed_adv, 6, 0, 1, 2)
        for ed in (self.ed_intro, self.ed_concl, self.ed_adv):
            ed.textChanged.connect(self._summary_changed)
        return w

    def _summary_changed(self):
        if self._loading or not self.prj:
            return
        self.prj.intro_extra = self.ed_intro.toPlainText()
        self.prj.conclusion = self.ed_concl.toPlainText()
        self.prj.advice_summary = self.ed_adv.toPlainText()
        self.mark_dirty()

    # ------------------------------------------------------------- tab 5
    def _build_report_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.checks_view = QTextBrowser()
        lay.addWidget(QLabel("<b>Controle op het protocol</b> — waarschuwingen komen in de technische bijlage; "
                             "rode punten moeten eerst worden opgelost."))
        lay.addWidget(self.checks_view, 1)
        hb = QHBoxLayout()
        self.btn_report = QPushButton("Rapport maken (PDF en Word)")
        self.btn_report.setMinimumHeight(40)
        self.btn_report.clicked.connect(self.make_report)
        self.btn_open_pdf = QPushButton("PDF openen")
        self.btn_open_pdf.clicked.connect(lambda: self._last_pdf and _open_path(self._last_pdf))
        self.btn_open_dir = QPushButton("Rapportmap openen")
        self.btn_open_dir.clicked.connect(lambda: self._last_pdf and _open_path(self._last_pdf.parent))
        self.btn_open_pdf.setEnabled(False)
        self.btn_open_dir.setEnabled(False)
        self.cb_large = QCheckBox("Grote letter (één beeld per pagina)")
        self.cb_large.toggled.connect(self._large_changed)
        self.cb_large.setVisible(protocol.SHOW_LARGE_PRINT_OPTION)
        hb.addWidget(self.cb_large)
        hb.addWidget(self.btn_report)
        hb.addWidget(self.btn_open_pdf)
        hb.addWidget(self.btn_open_dir)
        hb.addStretch(1)
        lay.addLayout(hb)
        self._last_pdf = None
        return w

    def _large_changed(self, on):
        if self._loading or not self.prj:
            return
        self.prj.large_print = bool(on)
        self.mark_dirty()

    @staticmethod
    def _checks_html(cs):
        if not cs:
            return "<span style='color:#2e7d32'>✓ Geen opmerkingen</span>"
        return "<br>".join(f"<span style='color:{LEVEL_COLORS[c.level]}'><b>{LEVEL_ICONS[c.level]}</b> "
                           f"{texts.CHECK_LEVEL_LABELS[c.level]}: {c.text}</span>" for c in cs)

    def _refresh_checks(self):
        pc = chk.project_checks(self.prj)
        html = ["<h3>Project</h3>", self._checks_html(pc), "<h3>Geselecteerde beelden</h3>"]
        photos = sorted(self.prj.selected_photos, key=lambda p: p.taken_utc)
        dlg, cb = progress_dialog(self, "Beelden controleren…")
        for i, ph in enumerate(photos, 1):
            cb(i, len(photos), f"Controle {ph.name}")
            cs = [c for c in chk.photo_checks(self.prj, ph, self.cache) if c.level != "ok"]
            html.append(f"<p><b>Beeld {i}</b> · {ph.label or ph.name}<br>{self._checks_html(cs)}</p>")
        dlg.close()
        self.checks_view.setHtml("".join(html))
        self.btn_report.setEnabled(chk.worst(pc) != "error")

    def make_report(self):
        if not self.prj:
            return
        pc = chk.project_checks(self.prj)
        if chk.worst(pc) == "error":
            QMessageBox.warning(self, "Rapport", "Los eerst de rode punten op.")
            return
        if self.prj.weather:
            a = wx.assess(self.prj)
            if a.verdict in ("redelijk", "ongunstig"):
                kop = ("De weersomstandigheden waren ONGUNSTIG." if a.verdict == "ongunstig"
                       else "De weersomstandigheden waren niet ideaal.")
                tekst = (kop + "\n\n" + "\n".join("• " + r for r in a.reasons) +
                         "\n\nHet rapport krijgt hierover een duidelijke kanttekening (voorblad en samenvatting). "
                         "Controleer of de samenvatting en de beoordelingen daar rekening mee houden."
                         "\n\nRapport nu maken?")
                box = QMessageBox(QMessageBox.Warning if a.verdict == "ongunstig" else QMessageBox.Information,
                                  "Let op: weer tijdens de scan", tekst, QMessageBox.Yes | QMessageBox.No, self)
                box.button(QMessageBox.Yes).setText("Rapport maken")
                box.button(QMessageBox.No).setText("Eerst aanpassen")
                if box.exec() != QMessageBox.Yes:
                    return
        self.save()
        dlg, cb = progress_dialog(self, "Rapport maken…")
        try:
            pdf, docx = export(self.prj, self.cache, progress=cb)
        except PermissionError:
            dlg.close()
            QMessageBox.critical(self, "Rapport", "Het rapport kon niet worden opgeslagen. Staat het PDF- of "
                                                  "Word-bestand nog open? Sluit het en probeer opnieuw.")
            return
        except Exception as exc:
            dlg.close()
            QMessageBox.critical(self, "Rapport", f"Er ging iets mis bij het maken van het rapport:\n{exc}\n\n"
                                 + traceback.format_exc(limit=3))
            return
        dlg.close()
        self._last_pdf = pdf
        self.btn_open_pdf.setEnabled(True)
        self.btn_open_dir.setEnabled(True)
        QMessageBox.information(self, "Rapport klaar", f"Opgeslagen:\n{pdf.name}\n{docx.name}\n\nin {pdf.parent}")

    # ------------------------------------------------------------- project
    def _set_enabled(self, on):
        for i in range(self.tabs.count()):
            self.tabs.widget(i).setEnabled(on)

    def import_folder(self):
        if not self.maybe_save():
            return
        start = self.settings.value("last_import", str(Path.home()))
        d = QFileDialog.getExistingDirectory(self, "Map of SD-kaart met FLIR-beelden", start)
        if not d:
            return
        self.settings.setValue("last_import", d)
        root = self.storage_root()
        root.mkdir(parents=True, exist_ok=True)
        try:
            dlg = ImportDialog(Path(d), root, cfg.default_coaches(), self,
                               gap_minutes=cfg.session_gap(), clock=cfg.camera_clock(), place=cfg.default_place())
        except Exception as exc:
            QMessageBox.critical(self, "Importeren", f"Inlezen mislukt: {exc}")
            return
        if dlg.exec() and dlg.created:
            self.settings.setValue("coaches", dlg.coaches.text())
            for p in dlg.created:
                self._add_recent(p.path)
            # binnen/buiten bepalen
            for prj in dlg.created:
                for ph in prj.photos:
                    if ph.radiometric:
                        try:
                            ph.kind = guess_kind(self.cache.get(prj.photo_path(ph)))
                        except Exception:
                            pass
                prj.save()
            self.load_project(dlg.created[0].path)
            if len(dlg.created) > 1:
                QMessageBox.information(self, "Importeren",
                                        f"{len(dlg.created)} projecten gemaakt. De andere vind je onder "
                                        "Bestand › Recente projecten.")

    def open_project(self):
        if not self.maybe_save():
            return
        f, _ = QFileDialog.getOpenFileName(self, "Project openen", str(self.storage_root()), "Project (project.json)")
        if f:
            self.load_project(Path(f).parent)

    def load_project(self, folder: Path):
        try:
            prj = Project.load(folder)
        except Exception as exc:
            QMessageBox.critical(self, "Project openen", f"Kan project niet openen:\n{exc}")
            return
        self.prj = prj
        self._temps_cache.clear()
        self._add_recent(folder)
        self._loading = True
        p = prj
        self.ed_address.setText(p.address)
        self.ed_place.setText(p.place)
        self.ed_resident.setText(p.resident)
        self.ed_coaches.setText(", ".join(p.coaches))
        self.lb_date.setText(p.scan_date or "–")
        self.sp_out.setValue(p.outdoor_temp if p.outdoor_temp is not None else self.sp_out.minimum())
        self.sp_in.setValue(p.indoor_temp if p.indoor_temp is not None else self.sp_in.minimum())
        self.sp_rh.setValue(int(round((p.relative_humidity or 0) * 100)))
        for key, (wdg, kind) in self.cl_widgets.items():
            v = p.checklist.get(key)
            if kind == "getal":
                wdg.setValue(-1 if v is None else int(v))
            elif kind == "janee":
                wdg.setCurrentIndex(0 if v is None else (1 if v else 2))
            elif kind.startswith("vrij:"):
                wdg.setEditText(str(v) if v else "niet ingevuld")
            else:
                idx = wdg.findText(str(v)) if v else 0
                wdg.setCurrentIndex(max(idx, 0))
        self.sp_so_lo.setValue(p.scale_outdoor[0])
        self.sp_so_hi.setValue(p.scale_outdoor[1])
        self.sp_si_lo.setValue(p.scale_indoor[0])
        self.sp_si_hi.setValue(p.scale_indoor[1])
        self.cb_palette.setCurrentIndex(max(0, self.cb_palette.findData(p.palette)))
        self.cb_clock.setCurrentIndex(max(0, self.cb_clock.findData(p.camera_clock)))
        self.cb_huischeck.setChecked(p.use_huischeck)
        self.cb_large.setChecked(p.large_print)
        self._show_external()
        self.ed_intro.setPlainText(p.intro_extra)
        self.ed_concl.setPlainText(p.conclusion)
        self.ed_adv.setPlainText(p.advice_summary)
        self._loading = False
        self._house_changed()
        self.dirty = False
        self._set_enabled(True)
        self._fill_grid()
        self.tabs.setCurrentIndex(0 if p.outdoor_temp is None else 1)
        self._update_title()

    def _add_recent(self, folder):
        rec = [str(folder)] + [r for r in (self.settings.value("recent", [], list) or []) if r != str(folder)]
        self.settings.setValue("recent", rec[:12])
        self._fill_recent()

    def _tab_changed(self, idx):
        if not self.prj:
            return
        if idx == 1:
            self._fill_grid()
        elif idx == 2:
            self._fill_desc_list()
        elif idx == 4:
            self._refresh_checks()

    def mark_dirty(self):
        if self._loading:
            return
        self.dirty = True
        self._update_title()
        self._autosave.start()

    def save(self):
        if self.prj and self.dirty:
            try:
                self.prj.save()
                self.dirty = False
                self.statusBar().showMessage("Opgeslagen", 2000)
            except Exception as exc:
                QMessageBox.critical(self, "Opslaan", f"Opslaan mislukt:\n{exc}")
        self._update_title()

    def maybe_save(self) -> bool:
        if self.prj and self.dirty:
            self.save()
        return True

    def open_folder(self):
        if self.prj:
            _open_path(self.prj.path)

    def _update_title(self):
        t = APP_NAME
        if self.prj:
            t = f"{self.prj.address or self.prj.path.name}{' •' if self.dirty else ''} — {APP_NAME}"
        self.setWindowTitle(t)

    def closeEvent(self, e):
        self.maybe_save()
        e.accept()
