"""Loss models (Step 7).

Planned modules:

* ``copper.py`` - DC I^2 R plus AC skin/proximity (Bessel-function analytic
  for round; finite-element AC for hairpin), strand-level Litz support.
* ``iron.py`` - Bertotti 3-term hysteresis + classical eddy + excess loss,
  fit per lamination CSV; element-wise FFT of B(t) over an electrical cycle.
* ``magnet.py`` - 3D segmentation eddy-loss factor model.
* ``mechanical.py`` - bearing (SKF empirical) + windage (Vrancik / Saari).
"""

from __future__ import annotations

__all__: list[str] = []
