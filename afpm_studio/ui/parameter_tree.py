"""Parameter-tree dock.

Implements the left-hand hierarchical parameter editor described in the spec.
Step 1 populates the tree with the full design-parameter schema (read-only
defaults). Steps 2+ wire validation, sliders, and live geometry rebuild.

Each leaf row stores:

* a *name* (display label),
* a *value* (held internally in SI),
* a *display unit*,
* a *tooltip* describing physical meaning and typical range.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDockWidget,
    QHeaderView,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from ..units import Quantity


@dataclass(slots=True)
class ParamDef:
    """Static schema entry for a single design parameter."""

    name: str
    default_user: float
    unit: str
    tooltip: str = ""
    children: list["ParamDef"] = field(default_factory=list)

    def as_quantity(self) -> Quantity:
        return Quantity.from_user(self.default_user, self.unit)


# ---------------------------------------------------------------------------
# Default schema. Mirrors PROMPT.md "COMPLETE PARAMETER LIST".
# Values are *reasonable defaults* for a 15 kW YASA-class AFPM.
# ---------------------------------------------------------------------------
def _schema() -> list[ParamDef]:
    return [
        ParamDef("Topology", 0, "-", "Topology selector handled by combo (Step 2)."),
        ParamDef(
            "Geometry",
            0,
            "-",
            "AFPM core dimensions.",
            children=[
                ParamDef("Outer diameter D_o", 240.0, "mm", "Active outer diameter."),
                ParamDef("Inner diameter D_i", 150.0, "mm", "Active inner diameter."),
                ParamDef("Axial length L_axial", 40.0, "mm", "Active stack length."),
                ParamDef("Airgap g", 1.0, "mm", "Per-side mechanical airgap."),
                ParamDef("Magnet thickness h_m", 6.0, "mm", "PM axial thickness."),
                ParamDef("Pole-arc ratio alpha_p", 0.78, "-", "Magnet pole arc / pole pitch."),
                ParamDef("Pole pairs p", 8, "-", "Number of pole pairs."),
                ParamDef("Slot count Q_s", 24, "-", "Total stator slot count."),
                ParamDef("Slots/pole/phase q", 0.5, "-", "Distribution factor."),
            ],
        ),
        ParamDef(
            "Slot",
            0,
            "-",
            "Slot profile (Bezier editor in viewport from Step 3).",
            children=[
                ParamDef("Opening b_s0", 2.5, "mm", "Slot opening width."),
                ParamDef("Neck height h_s0", 1.0, "mm", "Slot neck height."),
                ParamDef("Body width b_s1", 6.0, "mm", "Slot body width near opening."),
                ParamDef("Body width b_s2", 8.0, "mm", "Slot body width near yoke."),
                ParamDef("Body height h_s1", 18.0, "mm", "Slot body height."),
            ],
        ),
        ParamDef(
            "Winding",
            0,
            "-",
            "Winding layout and conductor description.",
            children=[
                ParamDef("Turns per coil N_c", 24, "-", "Series turns per coil."),
                ParamDef("Parallel paths a", 2, "-", "Parallel current paths."),
                ParamDef("Layers", 2, "-", "1 = single layer, 2 = double layer."),
                ParamDef("End-turn extension", 18.0, "mm", "Axial end-turn projection."),
                ParamDef("Fill factor k_cu", 0.45, "-", "Slot fill factor."),
            ],
        ),
        ParamDef(
            "Magnet",
            0,
            "-",
            "Permanent magnet material and shape.",
            children=[
                ParamDef("Br at 20 degC", 1.32, "T", "Remanent flux density (e.g. N42)."),
                ParamDef("Mu_r", 1.05, "-", "Recoil relative permeability."),
                ParamDef("alpha_Br", -0.0012, "1/K", "Br temperature coefficient."),
                ParamDef("Skew angle", 0.0, "deg", "Mechanical magnet skew."),
            ],
        ),
        ParamDef(
            "Electrical",
            0,
            "-",
            "Drive operating point.",
            children=[
                ParamDef("Rated power", 15.0, "kW", "Nameplate continuous power."),
                ParamDef("DC bus voltage", 400.0, "V", "Inverter DC link."),
                ParamDef("Base speed", 3000.0, "rpm", "Knee of constant-torque region."),
                ParamDef("Max speed", 6000.0, "rpm", "Mechanical max."),
                ParamDef("Switching frequency", 10.0, "kHz", "PWM carrier."),
                ParamDef("Dead-time", 1.5, "us", "Inverter dead-time."),
            ],
        ),
        ParamDef(
            "Thermal",
            0,
            "-",
            "Cooling configuration.",
            children=[
                ParamDef("Ambient temperature", 25.0, "degC", "Ambient air temperature."),
                ParamDef("Coolant inlet temperature", 60.0, "degC", "Coolant supply."),
                ParamDef("Coolant flow rate", 5.0, "L/min", "Volumetric flow."),
            ],
        ),
    ]


class ParameterTreeDock(QDockWidget):
    """Hierarchical parameter editor (left dock)."""

    parameter_changed = Signal(str, float)  # full path, SI value

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("Parameters", parent)
        self.setObjectName("ParameterTreeDock")
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)

        self._tree = QTreeWidget(self)
        self._tree.setColumnCount(3)
        self._tree.setHeaderLabels(["Parameter", "Value", "Unit"])
        self._tree.setAlternatingRowColors(True)
        self._tree.setUniformRowHeights(True)
        self._tree.setEditTriggers(QTreeWidget.EditTrigger.NoEditTriggers)
        self._tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.setWidget(self._tree)

        self.load_defaults()

    def load_defaults(self) -> None:
        """Populate the tree from the canonical default schema."""
        self._tree.clear()
        for entry in _schema():
            self._add_node(self._tree.invisibleRootItem(), entry)
        self._tree.expandToDepth(0)

    def _add_node(self, parent: QTreeWidgetItem, entry: ParamDef) -> None:
        item = QTreeWidgetItem(parent)
        item.setText(0, entry.name)
        if not entry.children:
            item.setText(1, f"{entry.default_user:g}")
            item.setText(2, entry.unit if entry.unit != "-" else "")
        item.setToolTip(0, entry.tooltip)
        for child in entry.children:
            self._add_node(item, child)
