"""Field-oriented control building blocks (Step 6 pre-work).

Exports
-------
* :class:`PI` -- discrete PI with selectable anti-windup
  (``"backcalc"`` or ``"clamp"``).
* :class:`HarmonicComp` -- single-order synchronous-frame harmonic PI
  pair targeting one electrical harmonic of the torque ripple.
* :class:`RippleCompensator` -- bank of :class:`HarmonicComp` plus
  optional cogging-torque feed-forward LUT.
* :class:`TorqueLoop` -- outer torque PI wired with an optional
  :class:`RippleCompensator`; emits the inner-loop ``i_q*`` reference.

After Steps 4-6 land, the wiring is::

    T_hat = maxwell_stress_torque(...)        # Step 5
    iq_ref = torque_loop.step(T_ref, T_hat, theta_e, theta_m)
    # iq_ref then feeds the d/q current controllers (Step 6).
"""

from __future__ import annotations

from .foc_loop import TorqueLoop
from .pi import PI
from .ripple_compensator import HarmonicComp, RippleCompensator

__all__ = ["PI", "HarmonicComp", "RippleCompensator", "TorqueLoop"]
