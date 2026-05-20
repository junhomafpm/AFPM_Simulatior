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
    QComboBox,
    QDockWidget,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QStyledItemDelegate,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..geometry import AFPMConfig, Topology
from ..units import Quantity
from .winding_designer import WindingDesignerWidget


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
        ParamDef(
            "Geometry",
            0,
            "-",
            "AFPM core dimensions.",
            children=[
                ParamDef("Outer diameter D_o", 240.0, "mm", "Active outer diameter."),
                ParamDef("Inner diameter D_i", 150.0, "mm", "Active inner diameter."),
                ParamDef("Axial length L_axial", 60.0, "mm", "Active stack length."),
                ParamDef("Airgap g", 1.0, "mm", "Per-side mechanical airgap."),
                ParamDef("Magnet thickness h_m", 6.0, "mm", "PM axial thickness."),
                ParamDef("Pole-arc ratio alpha_p", 0.78, "-", "Magnet pole arc / pole pitch."),
                ParamDef("Pole pairs p", 8, "-", "Number of pole pairs."),
                ParamDef("Slot count Q_s", 24, "-", "Total stator slot count."),
                ParamDef("Slots/pole/phase q", 0.5, "-", "Distribution factor."),
                ParamDef("Stator yoke h_yoke", 8.0, "mm", "Stator yoke (back-iron) thickness, per stator."),
                ParamDef("Rotor back h_rotor_back", 6.0, "mm", "Rotor back-iron thickness."),
                ParamDef("Shaft diameter D_shaft", 30.0, "mm", "Shaft outer diameter."),
                ParamDef("Tooth fill ratio", 0.55, "-", "Fraction of pole pitch occupied by stator tooth (Step 3: Bezier)."),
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
        # NOTE: the Winding group used to live here. It moved to the
        # "Winding" tab (WindingDesignerWidget) so users get a richer
        # editor with wire-type-dependent controls and live ballpark
        # read-outs.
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
                ParamDef("lambda_PM", 0.08, "Wb",
                         "PM peak fundamental phase flux linkage. When "
                         "the Auto-derive λ_PM toggle is ON (default), "
                         "this value is overwritten on every geometry "
                         "edit using Pyrhönen 7.66 + Carter k_C ≈ 1.05 "
                         "from B_r, h_m, g, alpha_p, turns and k_w."),
                ParamDef("Auto-derive λ_PM", 1.0, "-",
                         "1 = compute λ_PM from geometry on every edit "
                         "(recommended). 0 = honour the user-entered "
                         "λ_PM value above (calibration mode)."),
                ParamDef("Cogging scale K_cog", 0.1, "-",
                         "Multiplier on the geometry-derived cogging amplitude "
                         "(Zhu-Howe). The closed-form is correct in scaling "
                         "but ~10x optimistic in absolute level; 0.1 is a "
                         "starting point calibrated against typical NdFeB AFPM "
                         "cogging (~1-3 % of rated torque). Tune to match a "
                         "measured FFT without changing the alpha_p / Q_s / g "
                         "dependencies."),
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
    "Stator yoke h_yoke": "h_yoke",
    "Rotor back h_rotor_back": "h_rotor_back",
    "Shaft diameter D_shaft": "D_shaft",
    "Tooth fill ratio": "tooth_fill",
}


class _ValueColumnDelegate(QStyledItemDelegate):
    """Restrict editing to column 1 (the Value column)."""

    def createEditor(self, parent, option, index: QModelIndex):  # noqa: N802
        if index.column() != 1:
            return None  # disables editing on Name / Unit columns
        return super().createEditor(parent, option, index)


class ParameterTreeDock(QDockWidget):
    """Hierarchical parameter editor (left dock).

    Layout: a topology selector :class:`QComboBox` sits above the
    hierarchical :class:`QTreeWidget`.

    Signals
    -------
    parameter_changed : (path: str, si_value: float)
        Emitted whenever the user successfully edits a leaf value.
    topology_changed : (topology: Topology)
        Emitted when the user picks a new entry from the topology combo.
    """

    parameter_changed = Signal(str, float)
    topology_changed = Signal(object)  # carries Topology enum
    winding_changed = Signal(object)   # carries AFPMConfig from the Winding tab
    winding_applied = Signal(object)   # explicit Apply: cfg ready for 3D + engine

    # User-facing labels for the topology combo. Order = combo display order.
    _TOPOLOGY_LABELS: dict[Topology, str] = {
        Topology.YASA:     "YASA (yokeless, 2 stators + 1 rotor)",
        Topology.SSSR:     "SSSR (single-stator single-rotor)",
        Topology.TORUS_NS: "TORUS-NS (NS magnet alignment)",
        Topology.TORUS_NN: "TORUS-NN (NN magnet alignment)",
        Topology.CORELESS: "Coreless (zero-cogging)",
    }

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Parameters", parent)
        self.setObjectName("ParameterTreeDock")
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        # Wide enough that parameter names like "Cogging scale K_cog" /
        # "Outer diameter D_o" / "Coolant inlet temperature" don't truncate
        # under the default Stretch sizing of the Parameter column.
        self.setMinimumWidth(380)

        tabs = QTabWidget(self)

        # ----- "General" tab: topology selector + parameter tree -----------
        general = QWidget(tabs)
        outer = QVBoxLayout(general)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(4)

        topo_row = QHBoxLayout()
        topo_row.addWidget(QLabel("Topology:"))
        self._topo_combo = QComboBox()
        for topo, label in self._TOPOLOGY_LABELS.items():
            self._topo_combo.addItem(label, userData=topo)
        self._topo_combo.currentIndexChanged.connect(self._on_topology_index_changed)
        topo_row.addWidget(self._topo_combo, 1)
        outer.addLayout(topo_row)

        self._tree = QTreeWidget()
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
        outer.addWidget(self._tree, 1)
        tabs.addTab(general, "General")

        # ----- "Winding" tab: stator winding designer ----------------------
        self._winding_designer = WindingDesignerWidget(tabs)
        self._winding_designer.winding_changed.connect(self.winding_changed)
        self._winding_designer.winding_applied.connect(self.winding_applied)
        tabs.addTab(self._winding_designer, "Winding")

        self.setWidget(tabs)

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

    # ---------------------------------------------------------------------------
    # Topology selector
    # ---------------------------------------------------------------------------
    @staticmethod
    def _coerce_topology(data) -> Topology | None:
        """Robust :class:`Topology` recovery from Qt userData.

        PySide6's QVariant marshalling can downcast a :class:`StrEnum`
        member to plain ``str`` (observed in PyInstaller-bundled
        windowed exes). Coerce defensively so the rest of the code can
        treat the returned value as a real :class:`Topology`.
        """
        if data is None:
            return None
        if isinstance(data, Topology):
            return data
        try:
            return Topology(str(data))
        except ValueError:
            return None

    def current_topology(self) -> Topology:
        topo = self._coerce_topology(self._topo_combo.currentData())
        return topo if topo is not None else Topology.YASA

    def _on_topology_index_changed(self, idx: int) -> None:
        topo = self._coerce_topology(self._topo_combo.itemData(idx))
        if topo is not None:
            logger.info("Topology -> {}", topo.value)
            self.topology_changed.emit(topo)

    def _set_topology_silently(self, topo: Topology) -> None:
        """Pick *topo* without firing :sig:`topology_changed`."""
        idx = self._topo_combo.findData(topo)
        if idx < 0:
            return
        self._topo_combo.blockSignals(True)
        try:
            self._topo_combo.setCurrentIndex(idx)
        finally:
            self._topo_combo.blockSignals(False)

    def set_lambda_pm_display(self, lam_pm_wb: float) -> None:
        """Push *lam_pm_wb* (SI) into the ``Magnet/lambda_PM`` leaf
        without firing :sig:`parameter_changed`.

        Used by MainWindow to reflect the engine's derived ``λ_PM`` (from
        :func:`afpm_studio.sim.flux_linkage.estimate_lambda_pm`) back to
        the user-facing tree so the displayed value stays consistent with
        the live plant. No-op if the leaf isn't found."""
        target_path = "Magnet/lambda_PM"

        def walk(item: QTreeWidgetItem, parts: list[str]) -> bool:
            for i in range(item.childCount()):
                ch = item.child(i)
                ch_parts = [*parts, ch.text(0)]
                full = "/".join(ch_parts)
                entry: ParamDef | None = ch.data(1, Qt.ItemDataRole.UserRole)
                if entry is not None and full == target_path:
                    self._suspend_signals = True
                    try:
                        ch.setText(1, f"{lam_pm_wb:.6g}")
                        entry.default_user = lam_pm_wb
                    finally:
                        self._suspend_signals = False
                    return True
                if walk(ch, ch_parts):
                    return True
            return False

        walk(self._tree.invisibleRootItem(), [])

    # ---------------------------------------------------------------------------
    # AFPMConfig <-> tree bridge
    # ---------------------------------------------------------------------------
    def current_afpm_config(self) -> AFPMConfig:
        """Build an :class:`AFPMConfig` from the current tree + combo + winding tab."""
        params = self.current_engine_params()
        geom = self.current_geom_params()
        w = self._winding_designer.current_config()
        return AFPMConfig(
            topology=self.current_topology(),
            D_o=geom.get("D_o", 0.240),
            D_i=geom.get("D_i", 0.150),
            L_axial=geom.get("L_axial", 0.060),
            g=geom.get("g", 0.001),
            h_m=geom.get("h_m", 0.006),
            alpha_p=geom.get("alpha_p", 0.78),
            p_pairs=int(round(geom.get("p_pairs", 8))),
            Q_s=int(round(geom.get("Q", 24))),
            h_yoke=geom.get("h_yoke", 0.008),
            h_rotor_back=geom.get("h_rotor_back", 0.006),
            D_shaft=geom.get("D_shaft", 0.030),
            tooth_fill=geom.get("tooth_fill", 0.55),
            Br=params.get("Magnet/Br at 20 degC", 1.32),
            lambda_PM=params.get("Magnet/lambda_PM", 0.08),
            wire_type=w.wire_type,
            winding_pattern=w.winding_pattern,
            turns_per_coil=w.turns_per_coil,
            parallel_paths=w.parallel_paths,
            layers=w.layers,
            n_coil_splits=w.n_coil_splits,
            fill_factor=w.fill_factor,
            end_turn_extension=w.end_turn_extension,
            wire_diameter=w.wire_diameter,
            n_strands=w.n_strands,
            strand_diameter=w.strand_diameter,
            wire_width=w.wire_width,
            wire_height=w.wire_height,
        )

    def load_config(self, cfg: AFPMConfig) -> None:
        """Populate the tree (and topology combo) from *cfg*.

        Suspends :sig:`parameter_changed` for the bulk update so callers
        can decide when to trigger a rebuild (typically once at the end).
        """
        # Topology first; signal is suppressed so MainWindow can drive
        # the rebuild manually after the values land.
        self._set_topology_silently(cfg.topology)

        # Map AFPMConfig field -> parameter-tree leaf display name (in user units).
        # We invert GEOM_KEY_MAP and provide per-field unit conversion.
        cfg_to_leaf: dict[str, tuple[str, float]] = {
            "D_o":          ("Outer diameter D_o",       cfg.D_o * 1e3),
            "D_i":          ("Inner diameter D_i",       cfg.D_i * 1e3),
            "L_axial":      ("Axial length L_axial",     cfg.L_axial * 1e3),
            "g":            ("Airgap g",                 cfg.g * 1e3),
            "h_m":          ("Magnet thickness h_m",     cfg.h_m * 1e3),
            "alpha_p":      ("Pole-arc ratio alpha_p",   cfg.alpha_p),
            "p_pairs":      ("Pole pairs p",             float(cfg.p_pairs)),
            "Q":            ("Slot count Q_s",           float(cfg.Q_s)),
            "h_yoke":       ("Stator yoke h_yoke",       cfg.h_yoke * 1e3),
            "h_rotor_back": ("Rotor back h_rotor_back",  cfg.h_rotor_back * 1e3),
            "D_shaft":      ("Shaft diameter D_shaft",   cfg.D_shaft * 1e3),
            "tooth_fill":   ("Tooth fill ratio",         cfg.tooth_fill),
            "Br":           ("Br at 20 degC",            cfg.Br),
            "lambda_PM":    ("lambda_PM",                cfg.lambda_PM),
        }

        self._suspend_signals = True
        try:
            def walk(item: QTreeWidgetItem) -> None:
                for i in range(item.childCount()):
                    ch = item.child(i)
                    entry: ParamDef | None = ch.data(1, Qt.ItemDataRole.UserRole)
                    if entry is not None:
                        for _, (leaf_name, value) in cfg_to_leaf.items():
                            if ch.text(0) == leaf_name:
                                ch.setText(1, f"{value:g}")
                                entry.default_user = value
                                break
                    walk(ch)
            walk(self._tree.invisibleRootItem())
        finally:
            self._suspend_signals = False
        # Also push winding-related fields into the designer tab.
        self._winding_designer.load_config(cfg)
