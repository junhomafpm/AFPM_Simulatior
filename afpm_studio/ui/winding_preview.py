"""Live coil-shape preview for the winding designer.

Two views stacked vertically in one widget:

* **Top view** -- one coil seen from the airgap side. Outline is an
  annular sector spanning ``D_i`` to ``D_o`` over the coil's angular
  width (slot pitch for concentrated, q-slot span for distributed).
  Inside the outline the *N_c* series turns are drawn as **concentric
  trapezoids**, each shrunk inward by one effective conductor
  diameter -- the same pattern the right photograph in the user's
  reference shows.

* **Side view (inset)** -- the planar coil seen edge-on, with
  ``layers`` rectangles stacked along the axial direction. This is the
  "stacked" appearance of the left photograph.

Both views are driven from a single :class:`AFPMConfig` snapshot via
:meth:`update_from_config`. No state is owned by this widget beyond
the last cfg.

References (geometry of stator-winding renderings)
--------------------------------------------------
.. [Gie08] J. F. Gieras et al., *Axial Flux Permanent Magnet Brushless
   Machines*, 2nd ed., Springer, 2008, ch. 2 (planar coil shapes).
"""

from __future__ import annotations

import math

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ..geometry import AFPMConfig, WindingPattern, WireType

_BG = "#1e1e1e"
_OUTLINE = "#8a8a8a"
_TURN_COLOURS = ("#c97a2a", "#3a8ad6")   # layer 0 / layer 1
_LABEL_COLOUR = "#dcdcdc"
_WARN_COLOUR = "#e07a5f"


class WindingPreviewView(QWidget):
    """Top-view + side-view live preview of one stator coil."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._gw = pg.GraphicsLayoutWidget()
        self._gw.setBackground(_BG)
        layout.addWidget(self._gw)

        self._top_vb = self._gw.addViewBox(row=0, col=0, lockAspect=True)
        self._top_vb.setMenuEnabled(False)
        self._top_vb.setMouseEnabled(x=False, y=False)

        self._side_vb = self._gw.addViewBox(row=1, col=0, lockAspect=True)
        self._side_vb.setMenuEnabled(False)
        self._side_vb.setMouseEnabled(x=False, y=False)

        # Top gets the bulk of the real estate; side view sits as a thin inset.
        self._gw.ci.layout.setRowStretchFactor(0, 4)
        self._gw.ci.layout.setRowStretchFactor(1, 1)

        self._cfg: AFPMConfig | None = None

    # ----------------------------------------------------------------------
    # Public API
    # ----------------------------------------------------------------------
    def update_from_config(self, cfg: AFPMConfig) -> None:
        self._cfg = cfg
        self._redraw_top()
        self._redraw_side()

    # ----------------------------------------------------------------------
    # Top view: annular sector + concentric turns
    # ----------------------------------------------------------------------
    def _redraw_top(self) -> None:
        if self._cfg is None:
            return
        cfg = self._cfg
        vb = self._top_vb
        vb.clear()

        R_o = cfg.D_o * 0.5 * 1e3  # mm
        R_i = cfg.D_i * 0.5 * 1e3

        # Coil angular width depends on the winding pattern.
        slot_pitch = 2.0 * math.pi / max(1, cfg.Q_s)
        if cfg.winding_pattern == WindingPattern.CONCENTRATED:
            ang_ext = slot_pitch * (1.0 - cfg.tooth_fill * 0.5)
        elif cfg.winding_pattern == WindingPattern.FRACTIONAL_SLOT:
            ang_ext = slot_pitch * (1.0 - cfg.tooth_fill * 0.3)
        else:  # DISTRIBUTED_LAP / WAVE: coil spans ~q slot pitches.
            q = cfg.Q_s / max(1, 2 * cfg.p_pairs * 3)
            ang_ext = slot_pitch * max(1.5, q * 2.0)

        # Center the coil at 12 o'clock so the figure reads top-down.
        theta_c = 0.5 * math.pi
        th_lo = theta_c - 0.5 * ang_ext
        th_hi = theta_c + 0.5 * ang_ext

        n_arc = 32

        # Outline (full coil window).
        _add_annular_outline(
            vb, R_i, R_o, th_lo, th_hi, n_arc,
            pen=pg.mkPen(_OUTLINE, width=2.0),
        )

        # Radial sub-division: N splits -> N+1 stacked sub-coils sharing
        # the same angular footprint, like the divided trapezoid in the
        # AFPM literature reference. Sub-coils are separated by a thin
        # visual gap so the boundary reads cleanly.
        n_splits = max(0, int(cfg.n_coil_splits))
        n_sub = n_splits + 1
        gap_mm = 0.4 if n_sub > 1 else 0.0
        radial_total = R_o - R_i - (n_sub - 1) * gap_mm
        if radial_total <= 0.0:
            # Too many splits for the available radial extent: collapse
            # the gaps so at least the outlines can be drawn.
            radial_total = R_o - R_i
            gap_mm = 0.0
        sub_width = radial_total / n_sub

        d_eff = _effective_diameter_mm(cfg)
        turns_total = max(1, cfg.turns_per_coil)
        turns_per_sub = max(1, math.ceil(turns_total / n_sub))
        overflow = 0

        for s in range(n_sub):
            # s=0 is the outermost sub-coil.
            R_sub_out = R_o - s * (sub_width + gap_mm)
            R_sub_in = R_sub_out - sub_width
            # Sub-coil outline (heavier line so it reads as the "split"
            # divider in the reference photograph).
            _add_annular_outline(
                vb, R_sub_in, R_sub_out, th_lo, th_hi, n_arc,
                pen=pg.mkPen(_OUTLINE, width=1.4),
            )
            colour = _TURN_COLOURS[s % len(_TURN_COLOURS)]
            for idx in range(turns_per_sub):
                # Walk a concentric spiral inside this sub-coil.
                R_t_out = R_sub_out - d_eff * (idx + 0.5)
                R_t_in = R_sub_in + d_eff * (idx + 0.5)
                if R_t_out - R_t_in < d_eff:
                    overflow += turns_per_sub - idx
                    break
                R_avg = 0.5 * (R_t_out + R_t_in)
                d_theta = d_eff / max(R_avg, 1.0)
                th_lo_t = th_lo + d_theta * (idx + 0.5)
                th_hi_t = th_hi - d_theta * (idx + 0.5)
                if th_hi_t - th_lo_t < 2.0 * d_theta:
                    overflow += turns_per_sub - idx
                    break
                _add_annular_outline(
                    vb, R_t_in, R_t_out, th_lo_t, th_hi_t, n_arc,
                    pen=pg.mkPen(colour, width=1.2),
                )

        # Viewport bounds.
        x_half = R_o * math.sin(0.5 * ang_ext) + 4.0
        vb.setRange(
            xRange=(-x_half, x_half),
            yRange=(R_i - 4.0, R_o + 10.0),
            padding=0,
        )

        # Title + overflow warning.
        from .winding_designer import _conductor_area
        A_cu_mm2 = _conductor_area(cfg) * 1e6
        title = (
            f"Top view  ·  N_c={cfg.turns_per_coil}  ·  "
            f"layers={cfg.layers}  ·  splits={cfg.n_coil_splits} "
            f"({n_sub} sub-coil{'s' if n_sub > 1 else ''})  ·  "
            f"wire={cfg.wire_type.value}  ·  "
            f"A_cu={A_cu_mm2:.3f} mm²"
        )
        t = pg.TextItem(title, color=_LABEL_COLOUR, anchor=(0.5, 1.0))
        t.setPos(0.0, R_o + 8.0)
        vb.addItem(t)

        if overflow > 0:
            warn = pg.TextItem(
                f"⚠ {overflow} turn(s) don't fit in this coil window",
                color=_WARN_COLOUR, anchor=(0.5, 0.5),
            )
            warn.setPos(0.0, 0.5 * (R_o + R_i))
            vb.addItem(warn)

    # ----------------------------------------------------------------------
    # Side view: stacked planar layers (axial direction = vertical)
    # ----------------------------------------------------------------------
    def _redraw_side(self) -> None:
        if self._cfg is None:
            return
        cfg = self._cfg
        vb = self._side_vb
        vb.clear()

        # Radial width as the "x" extent (we view the coil edge-on,
        # looking circumferentially, so radial direction is horizontal).
        R_o = cfg.D_o * 0.5 * 1e3
        R_i = cfg.D_i * 0.5 * 1e3
        w_radial = R_o - R_i
        d_eff = _effective_diameter_mm(cfg)
        layers = max(1, cfg.layers)
        h_per_layer = d_eff  # one planar coil thickness
        h_total = layers * h_per_layer

        # Outline.
        _add_rect_outline(
            vb,
            x0=-0.5 * w_radial, y0=0.0,
            x1= 0.5 * w_radial, y1=h_total,
            pen=pg.mkPen(_OUTLINE, width=2.0),
        )

        # Per-layer fills.
        for L in range(layers):
            colour = _TURN_COLOURS[L % len(_TURN_COLOURS)]
            z_lo = L * h_per_layer
            # Two thin curve items so the layer looks like a sandwich:
            # outline (slightly darker) + a horizontal axis line at z_lo.
            _add_rect_outline(
                vb,
                x0=-0.5 * w_radial, y0=z_lo,
                x1= 0.5 * w_radial, y1=z_lo + h_per_layer,
                pen=pg.mkPen(colour, width=1.0),
            )
            if L > 0:
                vb.addItem(pg.PlotCurveItem(
                    [-0.5 * w_radial, 0.5 * w_radial], [z_lo, z_lo],
                    pen=pg.mkPen(_OUTLINE, width=0.8, style=Qt.PenStyle.DashLine),
                ))

        title = pg.TextItem(
            f"Side view  ·  axial stack of {layers} planar layer(s)",
            color=_LABEL_COLOUR, anchor=(0.5, 1.0),
        )
        title.setPos(0.0, h_total + 2.0)
        vb.addItem(title)

        vb.setRange(
            xRange=(-0.5 * w_radial - 4.0, 0.5 * w_radial + 4.0),
            yRange=(-3.0, h_total + 8.0),
            padding=0,
        )


# ---------------------------------------------------------------------------
# Drawing primitives
# ---------------------------------------------------------------------------
def _add_annular_outline(
    vb,
    r_in: float, r_out: float,
    t_lo: float, t_hi: float,
    n_arc: int,
    pen,
) -> None:
    thetas = [t_lo + (t_hi - t_lo) * k / n_arc for k in range(n_arc + 1)]
    out_x = [r_out * math.cos(t) for t in thetas]
    out_y = [r_out * math.sin(t) for t in thetas]
    in_x = [r_in * math.cos(t) for t in reversed(thetas)]
    in_y = [r_in * math.sin(t) for t in reversed(thetas)]
    xs = out_x + in_x + [out_x[0]]
    ys = out_y + in_y + [out_y[0]]
    vb.addItem(pg.PlotCurveItem(xs, ys, pen=pen))


def _add_rect_outline(vb, *, x0: float, y0: float, x1: float, y1: float, pen) -> None:
    vb.addItem(pg.PlotCurveItem(
        [x0, x1, x1, x0, x0], [y0, y0, y1, y1, y0], pen=pen,
    ))


def _effective_diameter_mm(cfg: AFPMConfig) -> float:
    """Outer envelope of one conductor in mm, irrespective of cross-section."""
    if cfg.wire_type == WireType.ROUND_SOLID:
        return cfg.wire_diameter * 1e3
    if cfg.wire_type in (WireType.ROUND_LITZ, WireType.MSO):
        return (cfg.strand_diameter
                * math.sqrt(max(1, cfg.n_strands)) * 1.15) * 1e3
    if cfg.wire_type in (WireType.RECTANGULAR, WireType.HAIRPIN):
        return max(cfg.wire_width, cfg.wire_height) * 1e3
    return cfg.wire_diameter * 1e3
