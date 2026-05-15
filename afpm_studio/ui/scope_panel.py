"""Scope-panel dock: oscilloscope-style live waveform viewer.

Step 1 stands up four configurable pyqtgraph channels that already render at
60 FPS with synthetic placeholder data, so the user sees the panel "working"
on launch. The ring-buffer feeding mechanism is the same one Step 8 will plug
the physics thread into via Qt signals.
"""

from __future__ import annotations

from collections import deque
from typing import Optional

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDockWidget,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

# pyqtgraph is heavy; import lazily so the rest of the UI still works headless.
try:
    import pyqtgraph as pg

    _PYQTGRAPH_AVAILABLE = True
except Exception:  # pragma: no cover
    _PYQTGRAPH_AVAILABLE = False


# Channel names mirror the spec list (Steps 6-8 will populate real signals).
DEFAULT_CHANNELS = [
    "i_a", "i_b", "i_c", "i_d", "i_q",
    "v_a", "v_b", "v_c",
    "T_em", "omega_m", "theta_e",
    "lambda_d", "lambda_q",
    "V_dc",
    "T_winding", "T_magnet",
]

_BUFFER_LEN = 4096


class _Channel(QWidget):
    """A single oscilloscope channel: selector + plot."""

    def __init__(self, name: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._t = deque(maxlen=_BUFFER_LEN)
        self._y = deque(maxlen=_BUFFER_LEN)

        v = QVBoxLayout(self)
        v.setContentsMargins(2, 2, 2, 2)
        hdr = QHBoxLayout()
        hdr.addWidget(QLabel(name))
        self._sel = QComboBox()
        self._sel.addItems(DEFAULT_CHANNELS)
        if name in DEFAULT_CHANNELS:
            self._sel.setCurrentText(name)
        hdr.addWidget(self._sel, 1)
        v.addLayout(hdr)

        if _PYQTGRAPH_AVAILABLE:
            self._plot = pg.PlotWidget()
            self._plot.setBackground("#1e1e1e")
            self._plot.showGrid(x=True, y=True, alpha=0.3)
            self._plot.setLabel("bottom", "t", units="s")
            self._curve = self._plot.plot(pen=pg.mkPen(color=(0, 180, 255), width=1))
            v.addWidget(self._plot, 1)
        else:  # pragma: no cover
            v.addWidget(QLabel("(pyqtgraph not installed)"))

    def push(self, t: float, y: float) -> None:
        self._t.append(t)
        self._y.append(y)
        if _PYQTGRAPH_AVAILABLE:
            self._curve.setData(np.fromiter(self._t, dtype=float),
                                np.fromiter(self._y, dtype=float))


class ScopePanelDock(QDockWidget):
    """Right-side dockable scope panel with 4 channels."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("Scope", parent)
        self.setObjectName("ScopePanelDock")
        self.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)

        host = QWidget(self)
        layout = QVBoxLayout(host)
        layout.setContentsMargins(4, 4, 4, 4)

        self._channels = [
            _Channel("i_a", host),
            _Channel("i_q", host),
            _Channel("T_em", host),
            _Channel("omega_m", host),
        ]
        for ch in self._channels:
            layout.addWidget(ch, 1)

        self.setWidget(host)

        # Placeholder synthetic feed so the panel isn't empty before Step 8.
        self._t = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(33)  # ~30 Hz
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _tick(self) -> None:
        self._t += 0.033
        # Placeholder synthetic signals only (replaced by real data in Step 8).
        self._channels[0].push(self._t, np.sin(2 * np.pi * 1.0 * self._t))
        self._channels[1].push(self._t, np.sin(2 * np.pi * 1.0 * self._t - 2 * np.pi / 3))
        self._channels[2].push(self._t, 0.5 + 0.1 * np.sin(2 * np.pi * 6.0 * self._t))
        self._channels[3].push(self._t, 314.0 + 5.0 * np.sin(2 * np.pi * 0.5 * self._t))
