"""Configuration models -- pydantic source-of-truth for all AFPM-Studio state.

The parameter tree in :mod:`afpm_studio.ui.parameter_tree` is a *view* over
these models, not the source of truth.

Every persistent configuration -- geometry, controller, materials, drive --
is modelled here so that it can be:

* serialised to / loaded from JSON presets (PROMPT.md ``File -> Open/Save``),
* validated at construction time (cross-field invariants),
* introspected by the UI layer to auto-generate tree leaves / sliders,
* type-checked by mypy strict.
"""

from __future__ import annotations

from .base import BaseConfig
from .controller_config import (
    HarmonicCompConfig,
    PIConfig,
    RippleCompConfig,
)

__all__ = [
    "BaseConfig",
    "HarmonicCompConfig",
    "PIConfig",
    "RippleCompConfig",
]
