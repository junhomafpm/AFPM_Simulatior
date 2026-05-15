"""Drive controllers.

Step-1.5 (pre-Step-6) scaffold:

* :class:`PI` -- discrete proportional-integral with back-calculation
  anti-windup. Will be reused by the Step-6 outer torque loop and inner
  d/q current loops.
* :class:`HarmonicCompensator`, :class:`RippleCompensator` -- torque-
  ripple compensation in the synchronous frame. Built ahead of Steps 4-6
  so the algorithm is locked-in and pytest-covered before real FEM /
  Maxwell-stress torque measurements arrive.
"""

from __future__ import annotations

from .pi import PI
from .ripple_compensator import HarmonicCompensator, RippleCompensator

__all__ = ["PI", "HarmonicCompensator", "RippleCompensator"]
