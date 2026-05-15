"""Unit-conversion layer between SI (internal) and user-preferred units (UI).

Internally every quantity is SI (meters, radians, seconds, kelvin, ampere,
volt, watt, tesla). The UI may show mm, deg, rpm, degC, etc. This module
centralises conversions and provides a :class:`Quantity` dataclass that
remembers its SI value and preferred display units.

Examples
--------
>>> q = Quantity.from_user(150.0, "mm")
>>> q.si
0.15
>>> q.display()
(150.0, 'mm')
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

from .constants import ABS_ZERO_CELSIUS

# ---------------------------------------------------------------------------
# SI conversion factors:  user_value * factor = SI_value
# ---------------------------------------------------------------------------
_LINEAR_FACTORS: Final[dict[str, float]] = {
    "m": 1.0,
    "mm": 1.0e-3,
    "cm": 1.0e-2,
    "um": 1.0e-6,
    "in": 0.0254,
    "mil": 25.4e-6,
}

_ANGLE_FACTORS: Final[dict[str, float]] = {
    "rad": 1.0,
    "deg": math.pi / 180.0,
}

_SPEED_FACTORS: Final[dict[str, float]] = {
    "rad/s": 1.0,
    "rpm": 2.0 * math.pi / 60.0,
    "Hz_mech": 2.0 * math.pi,
}

_POWER_FACTORS: Final[dict[str, float]] = {
    "W": 1.0,
    "kW": 1.0e3,
    "MW": 1.0e6,
    "hp": 745.6998715822702,
}

_PRESSURE_FACTORS: Final[dict[str, float]] = {
    "Pa": 1.0,
    "kPa": 1.0e3,
    "MPa": 1.0e6,
    "bar": 1.0e5,
}

# Dimension key -> unit -> factor
DIMENSIONS: Final[dict[str, dict[str, float]]] = {
    "length": _LINEAR_FACTORS,
    "angle": _ANGLE_FACTORS,
    "speed": _SPEED_FACTORS,
    "power": _POWER_FACTORS,
    "pressure": _PRESSURE_FACTORS,
}


def to_si(value: float, unit: str) -> float:
    """Convert *value* expressed in *unit* to SI.

    Special-cased dimensions (temperature) are handled separately.
    """
    if unit in ("degC", "C"):
        return value - ABS_ZERO_CELSIUS
    if unit in ("K",):
        return value
    if unit in ("degF", "F"):
        return (value - 32.0) * 5.0 / 9.0 - ABS_ZERO_CELSIUS

    for table in DIMENSIONS.values():
        if unit in table:
            return value * table[unit]
    raise KeyError(f"Unknown unit: {unit!r}")


def from_si(value_si: float, unit: str) -> float:
    """Inverse of :func:`to_si`."""
    if unit in ("degC", "C"):
        return value_si + ABS_ZERO_CELSIUS
    if unit in ("K",):
        return value_si
    if unit in ("degF", "F"):
        return (value_si + ABS_ZERO_CELSIUS) * 9.0 / 5.0 + 32.0

    for table in DIMENSIONS.values():
        if unit in table:
            return value_si / table[unit]
    raise KeyError(f"Unknown unit: {unit!r}")


@dataclass(frozen=True, slots=True)
class Quantity:
    """A physical quantity stored in SI with a remembered display unit."""

    si: float
    display_unit: str

    @classmethod
    def from_user(cls, value: float, unit: str) -> Quantity:
        return cls(to_si(value, unit), unit)

    def display(self) -> tuple[float, str]:
        return from_si(self.si, self.display_unit), self.display_unit

    def in_unit(self, unit: str) -> float:
        return from_si(self.si, unit)

    def __str__(self) -> str:
        v, u = self.display()
        return f"{v:.6g} {u}"
