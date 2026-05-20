"""Stator winding designer widget.

Lives in the "Winding" tab of the left dock. Lets the user pick the
conductor topology (solid round / Litz / MSO / rectangular / hairpin)
and overall winding layout (concentrated / distributed / fractional)
independently of the rest of the parameter tree.

The widget owns no state of its own beyond the current :class:`AFPMConfig`
slice. Edits are pushed via the :sig:`winding_changed` signal carrying
a fresh :class:`AFPMConfig` snapshot so :class:`MainWindow` can call
:meth:`PhysicsEngine.apply_geometry` exactly as it does for tree edits.

Derived read-outs (conductor cross-section, single-coil DC resistance
estimate) are displayed live -- they consume :mod:`afpm_studio.constants`
material data and are correct as engineering ballparks. The full AC /
proximity / skin treatment lands in Step 7's losses module.
"""

from __future__ import annotations

import math
from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..constants import RHO_CU_20C
from ..geometry import AFPMConfig, WindingPattern, WireType
from .winding_preview import WindingPreviewView

# Display-label mapping for the two enums. Order = combo display order.
_WIRE_TYPE_LABELS: dict[WireType, str] = {
    WireType.ROUND_SOLID: "Round (solid) -- enameled magnet wire",
    WireType.ROUND_LITZ:  "Round Litz -- many fine insulated strands",
    WireType.MSO:         "MSO -- Multi-Strand Optimised (coreless AFPM)",
    WireType.RECTANGULAR: "Rectangular -- high slot fill factor",
    WireType.HAIRPIN:     "Hairpin -- bar-wound (EV traction)",
}

_PATTERN_LABELS: dict[WindingPattern, str] = {
    WindingPattern.CONCENTRATED:     "Concentrated -- one coil per tooth",
    WindingPattern.DISTRIBUTED_LAP:  "Distributed lap -- overlapping",
    WindingPattern.DISTRIBUTED_WAVE: "Distributed wave",
    WindingPattern.FRACTIONAL_SLOT:  "Fractional slot/pole/phase",
}

# Stack indices for the wire-type-dependent parameter panel.
_STACK_ROUND_SOLID = 0
_STACK_LITZ_MSO = 1
_STACK_RECTANGULAR = 2


def _spin_int(minimum: int, maximum: int, value: int) -> QSpinBox:
    sb = QSpinBox()
    sb.setRange(minimum, maximum)
    sb.setValue(value)
    return sb


def _spin_float(
    minimum: float, maximum: float, value: float, decimals: int = 3, step: float = 0.1,
) -> QDoubleSpinBox:
    sb = QDoubleSpinBox()
    sb.setRange(minimum, maximum)
    sb.setDecimals(decimals)
    sb.setSingleStep(step)
    sb.setValue(value)
    return sb


class WindingDesignerWidget(QWidget):
    """Form-based stator winding editor.

    Signals
    -------
    winding_changed : (AFPMConfig)
        Fired on every spin-box / combo edit. Light-weight: only the
        right-pane preview refreshes from this. The 3D viewport and the
        physics engine are *not* re-built on this signal so the user can
        explore parameter combinations without the main view flickering.
    winding_applied : (AFPMConfig)
        Fired when the user clicks the **Apply to General view** button.
        This is the explicit commit point -- :class:`MainWindow` re-runs
        the topology builder so the central 3D viewport shows the new
        coils, and re-seeds :class:`PhysicsEngine` with the cfg.
    """

    winding_changed = Signal(object)  # carries AFPMConfig (preview-only)
    winding_applied = Signal(object)  # carries AFPMConfig (commit to 3D + engine)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._suspend = True  # block signals during programmatic load
        self._cfg = AFPMConfig()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setChildrenCollapsible(False)
        root.addWidget(splitter)

        # Left pane: parameter form. Sits inside a scroll-free QWidget host.
        params_host = QWidget(splitter)
        form = QVBoxLayout(params_host)
        form.setContentsMargins(8, 8, 8, 8)
        form.setSpacing(8)

        # ----- Wire & pattern selectors ------------------------------------
        sel_box = QGroupBox("Conductor && pattern", params_host)
        sel = QFormLayout(sel_box)
        self._cb_wire = QComboBox()
        for wt, label in _WIRE_TYPE_LABELS.items():
            self._cb_wire.addItem(label, userData=wt)
        self._cb_pattern = QComboBox()
        for wp, label in _PATTERN_LABELS.items():
            self._cb_pattern.addItem(label, userData=wp)
        sel.addRow("Wire type:", self._cb_wire)
        sel.addRow("Pattern:", self._cb_pattern)
        form.addWidget(sel_box)

        # ----- Cross-section panel (stacked, switches with wire type) ------
        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_round_solid_panel())
        self._stack.addWidget(self._build_litz_mso_panel())
        self._stack.addWidget(self._build_rectangular_panel())
        cross_box = QGroupBox("Conductor cross-section", self)
        cb = QVBoxLayout(cross_box)
        cb.setContentsMargins(8, 8, 8, 8)
        cb.addWidget(self._stack)
        form.addWidget(cross_box)

        # ----- Coil parameters ---------------------------------------------
        coil_box = QGroupBox("Coil && layout", self)
        coil = QFormLayout(coil_box)
        self._sb_turns = _spin_int(1, 500, 24)
        self._sb_parallel = _spin_int(1, 32, 2)
        self._sb_layers = _spin_int(1, 2, 2)
        self._sb_splits = _spin_int(0, 10, 0)
        self._sb_splits.setToolTip(
            "Radial sub-coils per slot window: 0 = single coil, "
            "1 = two stacked sub-coils, N = N+1 sub-coils sharing the "
            "same angular footprint with turns split evenly between them."
        )
        self._sb_fill = _spin_float(0.10, 0.80, 0.45, decimals=2, step=0.01)
        self._sb_endturn_mm = _spin_float(0.0, 80.0, 18.0, decimals=1, step=0.5)
        self._sb_endturn_mm.setSuffix(" mm")
        coil.addRow("Turns per coil N_c:", self._sb_turns)
        coil.addRow("Parallel paths a:", self._sb_parallel)
        coil.addRow("Layers:", self._sb_layers)
        coil.addRow("Radial splits:", self._sb_splits)
        coil.addRow("Slot fill factor k_cu:", self._sb_fill)
        coil.addRow("End-turn extension:", self._sb_endturn_mm)
        form.addWidget(coil_box)

        # ----- Derived read-outs -------------------------------------------
        deriv_box = QGroupBox("Derived (single-coil, DC, 20 °C)", self)
        deriv = QFormLayout(deriv_box)
        self._lbl_area = QLabel("--")
        self._lbl_mean_length = QLabel("--")
        self._lbl_resistance = QLabel("--")
        self._lbl_phase_resistance = QLabel("--")
        self._lbl_series_turns = QLabel("--")
        deriv.addRow("Conductor cross-section A_cu:", self._lbl_area)
        deriv.addRow("Mean turn length l_mt:", self._lbl_mean_length)
        deriv.addRow("R per sub-coil (DC):", self._lbl_resistance)
        deriv.addRow("R per phase (DC):", self._lbl_phase_resistance)
        deriv.addRow("Series turns per phase N_ph:", self._lbl_series_turns)
        form.addWidget(deriv_box)

        # Stretcher so groups hug the top.
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.NoFrame)
        form.addWidget(sep, 1)

        # ----- Apply button ------------------------------------------------
        # Explicit commit: the user iterates on parameters with the preview
        # auto-refreshing, then presses this to push the result into the
        # central 3D viewport and the physics engine.
        self._btn_apply = QPushButton("Apply to General view", params_host)
        self._btn_apply.setToolTip(
            "Push the current winding shape (turns, sub-coil splits, wire "
            "type) into the central 3D model and re-seed the physics engine."
        )
        self._btn_apply.setSizePolicy(QSizePolicy.Policy.Expanding,
                                      QSizePolicy.Policy.Fixed)
        self._btn_apply.clicked.connect(self._on_apply_clicked)
        form.addWidget(self._btn_apply)

        splitter.addWidget(params_host)

        # Right pane: live coil-shape preview (top + side view).
        self._preview = WindingPreviewView(splitter)
        splitter.addWidget(self._preview)
        # Form vs viewer: viewer gets the larger share when the dock is wide.
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([320, 480])

        # Wire signals last, then unblock.
        self._wire_signals()
        self._suspend = False
        self.load_config(self._cfg)

    # ----------------------------------------------------------------------
    # Stacked panels
    # ----------------------------------------------------------------------
    def _build_round_solid_panel(self) -> QWidget:
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(0, 0, 0, 0)
        self._sb_wire_d_mm = _spin_float(0.1, 10.0, 1.4, decimals=2, step=0.05)
        self._sb_wire_d_mm.setSuffix(" mm")
        f.addRow("Wire diameter d_w:", self._sb_wire_d_mm)
        return w

    def _build_litz_mso_panel(self) -> QWidget:
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(0, 0, 0, 0)
        self._sb_strand_d_mm = _spin_float(0.05, 3.0, 0.4, decimals=2, step=0.05)
        self._sb_strand_d_mm.setSuffix(" mm")
        self._sb_n_strands = _spin_int(2, 1024, 30)
        f.addRow("Strand diameter d_s:", self._sb_strand_d_mm)
        f.addRow("Strands per turn n_s:", self._sb_n_strands)
        return w

    def _build_rectangular_panel(self) -> QWidget:
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(0, 0, 0, 0)
        self._sb_w_mm = _spin_float(0.5, 20.0, 3.0, decimals=2, step=0.1)
        self._sb_h_mm = _spin_float(0.5, 20.0, 1.5, decimals=2, step=0.1)
        self._sb_w_mm.setSuffix(" mm")
        self._sb_h_mm.setSuffix(" mm")
        f.addRow("Conductor width w:", self._sb_w_mm)
        f.addRow("Conductor height h:", self._sb_h_mm)
        return w

    # ----------------------------------------------------------------------
    # Signal wiring
    # ----------------------------------------------------------------------
    def _wire_signals(self) -> None:
        self._cb_wire.currentIndexChanged.connect(self._on_changed)
        self._cb_pattern.currentIndexChanged.connect(self._on_changed)
        for sb in (
            self._sb_turns, self._sb_parallel, self._sb_layers,
            self._sb_splits, self._sb_fill, self._sb_endturn_mm,
            self._sb_wire_d_mm, self._sb_strand_d_mm, self._sb_n_strands,
            self._sb_w_mm, self._sb_h_mm,
        ):
            # valueChanged exists on both QSpinBox and QDoubleSpinBox.
            sb.valueChanged.connect(self._on_changed)

    # ----------------------------------------------------------------------
    # External API
    # ----------------------------------------------------------------------
    def load_config(self, cfg: AFPMConfig) -> None:
        """Populate widgets from *cfg* without firing :sig:`winding_changed`."""
        self._suspend = True
        try:
            self._cfg = cfg
            self._cb_wire.setCurrentIndex(
                self._cb_wire.findData(cfg.wire_type)
            )
            self._cb_pattern.setCurrentIndex(
                self._cb_pattern.findData(cfg.winding_pattern)
            )
            self._sb_turns.setValue(cfg.turns_per_coil)
            self._sb_parallel.setValue(cfg.parallel_paths)
            self._sb_layers.setValue(cfg.layers)
            self._sb_splits.setValue(cfg.n_coil_splits)
            self._sb_fill.setValue(cfg.fill_factor)
            self._sb_endturn_mm.setValue(cfg.end_turn_extension * 1e3)
            self._sb_wire_d_mm.setValue(cfg.wire_diameter * 1e3)
            self._sb_strand_d_mm.setValue(cfg.strand_diameter * 1e3)
            self._sb_n_strands.setValue(cfg.n_strands)
            self._sb_w_mm.setValue(cfg.wire_width * 1e3)
            self._sb_h_mm.setValue(cfg.wire_height * 1e3)
            self._sync_stack_for_wire_type(cfg.wire_type)
            self._refresh_derived()
        finally:
            self._suspend = False

    def current_config(self) -> AFPMConfig:
        """Return an :class:`AFPMConfig` clone with the widget's current state."""
        # PySide6's QVariant occasionally downcasts a StrEnum member to a
        # plain str (same issue ParameterTreeDock._coerce_topology guards
        # against). Re-cast here so downstream code -- in particular
        # AFPMConfig.to_dict's `.value` lookup -- gets a real enum.
        wt_raw = self._cb_wire.currentData()
        wp_raw = self._cb_pattern.currentData()
        wt = wt_raw if isinstance(wt_raw, WireType) else (
            WireType(wt_raw) if isinstance(wt_raw, str) else WireType.ROUND_SOLID
        )
        wp = wp_raw if isinstance(wp_raw, WindingPattern) else (
            WindingPattern(wp_raw) if isinstance(wp_raw, str) else WindingPattern.CONCENTRATED
        )
        return replace(
            self._cfg,
            wire_type=wt,
            winding_pattern=wp,
            turns_per_coil=int(self._sb_turns.value()),
            parallel_paths=int(self._sb_parallel.value()),
            layers=int(self._sb_layers.value()),
            n_coil_splits=int(self._sb_splits.value()),
            fill_factor=float(self._sb_fill.value()),
            end_turn_extension=float(self._sb_endturn_mm.value()) * 1e-3,
            wire_diameter=float(self._sb_wire_d_mm.value()) * 1e-3,
            strand_diameter=float(self._sb_strand_d_mm.value()) * 1e-3,
            n_strands=int(self._sb_n_strands.value()),
            wire_width=float(self._sb_w_mm.value()) * 1e-3,
            wire_height=float(self._sb_h_mm.value()) * 1e-3,
        )

    # ----------------------------------------------------------------------
    # Slots
    # ----------------------------------------------------------------------
    def _on_changed(self, *_args) -> None:
        if self._suspend:
            return
        wt = self._cb_wire.currentData() or WireType.ROUND_SOLID
        self._sync_stack_for_wire_type(wt)
        self._cfg = self.current_config()
        self._refresh_derived()
        # preview-only: do NOT trigger a viewport rebuild on every edit.
        self.winding_changed.emit(self._cfg)

    def _on_apply_clicked(self) -> None:
        """Explicit commit -- emit :sig:`winding_applied` with the live cfg."""
        self._cfg = self.current_config()
        self.winding_applied.emit(self._cfg)

    def _sync_stack_for_wire_type(self, wt: WireType) -> None:
        if wt in (WireType.ROUND_LITZ, WireType.MSO):
            self._stack.setCurrentIndex(_STACK_LITZ_MSO)
        elif wt in (WireType.RECTANGULAR, WireType.HAIRPIN):
            self._stack.setCurrentIndex(_STACK_RECTANGULAR)
        else:
            self._stack.setCurrentIndex(_STACK_ROUND_SOLID)

    # ----------------------------------------------------------------------
    # Derived ballparks
    # ----------------------------------------------------------------------
    def _refresh_derived(self) -> None:
        cfg = self.current_config()
        A_cu = _conductor_area(cfg)  # m^2
        l_mt = _mean_turn_length(cfg)  # m
        R_dc = _coil_dc_resistance(cfg, A_cu, l_mt)  # ohm

        self._lbl_area.setText(_fmt_area(A_cu))
        self._lbl_mean_length.setText(f"{l_mt * 1e3:.1f} mm")
        self._lbl_resistance.setText(_fmt_resistance(R_dc))
        R_phase = phase_dc_resistance(cfg, A_cu, l_mt)
        self._lbl_phase_resistance.setText(_fmt_resistance(R_phase))
        # Effective series turns per phase (with sub-coils baked in).
        from ..sim.flux_linkage import series_turns_per_phase
        n_ph = series_turns_per_phase(cfg)
        sub_coils = max(1, int(cfg.n_coil_splits) + 1)
        self._lbl_series_turns.setText(
            f"{int(n_ph)}    "
            f"({cfg.turns_per_coil} × {sub_coils} sub-coils × "
            f"{int(cfg.Q_s / 3)} slots / {cfg.parallel_paths} paths)"
        )

        # Drive the right-pane coil preview.
        self._preview.update_from_config(cfg)


# ---------------------------------------------------------------------------
# Engineering ballparks (intentionally simple; Step 7 supersedes)
# ---------------------------------------------------------------------------
def _conductor_area(cfg: AFPMConfig) -> float:
    """Bare-copper cross-section area of one turn [m^2]."""
    if cfg.wire_type == WireType.ROUND_SOLID:
        return 0.25 * math.pi * cfg.wire_diameter ** 2
    if cfg.wire_type in (WireType.ROUND_LITZ, WireType.MSO):
        return cfg.n_strands * 0.25 * math.pi * cfg.strand_diameter ** 2
    if cfg.wire_type in (WireType.RECTANGULAR, WireType.HAIRPIN):
        return cfg.wire_width * cfg.wire_height
    return 0.0


def _mean_turn_length(cfg: AFPMConfig) -> float:
    """Estimate one turn's mean length [m] from pole pitch + end-turn."""
    R_avg = 0.25 * (cfg.D_o + cfg.D_i)
    tau_p = 2.0 * math.pi * R_avg / (2 * cfg.p_pairs)
    # Active-region: two axial passes plus the slot pitch wrap. End-turn
    # extension is added at both ends.
    return 2.0 * (cfg.L_axial + tau_p) + 2.0 * cfg.end_turn_extension


def _coil_dc_resistance(cfg: AFPMConfig, A_cu: float, l_mt: float) -> float:
    """DC resistance of one *sub-coil* [ohm] at 20 degC.

    A coil window holds ``n_coil_splits + 1`` stacked sub-coils, each
    of ``turns_per_coil`` series turns. This returns the resistance of
    a single sub-coil; the per-phase resistance is recovered as
    :func:`phase_dc_resistance`.
    """
    if A_cu <= 0.0:
        return float("inf")
    return RHO_CU_20C * cfg.turns_per_coil * l_mt / A_cu


def phase_dc_resistance(cfg: AFPMConfig, A_cu: float, l_mt: float) -> float:
    """Per-phase DC resistance [ohm] at 20 °C, with sub-coil + parallel
    paths baked in.

    .. math::
        R_{ph} \\;=\\; \\frac{R_{sub} \\cdot (\\text{splits}+1) \\cdot Q_s/m}
                            {a^2}

    The :math:`a^2` is from parallel paths (each path carries
    ``1/a`` of the total current and sees ``1/a`` of the series-resistance
    string, so the resistance scales as :math:`1/a^2`).
    """
    if A_cu <= 0.0:
        return float("inf")
    R_sub = _coil_dc_resistance(cfg, A_cu, l_mt)
    sub_coils = max(1, int(cfg.n_coil_splits) + 1)
    Q_per_phase = max(1.0, cfg.Q_s / 3.0)
    a = max(1, int(cfg.parallel_paths))
    return R_sub * sub_coils * Q_per_phase / (a * a)


def _fmt_area(A_cu: float) -> str:
    mm2 = A_cu * 1e6
    return f"{mm2:.3f} mm²"


def _fmt_resistance(R: float) -> str:
    if not math.isfinite(R):
        return "--"
    if R < 1.0:
        return f"{R * 1e3:.2f} mΩ"
    return f"{R:.3f} Ω"
