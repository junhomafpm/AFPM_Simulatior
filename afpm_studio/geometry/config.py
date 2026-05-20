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


class WireType(StrEnum):
    """Conductor cross-section / strand topology of one coil.

    The closed-form copper-loss model in :mod:`afpm_studio.losses` (Step 7)
    branches on this enum, so each member maps to a different cross-section
    geometry and AC-loss treatment.
    """

    ROUND_SOLID = "round_solid"  # one solid round wire per turn (hobby / low-freq)
    ROUND_LITZ = "round_litz"    # round Litz: many fine, individually-insulated strands
    RECTANGULAR = "rectangular"  # rectangular section (high slot fill factor)
    HAIRPIN = "hairpin"          # bar-wound hairpin (EV traction)
    MSO = "mso"                  # Multi-Strand Optimised: several parallel wires per
                                 # turn, hand-wound coreless AFPM convention


class WindingPattern(StrEnum):
    """High-level winding layout.

    Distinct from :class:`WireType` (which is the conductor shape). The
    pattern is what determines slot/pole/phase distribution, end-turn
    routing and EMF harmonic content.
    """

    CONCENTRATED = "concentrated"        # one coil per tooth (most modern AFPM)
    DISTRIBUTED_LAP = "distributed_lap"  # overlapping coils across multiple slots
    DISTRIBUTED_WAVE = "distributed_wave"  # wave-wound distributed
    FRACTIONAL_SLOT = "fractional_slot"  # fractional slots/pole/phase (low cogging)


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

    # ---- Winding ----
    wire_type: WireType = WireType.ROUND_SOLID
    winding_pattern: WindingPattern = WindingPattern.CONCENTRATED
    turns_per_coil: int = 24           # series turns per coil
    parallel_paths: int = 2            # parallel current paths per phase
    layers: int = 2                    # 1 = single layer, 2 = double layer
    fill_factor: float = 0.45          # k_cu, slot copper-fill ratio
    end_turn_extension: float = 0.018  # axial end-turn projection [m]

    # Round-conductor parameters (used when wire_type in {ROUND_SOLID, ROUND_LITZ, MSO}).
    wire_diameter: float = 0.0014      # solid-round outer diameter [m] (1.4 mm)
    n_strands: int = 1                 # parallel strands per turn (>1 for Litz/MSO)
    strand_diameter: float = 0.0004    # individual strand diameter [m] (Litz/MSO)

    # Rectangular / hairpin parameters.
    wire_width: float = 0.0030         # rectangular conductor width [m]
    wire_height: float = 0.0015        # rectangular conductor height [m]

    # Coil sub-division: split the radial extent of a single coil window
    # into N+1 stacked sub-coils. 0 = unsplit; 1 reproduces the divided
    # trapezoid shown in conventional AFPM literature (two sub-coils in
    # series, sharing the same angular footprint).
    #
    # Scope (which quantities the split changes):
    #   * Series turns per phase: ×(N+1) -- :func:`afpm_studio.sim.flux_linkage
    #     .series_turns_per_phase`
    #   * Peak fundamental λ_PM: ×(N+1) -- linear in series turns
    #   * Torque constant Kt: ×(N+1) -- since Kt = 1.5·p·k_w·λ_PM
    #   * Per-phase DC resistance R_ph: ×(N+1) -- series sub-coils
    #   * 3D mesh / Winding-tab top view: drawn as N+1 stacked annular
    #     sub-coil outlines
    # Scope (what the split does NOT change):
    #   * Airgap B(θ) field profile -- magnet+iron only
    #   * Winding factor k_w -- slot/pole geometry only
    #   * Cogging amplitude -- magnet+iron only
    #   * Steady-state RPM at fixed (T_ref, T_load, B_visc)
    n_coil_splits: int = 0

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["topology"] = self.topology.value
        d["wire_type"] = self.wire_type.value
        d["winding_pattern"] = self.winding_pattern.value
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> AFPMConfig:
        d = dict(d)
        if "topology" in d:
            d["topology"] = Topology(d["topology"])
        if "wire_type" in d:
            d["wire_type"] = WireType(d["wire_type"])
        if "winding_pattern" in d:
            d["winding_pattern"] = WindingPattern(d["winding_pattern"])
        # Drop unknown keys defensively so old presets stay loadable when
        # the schema grows.
        known = {f for f in cls.__dataclass_fields__}
        clean = {k: v for k, v in d.items() if k in known}
        return cls(**clean)
