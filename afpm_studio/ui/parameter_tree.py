"""Parameter-tree dock.

Implements the left-hand hierarchical parameter editor described in the spec.
Step 1 populates the tree with the full design-parameter schema and lets the
user edit numeric values inline (double-click the *Value* column or press F2).

Each leaf row stores:

* a *name* (display label),
* a *value* (held internally in SI),
* a *display unit*,
* a *tooltip* describing physical meaning and typical range.

When a value changes, :sig:`parameter_changed` fires with the full
slash-separated path and the new SI value.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field

from loguru import logger
from PySide6.QtCore import QModelIndex, Qt, Signal
from PySide6.QtWidgets import (
    QDockWidget,
    QHeaderView,
    QStyledItemDelegate,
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
    children: list[ParamDef] = field(default_factory=list)

    def as_quantity(self) -> Quantity:
        return Quantity.from_user(self.default_user, self.unit)


# ---------------------------------------------------------------------------
# Default schema. Mirrors PROMPT.md "COMPLETE PARAMETER LIST".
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
                ParamDef("lambda_PM", 0.08, "Wb", "PM flux linkage (per phase, peak)."),
                ParamDef("T_cog amplitude", 0.05, "Nm", "Peak cogging torque (open-circuit)."),
                ParamDef("h6 ratio", 0.04, "-", "6th harmonic / mean torque ratio."),
                ParamDef("h12 ratio", 0.015, "-", "12th harmonic / mean torque ratio."),
            ],
        ),
        ParamDef(
            "Drive",
            0,
            "-",
            "Live operating point (read by the physics engine).",
            children=[
                ParamDef("T_ref", 0.5, "Nm", "Torque reference fed to the outer torque PI."),
                ParamDef("T_load", 0.0, "Nm", "Mechanical load torque (constant)."),
                ParamDef("J inertia", 0.01, "kgm2", "Rotor + reduced-load inertia."),
                ParamDef("B_visc", 0.02, "Nms", "Viscous damping coefficient."),
                ParamDef("Ripple comp", 0.0, "-", "1 = ripple compensator ON, 0 = OFF."),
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


# Units that are either dimensionless or already SI -- skip Quantity conversion.
_NON_SI_UNITS = {
    "-", "", "L/min", "1/K", "T", "V", "us", "kHz",
    "Wb", "Nm", "Nms", "kgm2",
}

# Map display-name -> normalized key used by viewport / geometry builders.
GEOM_KEY_MAP: dict[str, str] = {
    "Outer diameter D_o": "D_o",
    "Inner diameter D_i": "D_i",
    "Axial length L_axial": "L_axial",
    "Airgap g": "g",
    "Magnet thickness h_m": "h_m",
    "Pole-arc ratio alpha_p": "alpha_p",
    "Pole pairs p": "p_pairs",
    "Slot count Q_s": "Q",
}


class _ValueColumnDelegate(QStyledItemDelegate):
    """Restrict editing to column 1 (the Value column)."""

    def createEditor(self, parent, option, index: QModelIndex):  # noqa: N802
        if index.column() != 1:
            return None  # disables editing on Name / Unit columns
        return super().createEditor(parent, option, index)


class ParameterTreeDock(QDockWidget):
    """Hierarchical parameter editor (left dock).

    Signals
    -------
    parameter_changed : (path: str, si_value: float)
        Emitted whenever the user successfully edits a leaf value.
    """

    parameter_changed = Signal(str, float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Parameters", parent)
        self.setObjectName("ParameterTreeDock")
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)

        self._tree = QTreeWidget(self)
        self._tree.setColumnCount(3)
        self._tree.setHeaderLabels(["Parameter", "Value", "Unit"])
        self._tree.setAlternatingRowColors(True)
        self._tree.setUniformRowHeights(True)
        self._tree.setEditTriggers(
            QTreeWidget.EditTrigger.DoubleClicked
            | QTreeWidget.EditTrigger.EditKeyPressed
            | QTreeWidget.EditTrigger.AnyKeyPressed
        )
        self._tree.setItemDelegate(_ValueColumnDelegate(self._tree))
        self._tree.setToolTip(
            "Double-click the Value column (or press F2) to edit a parameter.\n"
            "Numeric values only; invalid edits are reverted."
        )
        self._tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.setWidget(self._tree)

        self._suspend_signals = False
        self._tree.itemChanged.connect(self._on_item_changed)

        self.load_defaults()

    # ---------------------------------------------------------------------------
    # Population
    # ---------------------------------------------------------------------------
    def load_defaults(self) -> None:
        """Populate the tree from the canonical default schema."""
        self._suspend_signals = True
        try:
            self._tree.clear()
            for entry in _schema():
                self._add_node(self._tree.invisibleRootItem(), entry)
            self._tree.expandToDepth(0)
        finally:
            self._suspend_signals = False

    def _add_node(self, parent: QTreeWidgetItem, entry: ParamDef) -> None:
        item = QTreeWidgetItem(parent)
        item.setText(0, entry.name)
        item.setToolTip(0, entry.tooltip)
        if not entry.children:
            item.setText(1, f"{entry.default_user:g}")
            item.setText(2, entry.unit if entry.unit != "-" else "")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
            item.setData(1, Qt.ItemDataRole.UserRole, entry)
        for child in entry.children:
            self._add_node(item, child)

    # ---------------------------------------------------------------------------
    # Editing
    # ---------------------------------------------------------------------------
    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._suspend_signals or column != 1:
            return
        entry: ParamDef | None = item.data(1, Qt.ItemDataRole.UserRole)
        if entry is None:
            return
        raw = item.text(1).strip().replace(",", ".")
        try:
            new_val = float(raw)
        except ValueError:
            logger.warning("Invalid number for {!r}: {!r}; reverting.", entry.name, item.text(1))
            self._suspend_signals = True
            try:
                item.setText(1, f"{entry.default_user:g}")
            finally:
                self._suspend_signals = False
            return

        entry.default_user = new_val
        path = self._item_path(item)
        if entry.unit in _NON_SI_UNITS:
            si_value = new_val
        else:
            try:
                si_value = Quantity.from_user(new_val, entry.unit).si
            except KeyError:
                si_value = new_val
        logger.info("Parameter changed: {} = {:g} {}", path, new_val, entry.unit)
        self.parameter_changed.emit(path, si_value)

    def _item_path(self, item: QTreeWidgetItem) -> str:
        parts: list[str] = []
        cur: QTreeWidgetItem | None = item
        while cur is not None and cur.parent() is not None:
            parts.append(cur.text(0))
            cur = cur.parent()
        if cur is not None:
            parts.append(cur.text(0))
        return "/".join(reversed(parts))

    # ---------------------------------------------------------------------------
    # Geometry snapshot for viewport
    # ---------------------------------------------------------------------------
    def current_geom_params(self) -> dict[str, float]:
        """Return SI values for geometry-relevant parameters.

        Keys: ``D_o``, ``D_i``, ``L_axial``, ``g``, ``h_m``, ``alpha_p``,
        ``p_pairs``, ``Q``. Missing or unparseable entries fall back to the
        schema default.
        """
        result: dict[str, float] = {}

        def walk(item: QTreeWidgetItem) -> None:
            for i in range(item.childCount()):
                ch = item.child(i)
                entry: ParamDef | None = ch.data(1, Qt.ItemDataRole.UserRole)
                if entry is not None and ch.text(0) in GEOM_KEY_MAP:
                    try:
                        v = float(ch.text(1))
                    except ValueError:
                        v = entry.default_user
                    if entry.unit not in _NON_SI_UNITS:
                        with contextlib.suppress(KeyError):
                            v = Quantity.from_user(v, entry.unit).si
                    result[GEOM_KEY_MAP[ch.text(0)]] = v
                walk(ch)

        walk(self._tree.invisibleRootItem())
        return result

    def current_engine_params(self) -> dict[str, float]:
        """Return SI values for every leaf, keyed by full slash-path.

        :class:`afpm_studio.ui.main_window.MainWindow` uses this snapshot
        to seed :class:`afpm_studio.sim.PhysicsEngine` at startup and
        whenever the default schema is reloaded (File -> New).
        """
        result: dict[str, float] = {}

        def walk(item: QTreeWidgetItem, parts: list[str]) -> None:
            for i in range(item.childCount()):
                ch = item.child(i)
                ch_parts = [*parts, ch.text(0)]
                entry: ParamDef | None = ch.data(1, Qt.ItemDataRole.UserRole)
                if entry is not None:
                    try:
                        v = float(ch.text(1))
                    except ValueError:
                        v = entry.default_user
                    if entry.unit not in _NON_SI_UNITS:
                        with contextlib.suppress(KeyError):
                            v = Quantity.from_user(v, entry.unit).si
                    # Skip the leading group separator; use slash path.
                    result["/".join(ch_parts)] = v
                walk(ch, ch_parts)

        walk(self._tree.invisibleRootItem(), [])
        return result

    def pole_pairs(self) -> int:
        """Convenience: current pole-pair count as an int (default 8)."""
        params = self.current_geom_params()
        return max(1, int(round(params.get("p_pairs", 8))))
