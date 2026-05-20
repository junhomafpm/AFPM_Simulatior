"""Geometry-driven cogging-torque amplitude (closed-form approximation).

Cogging torque in a slotted PM machine is the angle-derivative of the
co-energy stored in the airgap at :math:`i_q = 0`. Its dominant orders
per mechanical revolution are integer multiples of

.. math::
    N_c \\;=\\; \\mathrm{lcm}(Q_s,\\;2p)

with the *n*-th harmonic governed by three factors [Zhu00]_, [Han06]_:

1. **Pole-arc selection** -- a :math:`\\sin\\!\\big(n N_c \\pi \\alpha_p / (2p)\\big)`
   factor that vanishes at the analytically-known cogging-cancellation
   pole-arc ratios. This is the dominant lever for cogging mitigation.
2. **Airgap attenuation** -- a :math:`\\exp(-n N_c g / R_{avg})` term
   from the spatial decay of slot-permeance harmonics across the
   mechanical airgap.
3. **Magnet-volume / energy scale** -- a baseline
   :math:`(B_r^2 V_m) / (2 \\mu_0)` times the mean radius / pole pitch
   ratio that anchors the amplitude in N.m.

The result is exact in **scaling** with all six geometry knobs but only
approximate in **absolute magnitude**: 2D fringing, saturation, slot-
opening width :math:`b_{s0}` and rotor skew are ignored. A user-facing
multiplier ``K_cog`` (default 1.0) compensates for that gap. Step-4's
open-circuit FEM sweep replaces this routine with a Fourier-extracted
LUT.

References
----------
.. [Zhu00] Z. Q. Zhu, D. Howe, "Influence of design parameters on
   cogging torque in permanent magnet machines", IEEE Trans. Energy
   Conv., 15(4), Dec. 2000.
.. [Han06] D. C. Hanselman, *Brushless Permanent Magnet Motor Design*,
   2nd ed., Magna Physics Publ., 2006, ch. 5.
.. [Pyr14] J. Pyrhonen, T. Jokinen, V. Hrabovcova, *Design of Rotating
   Electrical Machines*, 2nd ed., Wiley, 2014, sec. 7.5 (cogging).
"""

from __future__ import annotations

import math

from afpm_studio.constants import MU_0
from afpm_studio.geometry import AFPMConfig

# Number of cogging harmonics we expose. Two is enough -- the third is
# typically 15+ dB below the fundamental in published AFPM FFTs and is
# masked by the FOC closed-loop bandwidth in practice.
_N_HARMONICS = 2


def cogging_amplitudes(cfg: AFPMConfig, K_cog: float = 1.0) -> tuple[float, ...]:
    """Closed-form peak amplitudes of the leading cogging harmonics.

    Parameters
    ----------
    cfg : AFPMConfig
        Geometry + remanence input.
    K_cog : float
        Calibration multiplier applied uniformly to all returned
        harmonics. Set to 1.0 by default; UI exposes it as
        ``Magnet/Cogging scale K_cog`` so a user matched against a
        measured FFT can tune the absolute level without changing the
        *shape* of the alpha_p / Q_s / g dependencies.

    Returns
    -------
    tuple[float, ...]
        ``(T_n1, T_n2)`` in N.m -- peak amplitudes at the ``N_c`` and
        ``2 N_c`` mechanical orders. Always non-negative.

    Notes
    -----
    Picking ``alpha_p`` such that ``alpha_p * N_c / (2p)`` is an integer
    drives the *n=1* term to zero -- this is the cogging-cancellation
    point published in [Bia02]_ Fig. 6 and the basis of the test in
    :func:`tests.test_cogging.test_alpha_p_cancellation_nulls_first_harmonic`.
    """
    if cfg.p_pairs < 1 or cfg.Q_s < 3:
        raise ValueError("Cogging requires p_pairs >= 1 and Q_s >= 3.")
    if cfg.g <= 0.0:
        raise ValueError("Airgap g must be positive.")

    N_c = math.lcm(cfg.Q_s, 2 * cfg.p_pairs)
    R_o = cfg.D_o / 2.0
    R_i = cfg.D_i / 2.0
    R_avg = 0.5 * (R_o + R_i)

    # Active magnet volume (annular ring x thickness x pole-arc coverage).
    V_m = math.pi * (R_o * R_o - R_i * R_i) * cfg.h_m * cfg.alpha_p

    # Mechanical pole pitch at R_avg [m].
    tau_p = 2.0 * math.pi * R_avg / (2 * cfg.p_pairs)

    # Baseline energy-density torque scale [N.m].
    # (B_r^2 V_m / 2 mu_0) has units of J; division by R_avg / tau_p
    # would give N.m. We instead keep the ratio (tau_p / R_avg) which is
    # 2pi / 2p, i.e. the dimensionless pole-pitch angle -- this gives a
    # torque arm naturally scaled to N.m.
    T_base = (cfg.Br * cfg.Br * V_m) / (2.0 * MU_0) * (tau_p / R_avg)

    out: list[float] = []
    for n in range(1, _N_HARMONICS + 1):
        # Pole-arc factor: zero at the cancellation alpha_p values.
        polarity = abs(math.sin(n * N_c * math.pi * cfg.alpha_p / (2 * cfg.p_pairs)))
        # Airgap attenuation: slot permeance harmonics decay as
        # exp(-n N_c g / R_avg) -- consistent with the spatial-harmonic
        # decay used in [Zhu00] eq. (4).
        airgap = math.exp(-n * N_c * cfg.g / R_avg)
        # Higher harmonics carry less energy: 1/n weighting matches the
        # measured spectral roll-off in [Zhu00] Fig. 8.
        T_n = K_cog * (T_base / n) * polarity * airgap
        out.append(T_n)
    return tuple(out)


def cogging_order(cfg: AFPMConfig) -> int:
    """Mechanical-period count of the fundamental cogging harmonic."""
    return math.lcm(cfg.Q_s, 2 * cfg.p_pairs)
