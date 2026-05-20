"""Analytical permanent-magnet flux linkage estimator.

Replaces the user's magic ``lambda_PM`` input with a quantity derived
from the actual geometry + material. The full closed form is::

    λ_PM = N_series · k_w · Φ_pole_fund

where

* ``Φ_pole_fund`` is the **peak fundamental** flux per magnet pole
  (Pyrhönen 2014 eq. 7.66):

  .. math::
      \\Phi_{pole,1} \\;=\\; \\frac{4}{\\pi}\\, B_g \\, A_{pole} \\,
                            \\sin(\\tfrac{\\pi}{2}\\alpha_p)

  with the no-load airgap flux density solved from the magnetic
  circuit of a single pole pair (PM + airgap + back iron):

  .. math::
      B_g \\;=\\; \\frac{B_r \\, h_m}{h_m + \\mu_r \\, k_C \\, g}

  Carter coefficient ``k_C`` (≈1.05 for moderate slot openings)
  accounts for the slot-leakage permeance loss; iron MMF drop is
  neglected (linear-iron approximation, Pyrhönen eq. 3.16).

* ``A_pole`` is the magnet pole face area (annular sector × pole-arc
  coverage):

  .. math::
      A_{pole} \\;=\\; \\frac{\\pi(R_o^2 - R_i^2)}{2p}\\,\\alpha_p

* ``N_series = (turns_per_coil × Q_phase) / parallel_paths`` is the
  number of series-connected turns per phase, with
  ``Q_phase = Q_s / 3`` slots per phase.

* ``k_w`` is the fundamental winding factor from
  :mod:`afpm_studio.sim.winding_factor`.

The returned ``λ_PM`` is the **peak fundamental phase flux linkage** in
weber, suitable for plugging directly into
:attr:`afpm_studio.sim.AnalyticalAFPM.lambda_pm` (which the Kt formula
``Kt = 1.5 · p · k_w · λ_PM`` already expects in peak form).

Limitations (intentional for the analytical regime)
---------------------------------------------------
* Iron saturation ignored (linear B-H). Step 4 FEM will replace this
  with the real iron-MMF drop.
* Slot leakage flux ignored beyond Carter; 3-D fringing ignored.
* End-turn flux ignored.
* The result is a peak value of the **fundamental harmonic**, not the
  total flux per pole; that's the right convention for the dq plant.

Empirically the analytical estimate sits within 10 % of FEM-derived
λ_PM for slotted AFPM geometries (Aydin 2004, Woolmer 2007 cross-
checks); Step 4 FEM is the next refinement.

References
----------
.. [Pyr14] J. Pyrhönen et al., *Design of Rotating Electrical Machines*,
   2nd ed., Wiley, 2014, sec. 7.6, eq. 7.66.
.. [Gie08] J. F. Gieras, R.-J. Wang, M. J. Kamper, *Axial Flux
   Permanent Magnet Brushless Machines*, 2nd ed., Springer, 2008,
   ch. 4 (magnetic circuit).
.. [Han06] D. C. Hanselman, *Brushless Permanent Magnet Motor Design*,
   2nd ed., Magna Physics, 2006, sec. 4.5 (no-load flux & Carter).
"""

from __future__ import annotations

import math

from afpm_studio.geometry import AFPMConfig

from .winding_factor import winding_factor

# Default recoil relative permeability of sintered NdFeB. Step 7's
# materials database will override per-grade (N35..N52).
_MU_R_NDFEB: float = 1.05

# Carter coefficient for moderate slot opening. Step 3 (Bezier slot
# editor) will replace this with the analytical Carter value from the
# user-defined slot opening width.
_K_CARTER_DEFAULT: float = 1.05


def airgap_flux_density_peak(cfg: AFPMConfig, *, k_carter: float = _K_CARTER_DEFAULT) -> float:
    """No-load airgap peak flux density [T] from a 1-D magnetic circuit.

    .. math::
        B_g \\;=\\; \\frac{B_r \\, h_m}{h_m + \\mu_r \\, k_C \\, g}

    Pyrhönen 2014 eq. 3.16 (linear iron, ideal magnet, single airgap).
    """
    g_eff = max(1.0e-9, k_carter * cfg.g)
    return cfg.Br * cfg.h_m / (cfg.h_m + _MU_R_NDFEB * g_eff)


def pole_pitch_face_area(cfg: AFPMConfig) -> float:
    """**Full** pole-pitch annular-sector area [m²] (no α_p factor).

    Used as the integration domain for the fundamental flux — α_p is
    folded in via the ``sin(π·α_p/2)`` Fourier coefficient, *not* by
    shrinking the integration area.
    """
    R_o = 0.5 * cfg.D_o
    R_i = 0.5 * cfg.D_i
    return math.pi * (R_o * R_o - R_i * R_i) / (2 * cfg.p_pairs)


def magnet_pole_face_area(cfg: AFPMConfig) -> float:
    """**Physical** magnet pole face area [m²] = pole pitch × α_p.

    This is what cogging energy / magnet volume integrals need (e.g.
    ``V_m = A · h_m``). For *flux-linkage* calculations use the full
    pitch area :func:`pole_pitch_face_area` instead -- α_p enters the
    flux formula only through ``sin(π α_p / 2)``.
    """
    return pole_pitch_face_area(cfg) * cfg.alpha_p


def flux_per_pole_fundamental(cfg: AFPMConfig, *, k_carter: float = _K_CARTER_DEFAULT) -> float:
    """Peak fundamental flux per pole [Wb] (Pyrhönen 2014 eq. 7.66).

    Derivation (rectangular B(θ) of amplitude :math:`B_g` over the
    ``α_p`` portion of the pole pitch):

    .. math::
        b_1 \\;=\\; \\frac{4}{\\pi} B_g \\sin(\\tfrac{\\pi}{2}\\alpha_p)
        \\quad\\text{(spatial fundamental of the rectangular pulse)}

        \\Phi_{pole,1} \\;=\\; \\frac{2}{\\pi}\\, b_1 \\, A_{pole,full}
        \\;=\\; \\frac{8}{\\pi^2} B_g \\sin(\\tfrac{\\pi}{2}\\alpha_p)
            \\, A_{pole,full}

    The ``2/π`` factor is the radial-direction integral of
    ``cos(p θ)`` over one pole pitch ``π/p``.
    """
    B_g = airgap_flux_density_peak(cfg, k_carter=k_carter)
    A_pole_full = pole_pitch_face_area(cfg)
    return (8.0 / (math.pi * math.pi)) * B_g * A_pole_full \
        * math.sin(0.5 * math.pi * cfg.alpha_p)


def series_turns_per_phase(cfg: AFPMConfig) -> float:
    """N_ph = (N_c × sub_coils × Q_s/m) / a  -- series turns per phase.

    Each slot holds ``cfg.n_coil_splits + 1`` stacked sub-coils in
    series, so the effective series-turns count scales linearly with
    the split factor. This is the convention picked so that **radial
    splits propagate into B-back-EMF and λ_PM** (rather than being a
    visual-only knob).
    """
    Q_per_phase = max(1.0, cfg.Q_s / 3.0)
    a = max(1, int(cfg.parallel_paths))
    sub_coils = max(1, int(cfg.n_coil_splits) + 1)
    return cfg.turns_per_coil * sub_coils * Q_per_phase / a


def estimate_lambda_pm(cfg: AFPMConfig, *, k_carter: float = _K_CARTER_DEFAULT) -> float:
    """Peak fundamental phase flux linkage [Wb] from geometry+material.

    Replaces the user-supplied ``cfg.lambda_PM`` with the analytical
    value the engine should use. The returned value plugs directly
    into :attr:`AnalyticalAFPM.lambda_pm`.

    Parameters
    ----------
    k_carter : float
        Slot-opening Carter coefficient. Defaults to 1.05 (moderate
        opening). Refined by Step 3's Bezier slot editor.
    """
    if cfg.p_pairs < 1 or cfg.Q_s < 3 or cfg.h_m <= 0.0 or cfg.g <= 0.0:
        return 0.0
    phi_pole = flux_per_pole_fundamental(cfg, k_carter=k_carter)
    N_ph = series_turns_per_phase(cfg)
    k_w = winding_factor(cfg)
    return max(0.0, N_ph * k_w * phi_pole)
