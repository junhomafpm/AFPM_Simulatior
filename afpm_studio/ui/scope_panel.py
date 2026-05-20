"""Scope-panel dock: oscilloscope-style live waveform viewer.

Four channels with a configurable signal selector each. Samples are
pushed externally via :meth:`push_sample` -- the MainWindow forwards
:sig:`PhysicsEngine.state_changed` here, so plots advance in lock-step
with the simulated time axis (no synthetic ticker).
"""

from __future__ import annotations

from collections import deque

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDockWidget,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

try:
    import pyqtgraph as pg

    _PYQTGRAPH_AVAILABLE = True
except Exception:  # pragma: no cover
    _PYQTGRAPH_AVAILABLE = False


# Signal channels published by the engine. The labels match
# :class:`afpm_studio.sim.PhysicsEngine.state_changed` arguments where
# applicable; others are derived (e.g. rpm from omega_m).
SIGNAL_CHANNELS: dict[str, str] = {
    "omega_m [rad/s]":     "omega",
    "speed [rpm]":         "rpm",
    "theta_m [deg]":       "theta_m_deg",
    "theta_e [deg]":       "theta_e_deg",
    "T_em [Nm]":           "T_em",
    "T_ref [Nm]":          "T_ref",
    "i_q [A]":             "iq",
    # --- diagnostics (loss + thermal + dq) ---
    "P_copper [W]":        "P_copper",
    "P_iron [W]":          "P_iron",
    "P_magnet [W]":        "P_magnet",
    "Efficiency [%]":      "eta_percent",
    "T_winding [°C]":      "T_winding",
    "T_iron [°C]":         "T_iron",
    "T_magnet [°C]":       "T_magnet",
    "L_d [mH]":            "L_d_mH",
    "L_q [mH]":            "L_q_mH",
}

_BUFFER_LEN = 4096


class _Channel(QWidget):
    """A single oscilloscope channel: selector + plot."""

    def __init__(
        self,
        default_signal: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._t: deque[float] = deque(maxlen=_BUFFER_LEN)
        self._y: deque[float] = deque(maxlen=_BUFFER_LEN)
        self._selected_key: str = SIGNAL_CHANNELS[default_signal]

        v = QVBoxLayout(self)
        v.setContentsMargins(2, 2, 2, 2)

        hdr = QHBoxLayout()
        hdr.addWidget(QLabel("ch"))
        self._sel = QComboBox()
        self._sel.addItems(SIGNAL_CHANNELS.keys())
        self._sel.setCurrentText(default_signal)
        self._sel.currentTextChanged.connect(self._on_signal_changed)
        hdr.addWidget(self._sel, 1)
        v.addLayout(hdr)

        if _PYQTGRAPH_AVAILABLE:
            self._plot = pg.PlotWidget()
            self._plot.setBackground("#1e1e1e")
            self._plot.showGrid(x=True, y=True, alpha=0.3)
            self._plot.setLabel("bottom", "t", units="s")
            self._curve = self._plot.plot(
                pen=pg.mkPen(color=(0, 180, 255), width=1)
            )
            v.addWidget(self._plot, 1)
        else:  # pragma: no cover
            v.addWidget(QLabel("(pyqtgraph not installed)"))

    @property
    def selected_key(self) -> str:
        return self._selected_key

    def push(self, t: float, y: float) -> None:
        self._t.append(t)
        self._y.append(y)
        if _PYQTGRAPH_AVAILABLE:
            self._curve.setData(
                np.fromiter(self._t, dtype=float),
                np.fromiter(self._y, dtype=float),
            )

    def clear(self) -> None:
        self._t.clear()
        self._y.clear()
        if _PYQTGRAPH_AVAILABLE:
            self._curve.setData([], [])

    def _on_signal_changed(self, label: str) -> None:
        self._selected_key = SIGNAL_CHANNELS.get(label, self._selected_key)
        self.clear()


class ScopePanelDock(QDockWidget):
    """Right-side dockable scope panel with 4 channels."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Scope", parent)
        self.setObjectName("ScopePanelDock")
        self.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)

        host = QWidget(self)
        layout = QVBoxLayout(host)
        layout.setContentsMargins(4, 4, 4, 4)

        self._channels: list[_Channel] = [
            _Channel("speed [rpm]", host),
            _Channel("T_em [Nm]", host),
            _Channel("i_q [A]", host),
            _Channel("theta_m [deg]", host),
        ]
        for ch in self._channels:
            layout.addWidget(ch, 1)

        self.setWidget(host)

    # ---- public API used by MainWindow ------------------------------------
    def push_sample(self, sample: dict[str, float]) -> None:
        """Push one engine sample to all 4 channels (each picks its own key)."""
        t = sample.get("t", 0.0)
        for ch in self._channels:
            key = ch.selected_key
            if key in sample:
                ch.push(t, sample[key])

    def clear_all(self) -> None:
        for ch in self._channels:
            ch.clear()
