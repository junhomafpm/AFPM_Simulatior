"""Parametric AFPM design configuration.

The :class:`AFPMConfig` dataclass is the canonical description consumed
by :func:`afpm_studio.geometry.build_geometry` and by the runtime physics
engine. SI units throughout.

JSON serialisation (used by :mod:`afpm_studio.io.presets`) goes through
:meth:`AFPMConfig.to_dict` / :meth:`AFPMConfig.from_dict` so the on-disk
schema stays explicit.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any


class Topology(StrEnum):
    """Selectable AFPM topology."""

    SSSR = "sssr"           # single-stator single-rotor
    TORUS_NS = "torus_ns"   # toroidal stator + two rotors, NS magnet alignment
    TORUS_NN = "torus_nn"   # toroidal stator + two rotors, NN magnet alignment
    YASA = "yasa"           # yokeless and segmented armature (2 stators + 1 rotor)
    CORELESS = "coreless"   # coreless stator + 2 PM rotors


@dataclass
class AFPMConfig:
    """Parametric AFPM design. SI units; defaults size a 15 kW YASA-class machine."""

    topology: Topology = Topology.YASA

    # ---- Active geometry ----
    D_o: float = 0.240        # outer diameter [m]
    D_i: float = 0.150        # inner diameter [m]
    L_axial: float = 0.060    # total active axial length [m]
    g: float = 0.001          # per-side mechanical airgap [m]
    h_m: float = 0.006        # magnet thickness [m]

    # ---- Pole / slot count ----
    p_pairs: int = 8
    Q_s: int = 24

    # ---- Magnet ----
    alpha_p: float = 0.78     # pole-arc / pole-pitch ratio
    Br: float = 1.32          # remanent flux density [T]
    lambda_PM: float = 0.08   # PM flux linkage (per phase, peak) [Wb]

    # ---- Iron ----
    h_yoke: float = 0.008          # stator yoke thickness (per stator) [m]
    h_rotor_back: float = 0.006    # rotor back-iron thickness [m]

    # ---- Mechanical ----
    D_shaft: float = 0.030    # shaft outer diameter [m]

    # ---- Slot rendering ----
    # Step 3's Bezier editor will replace this with a full slot profile;
    # for Step 2 the tooth is a uniform annular wedge with this fill ratio.
    tooth_fill: float = 0.55

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["topology"] = self.topology.value
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> AFPMConfig:
        d = dict(d)
        if "topology" in d:
            d["topology"] = Topology(d["topology"])
        # Drop unknown keys defensively so old presets stay loadable when
        # the schema grows.
        known = {f for f in cls.__dataclass_fields__}
        clean = {k: v for k, v in d.items() if k in known}
        return cls(**clean)
