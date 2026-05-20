"""Per-topology AFPM geometry builders.

Each builder takes an :class:`AFPMConfig` and returns a
:class:`GeometryBundle` -- a :class:`pyvista.MultiBlock` with named
component meshes plus the list of names that constitute the rotating
assembly (consumed by :class:`afpm_studio.ui.viewport.ViewportWidget`
to apply the engine's :math:`\\theta_m`).

References
----------
.. [Gie08] J. F. Gieras, R.-J. Wang, M. J. Kamper, *Axial Flux
   Permanent Magnet Brushless Machines*, 2nd ed., Springer, 2008
   -- topologies (sec. 1.3).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pyvista as pv

from .config import AFPMConfig, Topology
from .primitives import annular_sector, axial_cylinder, disc_annulus

_TWO_PI = 2.0 * math.pi

# RGB colours used by the viewport when rendering each named mesh.
COLORS: dict[str, tuple[float, float, float]] = {
    "stator_teeth":      (0.72, 0.74, 0.78),
    "stator_teeth_top":  (0.72, 0.74, 0.78),
    "stator_teeth_bot":  (0.72, 0.74, 0.78),
    "stator_yoke":       (0.55, 0.55, 0.58),
    "stator_yoke_top":   (0.55, 0.55, 0.58),
    "stator_yoke_bot":   (0.55, 0.55, 0.58),
    "stator_frame_top":  (0.45, 0.45, 0.50),
    "stator_frame_bot":  (0.45, 0.45, 0.50),
    "magnets_N":         (0.85, 0.27, 0.22),
    "magnets_S":         (0.22, 0.40, 0.85),
    "magnets_top_N":     (0.85, 0.27, 0.22),
    "magnets_top_S":     (0.22, 0.40, 0.85),
    "magnets_bot_N":     (0.85, 0.27, 0.22),
    "magnets_bot_S":     (0.22, 0.40, 0.85),
    "rotor_back":        (0.32, 0.28, 0.28),
    "rotor_back_top":    (0.32, 0.28, 0.28),
    "rotor_back_bot":    (0.32, 0.28, 0.28),
    "windings":          (0.85, 0.55, 0.25),
    "windings_top":      (0.85, 0.55, 0.25),
    "windings_bot":      (0.85, 0.55, 0.25),
    # Per-phase coil colours (60-degree phase belt). A-B-C palette is
    # picked for high contrast against the silver tooth iron and the
    # red/blue magnets.
    "windings_A":        (0.95, 0.55, 0.20),  # phase A -- copper / orange
    "windings_B":        (0.35, 0.85, 0.45),  # phase B -- green
    "windings_C":        (0.35, 0.55, 0.95),  # phase C -- blue
    "windings_top_A":    (0.95, 0.55, 0.20),
    "windings_top_B":    (0.35, 0.85, 0.45),
    "windings_top_C":    (0.35, 0.55, 0.95),
    "windings_bot_A":    (0.95, 0.55, 0.20),
    "windings_bot_B":    (0.35, 0.85, 0.45),
    "windings_bot_C":    (0.35, 0.55, 0.95),
    "shaft":             (0.30, 0.30, 0.34),
}


@dataclass
class GeometryBundle:
    """Output of a topology builder.

    Attributes
    ----------
    meshes : pyvista.MultiBlock
        Named component meshes. Keys match :data:`COLORS`.
    rotor_actor_names : list[str]
        Subset of ``meshes`` keys that rotate as one rigid assembly.
    """

    meshes: pv.MultiBlock = field(default_factory=pv.MultiBlock)
    rotor_actor_names: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Component helpers
# ---------------------------------------------------------------------------
def _stator_teeth(cfg: AFPMConfig, z_lo: float, z_hi: float) -> pv.PolyData:
    """Q_s angular tooth wedges between two z-planes."""
    R_out = cfg.D_o / 2.0
    R_in = cfg.D_i / 2.0
    dt = _TWO_PI / cfg.Q_s
    blocks = pv.MultiBlock()
    for k in range(cfg.Q_s):
        tc = _TWO_PI * k / cfg.Q_s
        blocks.append(annular_sector(
            R_in, R_out,
            tc - dt * cfg.tooth_fill / 2.0,
            tc + dt * cfg.tooth_fill / 2.0,
            z_lo, z_hi,
        ))
    return blocks.combine()


def _slot_to_phase(k: int, Q_s: int, p_pairs: int) -> int:
    """Return 0/1/2 for the A/B/C phase that slot *k* belongs to.

    Uses the standard 60° phase-belt rule [Pyr14]_: walk the electrical
    angle from slot 0 in 60° belts and read off A+, C-, B+, A-, C+, B-.
    The +/- distinction collapses into the same phase identity here
    (only the colour matters; current direction is tracked separately
    by the dq model that lands in Step 6).
    """
    theta_e_deg = (k * 360.0 * p_pairs / Q_s) % 360.0
    belt = int(theta_e_deg / 60.0) % 6
    # belt -> phase identity (0=A, 1=B, 2=C):
    return (0, 2, 1, 0, 2, 1)[belt]


def _coil_windings_by_phase(
    cfg: AFPMConfig,
    z_lo: float,
    z_hi: float,
    *,
    in_slots: bool,
) -> dict[int, pv.PolyData]:
    """Per-phase annular-sector coil meshes.

    Returns ``{0: A_mesh, 1: B_mesh, 2: C_mesh}``. Each slot's
    ``cfg.n_coil_splits + 1`` stacked sub-coils land in whichever phase
    bin :func:`_slot_to_phase` assigns to that slot. Rendering each phase
    in its own colour lets the user see the dq phase-belt structure --
    in particular how an alpha_p / Q_s edit redistributes coils between
    phases (which is the whole reason "winding changes flip polarity").

    For slotted topologies the coil mesh extends 2 mm past the tooth on
    each side (a visual end-turn overhang); see [Pyr14]_ sec. 2.5 for
    why the real end-turn length is much larger.

    Parameters
    ----------
    in_slots : bool
        ``True`` for slotted topologies (SSSR / YASA / TORUS); coils sit
        in inter-tooth gaps. ``False`` for coreless; coils evenly
        distributed with a small inter-coil gap.
    """
    R_out = cfg.D_o / 2.0
    R_in = cfg.D_i / 2.0
    dt = _TWO_PI / cfg.Q_s

    if in_slots:
        angular = dt * (1.0 - cfg.tooth_fill * 0.7)
        center_offset = 0.5
        end_turn = 0.002
        z_lo -= end_turn
        z_hi += end_turn
    else:
        angular = dt * 0.85
        center_offset = 0.5

    n_sub = max(1, int(cfg.n_coil_splits) + 1)
    radial_gap = 0.0005 if n_sub > 1 else 0.0
    radial_total = (R_out - R_in) - (n_sub - 1) * radial_gap
    if radial_total <= 0.0:
        radial_total = R_out - R_in
        radial_gap = 0.0
    sub_w = radial_total / n_sub

    blocks: dict[int, pv.MultiBlock] = {0: pv.MultiBlock(),
                                        1: pv.MultiBlock(),
                                        2: pv.MultiBlock()}
    for k in range(cfg.Q_s):
        phase = _slot_to_phase(k, cfg.Q_s, cfg.p_pairs)
        tc = _TWO_PI * (k + center_offset) / cfg.Q_s
        th_lo = tc - 0.5 * angular
        th_hi = tc + 0.5 * angular
        for s in range(n_sub):
            R_sub_out = R_out - s * (sub_w + radial_gap)
            R_sub_in = R_sub_out - sub_w
            blocks[phase].append(annular_sector(
                R_sub_in, R_sub_out, th_lo, th_hi, z_lo, z_hi,
            ))
    return {p: blocks[p].combine() for p in (0, 1, 2)}


def _magnet_disc(
    cfg: AFPMConfig,
    z_lo: float,
    z_hi: float,
) -> tuple[pv.PolyData, pv.PolyData]:
    """2p magnet wedges, alternating N/S. Returns (N-magnets, S-magnets)."""
    P_poles = 2 * cfg.p_pairs
    R_out = cfg.D_o / 2.0
    R_in = cfg.D_i / 2.0
    dp = _TWO_PI / P_poles
    blocks_n = pv.MultiBlock()
    blocks_s = pv.MultiBlock()
    for k in range(P_poles):
        tc = _TWO_PI * k / P_poles
        seg = annular_sector(
            R_in, R_out,
            tc - dp * cfg.alpha_p / 2.0,
            tc + dp * cfg.alpha_p / 2.0,
            z_lo, z_hi,
        )
        (blocks_n if k % 2 == 0 else blocks_s).append(seg)
    return blocks_n.combine(), blocks_s.combine()


def _shaft(cfg: AFPMConfig, z_lo: float, z_hi: float) -> pv.PolyData:
    """Through-shaft from below the lowest component to above the highest."""
    pad = 0.020
    return axial_cylinder(cfg.D_shaft / 2.0, z_lo - pad, z_hi + pad)


# ---------------------------------------------------------------------------
# Topology builders
# ---------------------------------------------------------------------------
def build_sssr(cfg: AFPMConfig) -> GeometryBundle:
    """Single-stator (top) + single-rotor (bottom).

    Axial stack (top -> bottom):
        stator yoke -> stator teeth -> airgap -> magnets -> rotor back.
    """
    R_out = cfg.D_o / 2.0
    R_in = cfg.D_i / 2.0
    h_tooth = cfg.L_axial * 0.40

    z_yoke_hi = cfg.L_axial / 2.0 + cfg.h_yoke
    z_yoke_lo = cfg.L_axial / 2.0
    z_tooth_hi = z_yoke_lo
    z_tooth_lo = z_tooth_hi - h_tooth
    z_mag_hi = z_tooth_lo - cfg.g
    z_mag_lo = z_mag_hi - cfg.h_m
    z_back_hi = z_mag_lo
    z_back_lo = z_back_hi - cfg.h_rotor_back

    mb = pv.MultiBlock()
    mb["stator_yoke"] = disc_annulus(R_in, R_out + 0.005, z_yoke_lo, z_yoke_hi)
    mb["stator_teeth"] = _stator_teeth(cfg, z_tooth_lo, z_tooth_hi)
    phases = _coil_windings_by_phase(cfg, z_tooth_lo, z_tooth_hi, in_slots=True)
    mb["windings_A"] = phases[0]
    mb["windings_B"] = phases[1]
    mb["windings_C"] = phases[2]
    mag_n, mag_s = _magnet_disc(cfg, z_mag_lo, z_mag_hi)
    mb["magnets_N"] = mag_n
    mb["magnets_S"] = mag_s
    mb["rotor_back"] = disc_annulus(R_in - 0.005, R_out + 0.005, z_back_lo, z_back_hi)
    mb["shaft"] = _shaft(cfg, z_back_lo, z_yoke_hi)

    return GeometryBundle(
        meshes=mb,
        rotor_actor_names=["magnets_N", "magnets_S", "rotor_back", "shaft"],
    )


def build_yasa(cfg: AFPMConfig) -> GeometryBundle:
    """YASA: 2 yokeless segmented stators sandwiching 1 magnet rotor.

    Axial stack (symmetric about z=0):
        top stator teeth | airgap | magnets | airgap | bottom stator teeth.
    """
    R_out = cfg.D_o / 2.0
    h_tooth = cfg.L_axial * 0.30

    z_mag_hi = cfg.h_m / 2.0
    z_mag_lo = -cfg.h_m / 2.0
    z_top_lo = z_mag_hi + cfg.g
    z_top_hi = z_top_lo + h_tooth
    z_bot_hi = z_mag_lo - cfg.g
    z_bot_lo = z_bot_hi - h_tooth

    mb = pv.MultiBlock()
    mb["stator_teeth_top"] = _stator_teeth(cfg, z_top_lo, z_top_hi)
    mb["stator_teeth_bot"] = _stator_teeth(cfg, z_bot_lo, z_bot_hi)
    top_phases = _coil_windings_by_phase(cfg, z_top_lo, z_top_hi, in_slots=True)
    bot_phases = _coil_windings_by_phase(cfg, z_bot_lo, z_bot_hi, in_slots=True)
    mb["windings_top_A"] = top_phases[0]
    mb["windings_top_B"] = top_phases[1]
    mb["windings_top_C"] = top_phases[2]
    mb["windings_bot_A"] = bot_phases[0]
    mb["windings_bot_B"] = bot_phases[1]
    mb["windings_bot_C"] = bot_phases[2]
    # Visual retaining frames stand in for the (real) potting / housing.
    mb["stator_frame_top"] = disc_annulus(R_out + 0.005, R_out + 0.012, z_top_lo, z_top_hi)
    mb["stator_frame_bot"] = disc_annulus(R_out + 0.005, R_out + 0.012, z_bot_lo, z_bot_hi)
    mag_n, mag_s = _magnet_disc(cfg, z_mag_lo, z_mag_hi)
    mb["magnets_N"] = mag_n
    mb["magnets_S"] = mag_s
    mb["shaft"] = _shaft(cfg, z_bot_lo, z_top_hi)

    return GeometryBundle(
        meshes=mb,
        rotor_actor_names=["magnets_N", "magnets_S", "shaft"],
    )


def build_torus_ns(cfg: AFPMConfig) -> GeometryBundle:
    """TORUS-NS: stator sandwiched between 2 rotors with N-S aligned magnets.

    The two rotors' magnet rings have *the same* axial polarity facing the
    stator, so flux travels axially through the stator (thin yoke OK).
    """
    R_out = cfg.D_o / 2.0
    R_in = cfg.D_i / 2.0

    h_stack = cfg.L_axial * 0.40
    h_yoke = cfg.h_yoke
    h_tooth = (h_stack - h_yoke) / 2.0

    z_yoke_hi = h_yoke / 2.0
    z_yoke_lo = -h_yoke / 2.0
    z_top_tooth_lo = z_yoke_hi
    z_top_tooth_hi = z_top_tooth_lo + h_tooth
    z_bot_tooth_hi = z_yoke_lo
    z_bot_tooth_lo = z_bot_tooth_hi - h_tooth

    z_mag_top_lo = z_top_tooth_hi + cfg.g
    z_mag_top_hi = z_mag_top_lo + cfg.h_m
    z_back_top_hi = z_mag_top_hi + cfg.h_rotor_back

    z_mag_bot_hi = z_bot_tooth_lo - cfg.g
    z_mag_bot_lo = z_mag_bot_hi - cfg.h_m
    z_back_bot_lo = z_mag_bot_lo - cfg.h_rotor_back

    mb = pv.MultiBlock()
    mb["stator_yoke"] = disc_annulus(R_in, R_out + 0.005, z_yoke_lo, z_yoke_hi)
    mb["stator_teeth_top"] = _stator_teeth(cfg, z_top_tooth_lo, z_top_tooth_hi)
    mb["stator_teeth_bot"] = _stator_teeth(cfg, z_bot_tooth_lo, z_bot_tooth_hi)
    top_phases = _coil_windings_by_phase(
        cfg, z_top_tooth_lo, z_top_tooth_hi, in_slots=True)
    bot_phases = _coil_windings_by_phase(
        cfg, z_bot_tooth_lo, z_bot_tooth_hi, in_slots=True)
    mb["windings_top_A"] = top_phases[0]
    mb["windings_top_B"] = top_phases[1]
    mb["windings_top_C"] = top_phases[2]
    mb["windings_bot_A"] = bot_phases[0]
    mb["windings_bot_B"] = bot_phases[1]
    mb["windings_bot_C"] = bot_phases[2]

    mag_t_n, mag_t_s = _magnet_disc(cfg, z_mag_top_lo, z_mag_top_hi)
    mb["magnets_top_N"] = mag_t_n
    mb["magnets_top_S"] = mag_t_s
    mb["rotor_back_top"] = disc_annulus(
        R_in - 0.005, R_out + 0.005, z_mag_top_hi, z_back_top_hi
    )

    mag_b_n, mag_b_s = _magnet_disc(cfg, z_mag_bot_lo, z_mag_bot_hi)
    mb["magnets_bot_N"] = mag_b_n
    mb["magnets_bot_S"] = mag_b_s
    mb["rotor_back_bot"] = disc_annulus(
        R_in - 0.005, R_out + 0.005, z_back_bot_lo, z_mag_bot_lo
    )

    mb["shaft"] = _shaft(cfg, z_back_bot_lo, z_back_top_hi)

    return GeometryBundle(
        meshes=mb,
        rotor_actor_names=[
            "magnets_top_N", "magnets_top_S", "rotor_back_top",
            "magnets_bot_N", "magnets_bot_S", "rotor_back_bot",
            "shaft",
        ],
    )


def build_torus_nn(cfg: AFPMConfig) -> GeometryBundle:
    """TORUS-NN: same physical stack as NS but with N-N (opposed) magnet alignment.

    Flux is forced to travel circumferentially through the stator yoke
    -- a thicker yoke is implied. Visually distinguished here by
    swapping the N/S colours on the bottom rotor (so the user sees the
    polarity inversion).
    """
    bundle = build_torus_ns(cfg)
    mb = bundle.meshes
    mb["magnets_bot_N"], mb["magnets_bot_S"] = mb["magnets_bot_S"], mb["magnets_bot_N"]
    return bundle


def build_coreless(cfg: AFPMConfig) -> GeometryBundle:
    """Coreless: 2 magnet rotors with an iron-free winding bundle between them.

    No teeth, no yoke -> zero cogging. Lower torque density than
    iron-cored topologies, but ideal for low-vibration applications.
    """
    R_out = cfg.D_o / 2.0
    R_in = cfg.D_i / 2.0
    h_winding = cfg.L_axial * 0.30

    z_win_hi = h_winding / 2.0
    z_win_lo = -h_winding / 2.0

    z_mag_top_lo = z_win_hi + cfg.g
    z_mag_top_hi = z_mag_top_lo + cfg.h_m
    z_back_top_hi = z_mag_top_hi + cfg.h_rotor_back

    z_mag_bot_hi = z_win_lo - cfg.g
    z_mag_bot_lo = z_mag_bot_hi - cfg.h_m
    z_back_bot_lo = z_mag_bot_lo - cfg.h_rotor_back

    mb = pv.MultiBlock()
    phases = _coil_windings_by_phase(cfg, z_win_lo, z_win_hi, in_slots=False)
    mb["windings_A"] = phases[0]
    mb["windings_B"] = phases[1]
    mb["windings_C"] = phases[2]

    mag_t_n, mag_t_s = _magnet_disc(cfg, z_mag_top_lo, z_mag_top_hi)
    mb["magnets_top_N"] = mag_t_n
    mb["magnets_top_S"] = mag_t_s
    mb["rotor_back_top"] = disc_annulus(
        R_in - 0.005, R_out + 0.005, z_mag_top_hi, z_back_top_hi
    )

    # Bottom rotor mirrored so opposite poles face across the airgap
    # (Halbach-like attractive arrangement).
    mag_b_n, mag_b_s = _magnet_disc(cfg, z_mag_bot_lo, z_mag_bot_hi)
    mb["magnets_bot_N"] = mag_b_s
    mb["magnets_bot_S"] = mag_b_n
    mb["rotor_back_bot"] = disc_annulus(
        R_in - 0.005, R_out + 0.005, z_back_bot_lo, z_mag_bot_lo
    )

    mb["shaft"] = _shaft(cfg, z_back_bot_lo, z_back_top_hi)

    return GeometryBundle(
        meshes=mb,
        rotor_actor_names=[
            "magnets_top_N", "magnets_top_S", "rotor_back_top",
            "magnets_bot_N", "magnets_bot_S", "rotor_back_bot",
            "shaft",
        ],
    )


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------
_BUILDERS = {
    Topology.SSSR:     build_sssr,
    Topology.TORUS_NS: build_torus_ns,
    Topology.TORUS_NN: build_torus_nn,
    Topology.YASA:     build_yasa,
    Topology.CORELESS: build_coreless,
}


def build_geometry(cfg: AFPMConfig) -> GeometryBundle:
    """Dispatch to the topology-specific builder."""
    return _BUILDERS[cfg.topology](cfg)
