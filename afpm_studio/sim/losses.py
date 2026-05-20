"""Analytical loss models — copper + iron + (placeholder) magnet eddy.

Three loss components are computed from the live plant state for the
efficiency channel and the thermal-LPTN heat sources. All are **per-
phase RMS-equivalent** values converted to total stator power:

1. **DC copper loss** (Pyrhönen 2014 eq. 6.1):

   .. math::
       P_{cu,DC} \\;=\\; m \\, R_{ph}(T) \\, I_{ph,RMS}^2

   With three phases and instantaneous ``i_q`` from the dq plant,
   the RMS phase current is :math:`I_{ph,RMS} = |i_q|/\\sqrt{2}` for
   pure q-axis injection (id = 0).  Temperature dependence:
   :math:`R_{ph}(T) = R_{ph,20} [1 + \\alpha_{Cu}(T - 20\\degree C)]`.

2. **Bertotti 3-term iron loss** (Bertotti 1988, IEEE Trans. Magn.):

   .. math::
       P_{Fe} \\;=\\; k_h \\, f \\, B^2 + k_c \\, f^2 \\, B^2 +
                    k_e \\, f^{1.5} \\, B^{1.5}

   * :math:`k_h` (hysteresis), :math:`k_c` (classical eddy), :math:`k_e`
     (excess) are per-mass coefficients [W·s/kg, W·s²/kg, …]. Defaults
     are M-19 0.35 mm @ 50 Hz from the catalog (Pyrhönen Tab. 6.4).
   * :math:`f = p \\omega_m / (2\\pi)` is the electrical frequency.
   * :math:`B = B_g \\sin(\\pi \\alpha_p / 2)` is the fundamental
     amplitude (the iron sees only the fundamental in steady state to
     first order).
   * Iron mass = stator yoke + tooth volume × ρ_Fe (7650 kg/m³).

3. **Magnet eddy-current loss** (placeholder):
   :math:`P_{m,eddy} \\approx 0.02 \\cdot P_{Fe}` -- a conservative
   rule-of-thumb (Aydin 2004) until Step 7 ships the 3-D segmentation
   model. Set magnitude to zero by passing ``magnet_eddy_frac = 0``.

References
----------
.. [Pyr14] Pyrhönen et al., 2014, ch. 6.
.. [Ber88] G. Bertotti, "General properties of power losses in soft
   ferromagnetic materials", IEEE Trans. Magn., 24(1), 1988.
.. [Ayd04] Aydin et al., 2004 (case B references).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from afpm_studio.constants import ALPHA_CU, MU_0
from afpm_studio.geometry import AFPMConfig

# ----- iron loss defaults (M-19 0.35 mm) ------------------------------------
# Per Pyrhönen 2014 Tab. 6.4 + manufacturer datasheet fits at 50 Hz.
_K_H_M19: float = 0.013   # [W·s/kg/T²]   hysteresis
_K_C_M19: float = 7.0e-5  # [W·s²/kg/T²]  classical eddy (for 0.35 mm laminations)
_K_E_M19: float = 0.0014  # [W·s^1.5/kg/T^1.5]  excess
_RHO_FE: float = 7650.0   # [kg/m³] silicon steel

# Magnet-eddy placeholder fraction of iron loss.
_DEFAULT_MAGNET_EDDY_FRAC: float = 0.02


@dataclass
class LossBreakdown:
    """Instantaneous loss decomposition at one operating point."""

    P_copper: float       # [W] total stator I²R
    P_iron: float         # [W] Bertotti 3-term in stator iron
    P_magnet: float       # [W] magnet eddy (placeholder fraction)
    @property
    def P_total(self) -> float:
        return self.P_copper + self.P_iron + self.P_magnet


# ---------------------------------------------------------------------------
# Component helpers
# ---------------------------------------------------------------------------
def stator_iron_mass(cfg: AFPMConfig) -> float:
    """Stator iron mass [kg] -- yoke + teeth volume × ρ_Fe.

    Volume estimate: full annular yoke disc + Q_s tooth wedges of axial
    height ``L_axial × 0.4`` (the standard tooth-fraction used in our
    Step-2 builders).
    """
    R_o = 0.5 * cfg.D_o
    R_i = 0.5 * cfg.D_i
    area_annulus = math.pi * (R_o * R_o - R_i * R_i)
    h_tooth = 0.4 * cfg.L_axial
    V_yoke = area_annulus * cfg.h_yoke
    V_teeth = area_annulus * h_tooth * cfg.tooth_fill
    # YASA has two stators; SSSR has one. Approximate × 2 for the
    # double-sided topologies. (Coreless has no iron — caller will pass
    # cfg.h_yoke=0 to zero out V_yoke.)
    n_stators = 2 if cfg.topology.value in ("yasa", "torus_ns", "torus_nn") else 1
    return n_stators * (V_yoke + V_teeth) * _RHO_FE


def copper_resistance_hot(R_ph_20: float, T_winding_C: float) -> float:
    """R_ph at the current winding temperature using α_Cu."""
    return R_ph_20 * (1.0 + ALPHA_CU * (T_winding_C - 20.0))


def airgap_B_fundamental(cfg: AFPMConfig, B_g_peak: float) -> float:
    """Fundamental amplitude of the airgap B [T].

    For a rectangular B = B_g over α_p coverage, the fundamental is
    ``(4/π) B_g sin(π α_p / 2)``.
    """
    return (4.0 / math.pi) * B_g_peak * math.sin(0.5 * math.pi * cfg.alpha_p)


# ---------------------------------------------------------------------------
# Main loss function
# ---------------------------------------------------------------------------
def compute_losses(
    cfg: AFPMConfig,
    *,
    iq: float,
    omega_m: float,
    R_ph_20: float,
    B_g_peak: float,
    T_winding_C: float = 20.0,
    magnet_eddy_frac: float = _DEFAULT_MAGNET_EDDY_FRAC,
) -> LossBreakdown:
    """Live-state loss decomposition for the current operating point.

    Parameters
    ----------
    cfg : AFPMConfig
        Geometry + material spec.
    iq : float
        Instantaneous q-axis current [A]. Assumes ``i_d = 0`` (MTPA on
        SPM); for non-zero ``i_d`` pass ``|i| = sqrt(i_d² + i_q²)``.
    omega_m : float
        Mechanical angular velocity [rad/s].
    R_ph_20 : float
        Per-phase DC resistance at 20 °C [ohm].
    B_g_peak : float
        Peak airgap flux density [T] -- from
        :func:`afpm_studio.sim.flux_linkage.airgap_flux_density_peak`.
    T_winding_C : float, default 20 °C
        Current winding temperature for ρ_Cu correction.
    magnet_eddy_frac : float, default 0.02
        Magnet eddy as a fraction of iron loss (placeholder).
    """
    # ---- Copper (DC, 3-phase, balanced) ----
    R_hot = copper_resistance_hot(R_ph_20, T_winding_C)
    # Pure-q injection: i_q_peak ≈ |iq|, so RMS = |iq|/sqrt(2). Three phases.
    I_rms = abs(iq) / math.sqrt(2.0)
    P_cu = 3.0 * R_hot * I_rms * I_rms

    # ---- Iron (Bertotti, fundamental harmonic) ----
    p = max(1, int(cfg.p_pairs))
    f_elec = p * abs(omega_m) / (2.0 * math.pi)  # [Hz]
    B_fund = airgap_B_fundamental(cfg, B_g_peak)
    m_fe = stator_iron_mass(cfg)
    if m_fe > 0 and f_elec > 0:
        P_fe_per_mass = (
            _K_H_M19 * f_elec * B_fund * B_fund
            + _K_C_M19 * f_elec * f_elec * B_fund * B_fund
            + _K_E_M19 * (f_elec ** 1.5) * (B_fund ** 1.5)
        )
        P_fe = P_fe_per_mass * m_fe
    else:
        P_fe = 0.0

    # ---- Magnet eddy (placeholder) ----
    P_mag = magnet_eddy_frac * P_fe

    return LossBreakdown(P_copper=P_cu, P_iron=P_fe, P_magnet=P_mag)


def efficiency(T_em: float, omega_m: float, P_loss_total: float) -> float:
    """Instantaneous efficiency ``η = P_mech / (P_mech + P_loss)`` in [0, 1].

    Returns 0 when mechanical output is negative (motoring sign
    convention) or when the denominator is degenerate.
    """
    P_mech = T_em * omega_m
    if P_mech <= 0.0:
        return 0.0
    denom = P_mech + max(0.0, P_loss_total)
    if denom <= 0.0:
        return 0.0
    return P_mech / denom
