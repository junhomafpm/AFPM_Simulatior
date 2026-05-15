"""Drive / circuit layer (Step 6).

Planned modules:

* ``abc_dq.py`` - amplitude-invariant Park and Clarke transforms.
* ``pmsm_dq.py`` - dq voltage equations with saturated lambda_d, lambda_q
  taken from FEM lookup tables (Pyrhonen 2014, eq. 7.115).
* ``inverter.py`` - ideal SVPWM, sinusoidal, six-step, plus a non-ideal model
  with dead-time, IGBT/SiC drops, and Eon/Eoff switching loss curves.
* ``controller.py`` - cascaded PI, anti-windup, MTPA + MTPV +
  field-weakening trajectory generator; configurable bandwidth.
* ``dc_bus.py`` - capacitor + source impedance, optional regen.
"""

from __future__ import annotations

__all__: list[str] = []
