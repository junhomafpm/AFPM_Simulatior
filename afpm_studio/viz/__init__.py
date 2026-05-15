"""PyVista visualization helpers (Step 4 / Step 8).

Planned:

* ``field_overlay.py`` - paint |B|, Bx, Bz, J, T, vector potential A on
  the active mesh actor; animate during the live simulation.
* ``streamlines.py`` - flux-path streamlines and slot-current glyphs.
* ``probe.py`` - click-to-probe: emits a signal carrying B, J, T, loss
  density at the picked point so the scope panel can plot it vs time.
"""

from __future__ import annotations

__all__: list[str] = []
