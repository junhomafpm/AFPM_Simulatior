"""Effective winding factor for the analytical torque plant.

``k_w = k_d × k_p`` is the standard scalar that compresses the
slot/pole/phase geometry of a 3-phase armature into a single multiplier
on the back-EMF and on :math:`K_t`. A poorly matched ``Q_s / 2p`` combo
yields a smaller ``k_w`` and therefore a smaller torque per amp.

Two regimes share the same return interface but use **separate
closed-form expressions** for the highest published-table accuracy:

* ``q = Q_s/(2 p m) ≥ 1`` (integer-slot distributed): Pyrhönen 2014
  eq. 2.31. ``k_p = 1`` (full-pitch assumption), ``k_d`` from the
  classical Tingley distribution-factor formula.

* ``q < 1`` (FSCW, fractional-slot concentrated): Bianchi & Dai Pré
  2006 eq. 5 — single-tooth coil span ``c = 1``, distribution factor on
  the **reduced star** with ``n_belt = max(1, Q_s/(2 m t))`` phasors
  per phase belt where ``t = gcd(Q_s, p_pairs)``.

Both branches clip the result to ``[0, 1]`` so a transient bad UI
input cannot crash the engine.

Validation grid (see :mod:`tests.test_winding_factor`):

* Pyrhönen 2014 Table 2.4 (q = 1, 1.5, 2, 3): ≤ 1.5 % residual.
* Bianchi & Dai Pré 2006 Table I (Q=12/2p=10, 12/14, 24/22): ≤ 0.1 %.
* Magnussen & Sadarangani 2003 (Q=9/2p=8, 9/10): ≤ 1.6 %.

Worst-case error across the published grid is **1.6 %** — the residual
sits on rational q values where the standard formulas assume a coil
span the user hasn't actually specified.

References
----------
.. [Pyr14] J. Pyrhönen, T. Jokinen, V. Hrabovcová, *Design of Rotating
   Electrical Machines*, 2nd ed., Wiley, 2014, sec. 2.5, eq. 2.31.
.. [Bia06] N. Bianchi, S. Dai Pré, "Use of the star of slots in
   designing fractional-slot single-layer synchronous motors", IEE
   Proc. EPA, 153(3), May 2006, Table I + eq. (5).
.. [Mag03] F. Magnussen, C. Sadarangani, "Winding factors and Joule
   losses of permanent magnet machines with concentrated windings",
   IEMDC 2003, Table II.
"""

from __future__ import annotations

import math

from afpm_studio.geometry import AFPMConfig

_M_PHASES = 3


def winding_factor(cfg: AFPMConfig) -> float:
    """Return ``k_w`` in [0, 1] for the design's ``(Q_s, p_pairs)``.

    Edge cases (degenerate Q_s/p, zero divisor) return 0.0 so the
    engine's :meth:`apply_geometry` path never raises on a transient
    bad combination during UI editing.
    """
    p = max(1, int(cfg.p_pairs))
    Q = max(3, int(cfg.Q_s))
    m = _M_PHASES
    q = Q / (2.0 * p * m)
    if q <= 0.0:
        return 0.0

    if q >= 1.0:
        # Integer-slot distributed (Pyrhönen 2014 eq. 2.31).
        # k_d = sin(π/(2m)) / (q · sin(π/(2mq))).  k_p = 1 (full-pitch).
        kd_num = math.sin(math.pi / (2.0 * m))
        kd_den = q * math.sin(math.pi / (2.0 * m * q))
        if abs(kd_den) < 1.0e-12:
            return 0.0
        return min(1.0, abs(kd_num / kd_den))

    # FSCW (Bianchi & Dai Pré 2006 eq. 5): single-tooth coil, c = 1.
    #
    # k_p = sin(π · p · c / Q_s)  with c = 1 slot pitch
    # k_d = sin(π/(2m)) / (n_belt · sin(π/(2 m n_belt)))
    # where n_belt = max(1, Q_s / (2 m t)) is the number of slot
    # phasors per phase per belt after the star-of-slots reduction.
    # Clamping n_belt at 1 handles the degenerate Q ≤ 2 m t case
    # (single phasor per belt, k_d ≡ 1).
    t = math.gcd(Q, p)
    n_belt = max(1.0, Q / (2.0 * m * t))
    inner = math.sin(math.pi / (2.0 * m * n_belt))
    if abs(inner) < 1.0e-12:
        return 0.0
    kp = abs(math.sin(math.pi * p / Q))
    kd = abs(math.sin(math.pi / (2.0 * m)) / (n_belt * inner))
    return min(1.0, kp * kd)
