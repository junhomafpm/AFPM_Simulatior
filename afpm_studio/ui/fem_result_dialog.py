"""Graphical FEM cross-check result dialog (tabbed).

Two tabs:

* **Field profile** — airgap ``B_z(θ)`` curve + spatial-harmonic
  spectrum, plus the analytical vs FEM stats table.
* **Flux lines** — r-z cross-section ``|B|`` heatmap with
  matplotlib streamplot overlay. Magnet rectangle and stator/rotor
  iron faces are drawn as transparent outlines so the user can see
  flux entering / leaving each region.

The dialog is modal; the "Adopt FEM λ_PM" button switches the engine
to use the FEM-derived ``λ_PM`` directly and turns Auto-derive OFF.
"""

from __future__ import annotations

import math

import numpy as np
import pyqtgraph as pg
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..fem.airgap_solver import (
    AirgapFieldResult, RZFluxGrid, ThetaZFluxGrid,
)
from ..geometry import AFPMConfig

# Colours
_BG = "#1e1e1e"
_FEM = "#3a8ad6"
_AN = "#c97a2a"
_LABEL = "#dcdcdc"


class FEMResultDialog(QDialog):
    """Tabbed results panel: field profile + flux lines."""

    def __init__(
        self,
        *,
        cfg: AFPMConfig,
        result: AirgapFieldResult,
        rz: RZFluxGrid,
        thetaz: ThetaZFluxGrid,
        lam_fem: float,
        lam_an: float,
        B_an: float,
        elapsed_s: float,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("FEM Cross-check — Airgap Field & Flux Lines")
        self.resize(1200, 820)
        # Track the matplotlib Figure so we can hard-close it on exit
        # (matplotlib otherwise keeps the figure in its pyplot pool and
        # the underlying NumPy arrays never release).
        self._mpl_fig = None
        self._mpl_fig2 = None
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        self._cfg = cfg
        self._lam_fem = lam_fem
        self._lam_an = lam_an

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(6)

        # ----- header + stats -----
        ratio = lam_fem / max(1.0e-12, lam_an)
        hdr = QLabel(
            f"<h3>FEM Cross-check — {cfg.topology.value}</h3>"
            f"<p>magpylib + 5-order image-method iron · "
            f"computed in {elapsed_s:.1f} s</p>"
        )
        hdr.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(hdr)

        stats = QLabel(
            f"<table cellpadding='5'>"
            f"<tr><th>Quantity</th><th>Analytical</th><th>FEM</th><th>Ratio</th></tr>"
            f"<tr><td>B<sub>g</sub> peak [mT]</td>"
            f"<td>{B_an * 1e3:7.1f}</td>"
            f"<td>{float(np.max(np.abs(result.Bz))) * 1e3:7.1f}</td>"
            f"<td>{float(np.max(np.abs(result.Bz))) / B_an:.3f}</td></tr>"
            f"<tr><td>λ<sub>PM</sub> [mWb peak]</td>"
            f"<td>{lam_an * 1e3:7.2f}</td>"
            f"<td>{lam_fem * 1e3:7.2f}</td>"
            f"<td><b>{ratio:.3f}</b></td></tr>"
            f"</table>"
        )
        stats.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(stats)

        # ----- tabbed plot area -----
        tabs = QTabWidget()
        root.addWidget(tabs, 1)
        tabs.addTab(_build_profile_tab(cfg, result, B_an), "Field profile")
        flux_tab, self._mpl_fig = _build_flux_lines_tab(cfg, rz)
        tabs.addTab(flux_tab, "Flux lines (r-z section)")
        thetaz_tab, self._mpl_fig2 = _build_thetaz_tab(cfg, thetaz)
        tabs.addTab(thetaz_tab, "θ-z section (Opera-style, with coils)")

        # ----- buttons -----
        btn_row = QHBoxLayout()
        legend = QLabel(
            "<i>Adopt = uses the FEM λ<sub>PM</sub> in the live plant, "
            "turns Auto-derive OFF.</i>"
        )
        legend.setTextFormat(Qt.TextFormat.RichText)
        btn_row.addWidget(legend, 1)
        btns = QDialogButtonBox(self)
        btns.addButton("Adopt FEM λ_PM",
                       QDialogButtonBox.ButtonRole.AcceptRole)
        btns.addButton("Close", QDialogButtonBox.ButtonRole.RejectRole)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        btn_row.addWidget(btns)
        root.addLayout(btn_row)

    @property
    def lambda_pm_fem(self) -> float:
        return self._lam_fem

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        # Release matplotlib figures explicitly. Without this the
        # heatmap + streamplot arrays linger in matplotlib's pyplot
        # cache and accumulate across repeated FEM Check calls.
        import matplotlib.pyplot as plt
        for attr in ("_mpl_fig", "_mpl_fig2"):
            fig = getattr(self, attr, None)
            if fig is not None:
                try:
                    fig.clear()
                    plt.close(fig)
                except Exception:  # noqa: BLE001
                    pass
                setattr(self, attr, None)
        super().closeEvent(event)


# ---------------------------------------------------------------------------
# Tab 1 — field profile (pyqtgraph)
# ---------------------------------------------------------------------------
def _build_profile_tab(
    cfg: AFPMConfig, result: AirgapFieldResult, B_an: float,
) -> QWidget:
    host = QWidget()
    v = QVBoxLayout(host)
    v.setContentsMargins(0, 0, 0, 0)

    gw = pg.GraphicsLayoutWidget()
    gw.setBackground(_BG)
    v.addWidget(gw, 1)

    # B_z(θ)
    p_profile = gw.addPlot(row=0, col=0, title="Airgap B_z(θ) at R_avg")
    p_profile.setLabel("bottom", "Mechanical angle θ", units="deg")
    p_profile.setLabel("left", "B_z", units="T")
    p_profile.showGrid(x=True, y=True, alpha=0.3)
    theta_deg = result.theta_rad * 180.0 / math.pi
    p_profile.plot(theta_deg, result.Bz, pen=pg.mkPen(_FEM, width=2), name="FEM")
    env = _rect_envelope(cfg, B_an, theta_deg)
    p_profile.plot(
        theta_deg, env,
        pen=pg.mkPen(_AN, width=1.5, style=Qt.PenStyle.DashLine),
        name="Analytical",
    )
    p_profile.addLegend(offset=(10, 10))
    p_profile.plot([], [], pen=pg.mkPen(_FEM, width=2), name="FEM")
    p_profile.plot([], [], pen=pg.mkPen(_AN, width=1.5,
                                        style=Qt.PenStyle.DashLine),
                   name="Analytical (Pyrhönen + Carter)")

    # Spectrum
    p_spec = gw.addPlot(row=0, col=1, title="Spatial-harmonic spectrum of B_z")
    p_spec.setLabel("bottom", "Spatial order (× mechanical)")
    p_spec.setLabel("left", "|B_n|", units="T")
    p_spec.showGrid(x=True, y=True, alpha=0.3)
    coefs = np.abs(np.fft.fft(result.Bz)) / len(result.Bz)
    n_show = min(40, len(coefs) // 2)
    orders = np.arange(1, n_show + 1)
    amps = 2.0 * coefs[1:n_show + 1]
    p_spec.addItem(pg.BarGraphItem(
        x=orders, height=amps, width=0.7,
        brush=pg.mkBrush(_FEM), pen=pg.mkPen("#0e3a64"),
    ))
    if cfg.p_pairs <= n_show:
        p_spec.addItem(pg.BarGraphItem(
            x=[cfg.p_pairs], height=[amps[cfg.p_pairs - 1]], width=0.7,
            brush=pg.mkBrush(_AN), pen=pg.mkPen("#5a3814"),
        ))
        lbl = pg.TextItem(
            f"fundamental (p={cfg.p_pairs})", color=_AN, anchor=(0.0, 1.0),
        )
        lbl.setPos(cfg.p_pairs + 0.5, amps[cfg.p_pairs - 1])
        p_spec.addItem(lbl)

    gw.ci.layout.setColumnStretchFactor(0, 1)
    gw.ci.layout.setColumnStretchFactor(1, 1)
    return host


def _rect_envelope(cfg, B_g, theta_deg):
    P = 2 * cfg.p_pairs
    pole_pitch = 360.0 / P
    half_arc = 0.5 * cfg.alpha_p * pole_pitch
    env = np.zeros_like(theta_deg)
    for k in range(P):
        centre = (k * pole_pitch) % 360.0
        polarity = +1.0 if k % 2 == 0 else -1.0
        d = np.abs(((theta_deg - centre + 180.0) % 360.0) - 180.0)
        env = np.where(d <= half_arc, polarity * B_g, env)
    return env


# ---------------------------------------------------------------------------
# Tab 2 — flux lines (matplotlib streamplot)
# ---------------------------------------------------------------------------
def _build_flux_lines_tab(cfg: AFPMConfig, rz: RZFluxGrid):
    """Returns (QWidget host, matplotlib Figure) so the dialog can
    explicitly tear the figure down on close."""
    host = QWidget()
    v = QVBoxLayout(host)
    v.setContentsMargins(0, 0, 0, 0)

    fig = Figure(figsize=(11, 6.5), facecolor=_BG)
    canvas = FigureCanvas(fig)
    v.addWidget(canvas, 1)
    canvas.setStyleSheet(f"background-color: {_BG};")

    ax = fig.add_subplot(111)
    ax.set_facecolor(_BG)
    ax.tick_params(colors=_LABEL)
    for spine in ax.spines.values():
        spine.set_color(_LABEL)
    ax.xaxis.label.set_color(_LABEL)
    ax.yaxis.label.set_color(_LABEL)
    ax.title.set_color(_LABEL)

    # Axes use mm.
    r_mm = rz.r_axis * 1e3
    z_mm = rz.z_axis * 1e3
    R_mm, Z_mm = np.meshgrid(r_mm, z_mm, indexing="ij")
    Bmag = np.sqrt(rz.Br ** 2 + rz.Bz ** 2)

    # |B| heatmap (transposed for streamplot's required orientation).
    pcm = ax.pcolormesh(
        R_mm, Z_mm, Bmag,
        cmap="viridis", shading="auto",
        vmin=0.0, vmax=min(Bmag.max(), 1.5),
    )
    cbar = fig.colorbar(pcm, ax=ax, label="|B| [T]")
    cbar.ax.yaxis.label.set_color(_LABEL)
    cbar.ax.tick_params(colors=_LABEL)

    # streamplot expects shape (n_y, n_x) — feed transposed grids.
    ax.streamplot(
        r_mm, z_mm,
        rz.Br.T, rz.Bz.T,
        color="white", density=1.3, linewidth=0.8, arrowsize=0.9,
    )

    # ----- annotate magnet + iron faces -----
    R_o_mm = rz.R_o * 1e3
    R_i_mm = rz.R_i * 1e3
    h_m_mm = rz.h_m * 1e3
    # Magnet rectangle (mirrored on +/- z if double-sided iron presumed).
    ax.add_patch(_outline(
        R_i_mm, -h_m_mm / 2, R_o_mm - R_i_mm, h_m_mm,
        edge="#ff7777", label="Magnet",
    ))
    # Top stator iron face (Dirichlet sketch).
    z_iron_top_mm = rz.z_iron_top * 1e3
    ax.axhline(z_iron_top_mm, color="#cccccc", linestyle=":",
               alpha=0.8, lw=1)
    ax.text(R_o_mm + 1.0, z_iron_top_mm,
            "stator iron (top)", color="#cccccc",
            va="center", fontsize=8)
    if not math.isnan(rz.z_iron_bot):
        z_iron_bot_mm = rz.z_iron_bot * 1e3
        ax.axhline(z_iron_bot_mm, color="#cccccc", linestyle=":",
                   alpha=0.8, lw=1)
        ax.text(R_o_mm + 1.0, z_iron_bot_mm,
                "stator iron (bot)", color="#cccccc",
                va="center", fontsize=8)

    ax.set_xlabel("Radius r [mm]")
    ax.set_ylabel("Axial position z [mm]")
    ax.set_title(
        f"r-z flux lines — {cfg.topology.value}  "
        f"(white = streamlines, viridis = |B|)"
    )
    ax.set_xlim(r_mm[0], r_mm[-1])
    ax.set_ylim(z_mm[0], z_mm[-1])
    ax.set_aspect("equal")

    fig.tight_layout()
    canvas.draw()
    return host, fig


def _outline(x, y, w, h, *, edge, label):
    from matplotlib.patches import Rectangle
    rect = Rectangle(
        (x, y), w, h,
        fill=False, edgecolor=edge, linewidth=1.5, alpha=0.85,
    )
    rect.set_label(label)
    return rect


# ---------------------------------------------------------------------------
# Tab 3 — θ-z "Opera-style" developed view
# ---------------------------------------------------------------------------
def _build_thetaz_tab(cfg: AFPMConfig, tz: ThetaZFluxGrid):
    """Returns (QWidget, Figure). Opera-style developed view at r=R_avg.

    X-axis is the chord length θ·R_avg, Y-axis is z. Magnet and coil
    rectangles are overlaid as in the reference. ``|B|`` is drawn as a
    heatmap, streamlines on top, magnet outlines in red, coil
    outlines in yellow (positive current direction) or cyan (negative).
    """
    from matplotlib.patches import Rectangle

    host = QWidget()
    v = QVBoxLayout(host)
    v.setContentsMargins(0, 0, 0, 0)

    fig = Figure(figsize=(13, 6), facecolor=_BG)
    canvas = FigureCanvas(fig)
    v.addWidget(canvas, 1)
    canvas.setStyleSheet(f"background-color: {_BG};")

    ax = fig.add_subplot(111)
    ax.set_facecolor(_BG)
    ax.tick_params(colors=_LABEL)
    for spine in ax.spines.values():
        spine.set_color(_LABEL)
    ax.xaxis.label.set_color(_LABEL)
    ax.yaxis.label.set_color(_LABEL)
    ax.title.set_color(_LABEL)

    x_mm = tz.x_chord * 1e3
    z_mm = tz.z_axis * 1e3
    X, Z = np.meshgrid(x_mm, z_mm, indexing="ij")
    Bmag = np.sqrt(tz.Btheta ** 2 + tz.Bz ** 2)

    pcm = ax.pcolormesh(
        X, Z, Bmag,
        cmap="viridis", shading="auto",
        vmin=0.0, vmax=min(Bmag.max(), 1.5),
    )
    cbar = fig.colorbar(pcm, ax=ax, label="|B| [T]")
    cbar.ax.yaxis.label.set_color(_LABEL)
    cbar.ax.tick_params(colors=_LABEL)

    ax.streamplot(
        x_mm, z_mm,
        tz.Btheta.T, tz.Bz.T,
        color="white", density=2.2, linewidth=0.7, arrowsize=0.8,
    )

    # ----- magnet bars (top + bottom rotor positions) -----
    h_m_mm = tz.h_m * 1e3
    R_avg_mm = tz.R_avg * 1e3
    pole_pitch_mm = 2 * np.pi * R_avg_mm / tz.n_poles
    for k in range(tz.n_poles):
        x_center = (k + 0.5) * pole_pitch_mm
        polarity = +1 if k % 2 == 0 else -1
        color = "#ff6e4a" if polarity > 0 else "#4aa6ff"
        # PM bar at z ∈ [-h_m/2, +h_m/2]
        ax.add_patch(Rectangle(
            (x_center - 0.4 * cfg.alpha_p * pole_pitch_mm, -h_m_mm / 2),
            0.8 * cfg.alpha_p * pole_pitch_mm, h_m_mm,
            fill=True, alpha=0.55, color=color,
            edgecolor="white", linewidth=0.5,
        ))

    # ----- coil bars (top stator) -----
    slot_pitch_mm = 2 * np.pi * R_avg_mm / tz.Q_s
    z_iron_top_mm = tz.z_iron_top * 1e3
    z_iron_bot_mm = tz.z_iron_bot * 1e3
    coil_h_mm = 0.4 * cfg.L_axial * 1e3
    has_bot_iron = not math.isnan(tz.z_iron_bot)
    p = cfg.p_pairs
    for k in range(tz.Q_s):
        x_center = (k + 0.5) * slot_pitch_mm
        theta_c_rad = (k + 0.5) * 2 * np.pi / tz.Q_s
        theta_e_rad = (theta_c_rad * p) % (2 * np.pi)
        mmf_factor = math.cos(theta_e_rad)
        # alpha: bigger absolute factor -> darker outline (more current)
        intensity = max(0.20, min(1.0, abs(mmf_factor)))
        edge = "#ffe600" if mmf_factor > 0 else "#00d4ff"
        slot_w_mm = slot_pitch_mm * (1.0 - cfg.tooth_fill)
        for z_lo in [z_iron_top_mm, z_iron_bot_mm if has_bot_iron else None]:
            if z_lo is None:
                continue
            ax.add_patch(Rectangle(
                (x_center - slot_w_mm / 2, z_lo),
                slot_w_mm, coil_h_mm if z_lo > 0 else -coil_h_mm,
                fill=False, edgecolor=edge, linewidth=1.3 * intensity,
                alpha=intensity,
            ))

    # ----- iron face lines -----
    ax.axhline(z_iron_top_mm, color="#dddddd", linestyle=":", lw=1, alpha=0.7)
    if has_bot_iron:
        ax.axhline(z_iron_bot_mm, color="#dddddd", linestyle=":", lw=1, alpha=0.7)

    sub_coils = max(1, int(cfg.n_coil_splits) + 1)
    iq_label = f"iq = {tz.iq:.2f} A" if abs(tz.iq) > 1e-6 else "iq = 0 (no-load)"
    ax.set_xlabel("Chord position θ·R_avg [mm]")
    ax.set_ylabel("Axial position z [mm]")
    ax.set_title(
        f"θ-z developed view  ·  {cfg.topology.value}  ·  "
        f"{iq_label}  ·  N_c={cfg.turns_per_coil}×{sub_coils} sub-coils "
        f"=  {cfg.turns_per_coil * sub_coils} series turns/slot"
    )
    ax.set_xlim(x_mm[0], x_mm[-1])
    ax.set_ylim(z_mm[0], z_mm[-1])

    fig.tight_layout()
    canvas.draw()
    return host, fig
