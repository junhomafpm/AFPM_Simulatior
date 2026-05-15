"""Torque-ripple compensation via synchronous-frame harmonic PIs.

The :class:`RippleCompensator` runs as an *outer* shaping loop, layered
on top of the outer torque PI in :class:`TorqueLoop`. It consumes a
torque error :math:`e_T = T^* - \\hat{T}` and emits a current correction
:math:`\\Delta i_q^*` that the torque loop adds to its base output.

Each :class:`HarmonicComp` targets one electrical harmonic order *h*
(typically 6 and 12 for 3-phase machines with surface PMs). The torque
error is projected onto :math:`e^{-j h \\theta_e}` into a synchronous
frame where the *h*-th harmonic becomes DC, a PI nulls it, and the
result is projected back. This is the synchronous-frame equivalent of a
continuous-time resonant controller at the *h*-th electrical harmonic;
see [Mat01]_.

Cogging torque is a property of the rotor/stator geometry alone and
does *not* in general appear in the rotor-electrical harmonic set.
Rather than burning integrator bandwidth on it, the compensator accepts
an optional feed-forward LUT :math:`\\hat{i}_q^{ff}(\\theta_m)`
(populated by a Step-4 open-circuit FEM sweep at :math:`i_q = 0`) which
is added directly to :math:`\\Delta i_q^*`.

Notes on average torque
-----------------------
The compensator does **not** control mean torque. It must be wired
inside :class:`TorqueLoop` so that the outer torque PI handles the DC
component; running :class:`RippleCompensator` alone is undefined.

Future work
-----------
The 18th and 24th electrical harmonics also appear in the FFT (at
~10 dB below the 12th). Adding them is a one-line config change:
extend ``comps`` with ``HarmonicComp(order=18, ...)``.

References
----------
.. [Mat01] P. Mattavelli, "Synchronous-frame harmonic control for
   high-performance AC power supplies", IEEE Trans. Ind. Appl., 37(3),
   May/Jun. 2001, pp. 864-872.
.. [Pyr14] J. Pyrhonen, T. Jokinen, V. Hrabovcova, *Design of Rotating
   Electrical Machines*, 2nd ed., Wiley, 2014, ch. 7.
.. [Bia02] N. Bianchi, S. Bolognani, "Design techniques for reducing
   the cogging torque...", IEEE Trans. Ind. Appl., 38(5), 2002.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .pi import PI

_TWO_PI = 2.0 * math.pi


@dataclass
class HarmonicComp:
    """Single-order synchronous-frame harmonic compensator.

    Internally holds two PI instances operating on the in-phase and
    quadrature projections of the torque error onto
    :math:`e^{j h \\theta_e}`.
    """

    order: int
    Kp: float = 0.0
    Ki: float = 0.0
    phase_offset: float = 0.0
    dt: float = 1.0e-5
    out_limit: float | None = None
    pi_d: PI = field(init=False)
    pi_q: PI = field(init=False)

    def __post_init__(self) -> None:
        if self.order < 1:
            raise ValueError("Harmonic order must be >= 1.")
        # Both projections share the same PI gains; integrator states
        # are independent (one per axis).
        self.pi_d = PI(self.Kp, self.Ki, self.dt, self.out_limit)
        self.pi_q = PI(self.Kp, self.Ki, self.dt, self.out_limit)

    def reset(self) -> None:
        self.pi_d.reset()
        self.pi_q.reset()

    def step(self, torque_error: float, theta_e: float) -> float:
        """One sample. Returns the harmonic's contribution to delta-iq*."""
        ang = self.order * theta_e + self.phase_offset
        c = math.cos(ang)
        s = math.sin(ang)
        # De-modulate via e^{-j*ang}.
        ed = torque_error * c
        eq = -torque_error * s
        ud = self.pi_d.step(ed)
        uq = self.pi_q.step(eq)
        # Re-modulate via e^{+j*ang}.
        return ud * c - uq * s


@dataclass
class RippleCompensator:
    """Bank of :class:`HarmonicComp` + optional cogging feed-forward.

    Parameters
    ----------
    comps : list[HarmonicComp]
        Per-harmonic compensators. Must have unique orders.
    cogging_lut : np.ndarray | None
        Optional feed-forward LUT sampled uniformly over
        :math:`[0, 2\\pi)` mechanical angle. ``None`` disables it.
    enabled : bool, default ``True``
        When ``False``, :meth:`step` returns 0.0 unconditionally so the
        outer loop can A/B-compare without touching the bank's state.
    """

    comps: list[HarmonicComp] = field(default_factory=list)
    cogging_lut: np.ndarray | None = None
    enabled: bool = True

    def __post_init__(self) -> None:
        orders = [c.order for c in self.comps]
        if len(orders) != len(set(orders)):
            raise ValueError("Duplicate harmonic orders in compensator bank.")
        if self.cogging_lut is not None:
            arr = np.asarray(self.cogging_lut, dtype=float).ravel()
            if arr.size < 4:
                raise ValueError("Cogging LUT needs >= 4 samples.")
            self.cogging_lut = arr

    def reset(self) -> None:
        for c in self.comps:
            c.reset()

    def step(
        self,
        torque_ref: float,
        torque_meas: float,
        theta_e: float,
        theta_m: float,
    ) -> float:
        """Return the current correction :math:`\\Delta i_q^*`."""
        if not self.enabled:
            return 0.0
        err = torque_ref - torque_meas
        out = 0.0
        for c in self.comps:
            out += c.step(err, theta_e)
        if self.cogging_lut is not None:
            n = self.cogging_lut.size
            theta_w = theta_m - _TWO_PI * math.floor(theta_m / _TWO_PI)
            idx = int(theta_w / _TWO_PI * n) % n
            out += float(self.cogging_lut[idx])
        return out
