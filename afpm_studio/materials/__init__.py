"""Material database and CSV loaders.

Planned:

* ``bh_curves.py`` - B(H) loaders for M-19, M-235-35A, M-400-50A presets,
  plus user CSV import; spline fits with monotonic-cubic interpolation.
* ``loss_curves.py`` - Bertotti coefficients fit per lamination.
* ``magnets.py`` - NdFeB (N35..N52), SmCo, Ferrite grades with Br(T), Hc(T)
  temperature coefficients.
* ``conductors.py`` - Cu / Al with sigma(T) curves.
* ``coolants.py`` - oil / water / glycol property tables vs T.
"""

from __future__ import annotations

__all__: list[str] = []
