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


def _winding_bundles(cfg: AFPMConfig, z_lo: float, z_hi: float) -> pv.PolyData:
    """Coreless stator stand-in: Q_s rectangular copper bundles."""
    R_out = cfg.D_o / 2.0 - 0.003
    R_in = cfg.D_i / 2.0 + 0.003
    dt = _TWO_PI / cfg.Q_s
    fill = 0.60
    blocks = pv.MultiBlock()
    for k in range(cfg.Q_s):
        tc = _TWO_PI * k / cfg.Q_s
        blocks.append(annular_sector(
            R_in, R_out,
            tc - dt * fill / 2.0,
            tc + dt * fill / 2.0,
            z_lo, z_hi,
        ))
    return blocks.combine()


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
    mb["windings"] = _winding_bundles(cfg, z_win_lo, z_win_hi)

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
