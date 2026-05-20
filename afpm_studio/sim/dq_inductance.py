"""Analytical d-axis and q-axis synchronous inductances for AFPM.

Surface-PM AFPMs are *electrically* close to non-salient: the magnet
recoil permeability (μ_r ≈ 1.05) is nearly air, so the effective
magnetic airgap is virtually identical along the d- and q-axes. The
saliency ratio :math:`L_q / L_d` therefore sits in 1.0–1.1 for
practical designs, in stark contrast to interior-PM machines.

For each phase the synchronous inductance is the **per-phase total**:

.. math::
    L_{ph} \\;=\\; \\frac{3}{2}\\,\\mu_0\\,\\frac{(k_w N_{ph})^2}
        {p_{pairs}}\\,
        \\frac{D_{avg}\\,L_{stack}}{2 (g + h_m/\\mu_r)}

This is the standard magnetising inductance derived in Pyrhönen 2014
eq. 4.20 / 4.21 with the slot-pole-phase geometry baked in via
:math:`k_w N_{ph}` (effective turns) and the airgap permeance
:math:`P_g = D_{avg} L_{stack} / (g_e)`. For AFPM the "stack length"
is the radial active length :math:`R_o - R_i` and the "average
diameter" is the airgap mean diameter.

We add a small saliency split

.. math::
    L_d \\;=\\; L_{ph}\\,(1 - \\xi/2), \\quad L_q \\;=\\; L_{ph}\\,(1 + \\xi/2)

with :math:`\\xi = 0.05` (5 % default saliency for SPM AFPM, see Aydin
2004 Table II). Concentrated-winding AFPM may show slightly higher
saliency; this can be calibrated against a measured machine via a
single ``saliency_ratio`` knob.

Leakage inductance (slot leakage + end-turn leakage) is added as a
fraction of the magnetising inductance:

.. math::
    L_{leak} \\;=\\; k_{leak} \\, L_{ph}, \\qquad k_{leak} \\approx 0.15

This is a textbook ballpark (Gieras 2008 §5.3). The full slot-leakage
permeance integral requires the Bezier slot profile from Step 3.

The exported values plug directly into the dq voltage equations:

.. math::
    v_d &\\;=\\; R_s i_d + (L_d + L_{leak})\\dot i_d
                - \\omega_e (L_q + L_{leak}) i_q \\\\
    v_q &\\;=\\; R_s i_q + (L_q + L_{leak})\\dot i_q
                + \\omega_e \\big[(L_d + L_{leak}) i_d + \\lambda_{PM}\\big]

References
----------
.. [Pyr14] J. Pyrhönen et al., *Design of Rotating Electrical
   Machines*, 2nd ed., Wiley, 2014, sec. 4.4-4.6.
.. [Gie08] J. F. Gieras, R.-J. Wang, M. J. Kamper, *Axial Flux PM
   Brushless Machines*, 2nd ed., Springer, 2008, sec. 5.3.
.. [Ayd04] M. Aydin et al., "Axial Flux PM Disc Machines: A Review",
   2004, Table II (saliency band 1.00-1.08 for SPM AFPM).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from afpm_studio.constants import MU_0
from afpm_studio.geometry import AFPMConfig

from .flux_linkage import series_turns_per_phase
from .winding_factor import winding_factor

# NdFeB recoil permeability (Pyrhönen 2014 Tab. 3.3).
_MU_R_NDFEB: float = 1.05

# Default saliency ratio (L_q / L_d) for surface-PM AFPM.
# Aydin 2004 Table II reports 1.00-1.08 for typical SPM designs.
_DEFAULT_SALIENCY: float = 1.05

# Default leakage-to-magnetising inductance ratio.
# Gieras 2008 §5.3 puts this in 0.10-0.25 for slotted AFPM with concentrated windings.
_DEFAULT_LEAK_RATIO: float = 0.15


@dataclass
class DQInductances:
    """All four inductances [H] needed by the dq voltage equations."""

    L_d: float          # d-axis magnetising
    L_q: float          # q-axis magnetising
    L_leak: float       # phase leakage (slot + end-turn)
    L_ph_avg: float     # mean magnetising = (L_d + L_q)/2

    @property
    def L_d_total(self) -> float:
        return self.L_d + self.L_leak

    @property
    def L_q_total(self) -> float:
        return self.L_q + self.L_leak

    @property
    def saliency_ratio(self) -> float:
        return self.L_q_total / max(1.0e-12, self.L_d_total)


def effective_airgap(cfg: AFPMConfig) -> float:
    """Equivalent magnetic airgap [m]: g + h_m / μ_r (Pyrhönen eq. 3.1)."""
    return cfg.g + cfg.h_m / _MU_R_NDFEB


def magnetising_inductance(cfg: AFPMConfig) -> float:
    """Per-phase magnetising inductance ``L_ph`` [H].

    .. math::
        L_{ph} \\;=\\; \\frac{3}{2}\\,\\mu_0\\,\\frac{(k_w N_{ph})^2}
            {p_{pairs}^2}\\,
            \\frac{\\tau_p L_{active}}{\\pi\\,g_e}

    with ``τ_p`` the mechanical pole pitch at the average radius and
    ``L_active = R_o - R_i`` the radial active length (Pyrhönen 2014
    eq. 4.21 adapted for axial-flux geometry).
    """
    p = max(1, int(cfg.p_pairs))
    g_e = effective_airgap(cfg)
    if g_e <= 0.0:
        return 0.0
    R_o = 0.5 * cfg.D_o
    R_i = 0.5 * cfg.D_i
    R_avg = 0.5 * (R_o + R_i)
    L_active = R_o - R_i
    tau_p = math.pi * R_avg / p   # mechanical pole pitch at R_avg

    k_w = winding_factor(cfg)
    N_ph = series_turns_per_phase(cfg)
    kwN_sq = (k_w * N_ph) ** 2

    return (3.0 / 2.0) * MU_0 * kwN_sq / (p * p) * (tau_p * L_active) / (math.pi * g_e)


def dq_inductances(
    cfg: AFPMConfig,
    *,
    saliency_ratio: float = _DEFAULT_SALIENCY,
    leakage_ratio: float = _DEFAULT_LEAK_RATIO,
) -> DQInductances:
    """Closed-form ``L_d``, ``L_q``, ``L_leak`` [H] for SPM AFPM.

    Parameters
    ----------
    saliency_ratio : float, default 1.05
        ``L_q / L_d`` magnetising-only ratio. SPM AFPM ≈ 1.0-1.08.
    leakage_ratio : float, default 0.15
        ``L_leak / L_ph_avg`` slot+end-turn leakage as a fraction of
        the magnetising inductance.
    """
    L_ph = magnetising_inductance(cfg)
    if L_ph <= 0.0:
        return DQInductances(L_d=0.0, L_q=0.0, L_leak=0.0, L_ph_avg=0.0)
    # Symmetric saliency split around the average.
    xi = (saliency_ratio - 1.0) / (saliency_ratio + 1.0)  # ξ in [0,1]
    L_d = L_ph * (1.0 - xi)
    L_q = L_ph * (1.0 + xi)
    L_leak = leakage_ratio * L_ph
    return DQInductances(L_d=L_d, L_q=L_q, L_leak=L_leak, L_ph_avg=L_ph)
