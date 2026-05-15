"""Import/export utilities.

Implemented:

* :mod:`afpm_studio.io.presets` (Step 2) -- JSON load/save of
  :class:`AFPMConfig`.

Planned:

* ``cad_export.py`` (Step 10) -- STEP/STL writers via :mod:`cadquery`
  or meshio fallbacks.
* ``drive_cycles.py`` (Step 9) -- NEDC / WLTP / US06 CSV import.
* ``csv_export.py`` (Step 8) -- scope-buffer dump.
"""

from __future__ import annotations

from .presets import load_preset, save_preset

__all__ = ["load_preset", "save_preset"]
