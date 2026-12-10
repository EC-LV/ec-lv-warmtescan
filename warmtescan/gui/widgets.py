"""Herbruikbare GUI-onderdelen."""

from __future__ import annotations

import numpy as np
from PIL import Image
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QLabel, QSizePolicy


def pil_to_pixmap(img: Image.Image) -> QPixmap:
    img = img.convert("RGB")
    data = img.tobytes("raw", "RGB")
    qimg = QImage(data, img.width, img.height, 3 * img.width, QImage.Format_RGB888)
    return QPixmap.fromImage(qimg.copy())


class ThermalView(QLabel):
    """Toont een warmtebeeld. Klik = meetpunt toevoegen, rechtsklik = dichtstbijzijnde verwijderen.
    Bij bewegen van de muis wordt de temperatuur onder de cursor gemeld."""

    markerAdded = Signal(float, float)
    markerRemoved = Signal(int)
    hovered = Signal(float)          # temperatuur, NaN buiten beeld

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(320, 240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.setStyleSheet("background:#20262b;")
        self._img: Image.Image | None = None
        self._temps: np.ndarray | None = None
        self._markers: list[list[float]] = []
        self.editable = True

    def set_image(self, img: Image.Image | None, temps: np.ndarray | None, markers):
        self._img = img
        self._temps = temps
        self._markers = markers or []
        self._update_pixmap()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._update_pixmap()

    def _update_pixmap(self):
        if self._img is None:
            self.clear()
            self.setText("Geen beeld")
            return
        pm = pil_to_pixmap(self._img)
        self.setPixmap(pm.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _to_rel(self, pos: QPointF):
        pm = self.pixmap()
        if pm is None or pm.isNull():
            return None
        ox = (self.width() - pm.width()) / 2
        oy = (self.height() - pm.height()) / 2
        x = (pos.x() - ox) / max(pm.width() - 1, 1)
        y = (pos.y() - oy) / max(pm.height() - 1, 1)
        if 0 <= x <= 1 and 0 <= y <= 1:
            return x, y
        return None

    def mouseMoveEvent(self, e):
        rel = self._to_rel(e.position())
        if rel is None or self._temps is None:
            self.hovered.emit(float("nan"))
            return
        h, w = self._temps.shape
        self.hovered.emit(float(self._temps[int(round(rel[1] * (h - 1))), int(round(rel[0] * (w - 1)))]))

    def leaveEvent(self, e):
        self.hovered.emit(float("nan"))

    def mousePressEvent(self, e):
        if not self.editable:
            return
        rel = self._to_rel(e.position())
        if rel is None:
            return
        if e.button() == Qt.LeftButton:
            self.markerAdded.emit(rel[0], rel[1])
        elif e.button() == Qt.RightButton and self._markers:
            d = [(m[0] - rel[0]) ** 2 + (m[1] - rel[1]) ** 2 for m in self._markers]
            self.markerRemoved.emit(int(np.argmin(d)))
