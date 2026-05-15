"""Outer torque loop + ripple compensator wiring.

:class:`TorqueLoop` is the visible entry point of the FOC pre-work:

* an outer torque PI converts the torque error
  :math:`(T^* - \\hat{T})` into a base :math:`i_q^*`,
* an optional :class:`RippleCompensator` adds a harmonic-shaping
  :math:`\\Delta i_q^*` on top,
* the sum is symmetrically clipped to :math:`\\pm i_{q,\\max}`,
* the result is exposed via :attr:`last_iq_ref` so Step-8 scope can
  bind to it directly.

The ``torque_meas`` argument is a *measurement / estimate*. In Step 5
this becomes the Maxwell-stress tensor torque; in Step 6 it becomes the
torque-observer output. The :meth:`step` signature is frozen across
those plug-ins.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .pi import PI
from .ripple_compensator import RippleCompensator


def _clip(x: float, lim: float) -> float:
    if x > lim:
        return lim
    if x < -lim:
        return -lim
    return x


@dataclass
class TorqueLoop:
    """Outer torque loop with optional harmonic ripple compensation.

    Parameters
    ----------
    torque_pi : PI
        Outer torque PI. Output is the base :math:`i_q^*`.
    ripple : RippleCompensator | None, default ``None``
        When provided, its :math:`\\Delta i_q^*` is summed onto the base
        :math:`i_q^*` before saturation.
    iq_limit : float, default ``1.0e6``
        Symmetric saturation on the final :math:`i_q^*` reference [A].
    """

    torque_pi: PI
    ripple: RippleCompensator | None = None
    iq_limit: float = 1.0e6
    _last_iq_ref: float = field(default=0.0, init=False, repr=False)

    @property
    def last_iq_ref(self) -> float:
        """Most recent :math:`i_q^*` output (post-saturation)."""
        return self._last_iq_ref

    def reset(self) -> None:
        self.torque_pi.reset()
        if self.ripple is not None:
            self.ripple.reset()
        self._last_iq_ref = 0.0

    def step(
        self,
        torque_ref: float,
        torque_meas: float,
        theta_e: float,
        theta_m: float,
    ) -> float:
        """Advance one sample and return the saturated :math:`i_q^*` ref."""
        iq_base = self.torque_pi.step(torque_ref - torque_meas)
        if self.ripple is not None:
            iq_base += self.ripple.step(torque_ref, torque_meas, theta_e, theta_m)
        iq_ref = _clip(iq_base, self.iq_limit)
        self._last_iq_ref = iq_ref
        return iq_ref
