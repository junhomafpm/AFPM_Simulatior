"""Per-topology builder inventory tests.

The Step 2 builders return a :class:`GeometryBundle` with a known set
of named meshes per topology. These tests lock the inventory down so
viewport rendering / Step 8 actor wiring stays consistent.
"""

from __future__ import annotations

import pytest

from afpm_studio.geometry import (
    AFPMConfig,
    Topology,
    build_coreless,
    build_geometry,
    build_sssr,
    build_torus_nn,
    build_torus_ns,
    build_yasa,
)


@pytest.fixture
def default_cfg() -> AFPMConfig:
    return AFPMConfig()


# ---------------------------------------------------------------------------
# Inventory expectations per topology.
# ---------------------------------------------------------------------------
def _all_mesh_names(bundle) -> set[str]:
    return set(bundle.meshes.keys())


def test_sssr_has_expected_components(default_cfg) -> None:
    cfg = AFPMConfig(topology=Topology.SSSR)
    bundle = build_sssr(cfg)
    names = _all_mesh_names(bundle)
    # Phase-split coil meshes replaced the single "windings" entry.
    assert {"stator_yoke", "stator_teeth",
            "windings_A", "windings_B", "windings_C",
            "magnets_N", "magnets_S",
            "rotor_back", "shaft"} <= names
    rotors = set(bundle.rotor_actor_names)
    for ph in ("A", "B", "C"):
        assert f"windings_{ph}" not in rotors
    assert {"magnets_N", "magnets_S", "rotor_back", "shaft"} <= rotors


def test_yasa_has_two_stators_and_no_yoke() -> None:
    cfg = AFPMConfig(topology=Topology.YASA)
    bundle = build_yasa(cfg)
    names = _all_mesh_names(bundle)
    assert "stator_teeth_top" in names
    assert "stator_teeth_bot" in names
    # 3-phase split: top_A/B/C and bot_A/B/C
    for side in ("top", "bot"):
        for ph in ("A", "B", "C"):
            assert f"windings_{side}_{ph}" in names
    assert "stator_yoke" not in names  # yokeless
    rotors = set(bundle.rotor_actor_names)
    assert "stator_teeth_top" not in rotors
    assert "windings_top_A" not in rotors    # windings ride the stator too
    assert "magnets_N" in rotors


def test_torus_ns_has_two_rotors_and_one_stator_yoke() -> None:
    cfg = AFPMConfig(topology=Topology.TORUS_NS)
    bundle = build_torus_ns(cfg)
    names = _all_mesh_names(bundle)
    assert "stator_yoke" in names
    assert "stator_teeth_top" in names and "stator_teeth_bot" in names
    assert "magnets_top_N" in names and "magnets_bot_N" in names
    assert "rotor_back_top" in names and "rotor_back_bot" in names


def test_torus_nn_is_same_geometry_as_ns_with_swapped_bottom_polarity() -> None:
    cfg = AFPMConfig(topology=Topology.TORUS_NN)
    nn = build_torus_nn(cfg)
    ns = build_torus_ns(cfg)
    # Same set of mesh names...
    assert _all_mesh_names(nn) == _all_mesh_names(ns)
    # ...but the bottom N/S meshes are swapped: NN's bot_N is geometrically NS's bot_S.
    n_pts_nn_bot_N = nn.meshes["magnets_bot_N"].n_points
    n_pts_ns_bot_S = ns.meshes["magnets_bot_S"].n_points
    assert n_pts_nn_bot_N == n_pts_ns_bot_S


def test_coreless_has_windings_not_iron_teeth() -> None:
    cfg = AFPMConfig(topology=Topology.CORELESS)
    bundle = build_coreless(cfg)
    names = _all_mesh_names(bundle)
    # Per-phase split coil meshes are present, iron isn't.
    for ph in ("A", "B", "C"):
        assert f"windings_{ph}" in names
    assert not any(k.startswith("stator_teeth") for k in names)
    assert not any(k.startswith("stator_yoke") for k in names)


# ---------------------------------------------------------------------------
# Dispatcher correctness.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("topology", list(Topology))
def test_build_geometry_dispatches_to_correct_builder(topology: Topology) -> None:
    cfg = AFPMConfig(topology=topology)
    bundle = build_geometry(cfg)
    # Common invariants across all topologies.
    assert bundle.meshes.n_blocks > 0
    assert len(bundle.rotor_actor_names) >= 2
    mesh_keys = set(bundle.meshes.keys())
    for name in bundle.rotor_actor_names:
        assert name in mesh_keys, (
            f"{topology}: rotor name {name!r} missing from meshes"
        )


# ---------------------------------------------------------------------------
# Slot-count / pole-count parameter sensitivity.
# ---------------------------------------------------------------------------
def test_slot_count_change_affects_tooth_mesh_point_count() -> None:
    cfg24 = AFPMConfig(topology=Topology.SSSR, Q_s=24)
    cfg48 = AFPMConfig(topology=Topology.SSSR, Q_s=48)
    b24 = build_sssr(cfg24)
    b48 = build_sssr(cfg48)
    # 48 teeth -> roughly twice the mesh-point budget for stator_teeth.
    assert b48.meshes["stator_teeth"].n_points > 1.8 * b24.meshes["stator_teeth"].n_points


def test_pole_count_change_affects_magnet_mesh_point_count() -> None:
    cfg8 = AFPMConfig(topology=Topology.SSSR, p_pairs=8)
    cfg16 = AFPMConfig(topology=Topology.SSSR, p_pairs=16)
    b8 = build_sssr(cfg8)
    b16 = build_sssr(cfg16)
    pts8 = b8.meshes["magnets_N"].n_points + b8.meshes["magnets_S"].n_points
    pts16 = b16.meshes["magnets_N"].n_points + b16.meshes["magnets_S"].n_points
    assert pts16 > 1.8 * pts8


# ---------------------------------------------------------------------------
# Sub-coil splits must reach the 3D mesh.
# ---------------------------------------------------------------------------
def test_n_coil_splits_grows_winding_mesh() -> None:
    """One split should roughly double total per-side coil mesh points."""
    def _top_total(b) -> int:
        return sum(b.meshes[f"windings_top_{ph}"].n_points for ph in "ABC")

    b0 = build_yasa(AFPMConfig(topology=Topology.YASA, n_coil_splits=0))
    b1 = build_yasa(AFPMConfig(topology=Topology.YASA, n_coil_splits=1))
    b3 = build_yasa(AFPMConfig(topology=Topology.YASA, n_coil_splits=3))
    p0, p1, p3 = _top_total(b0), _top_total(b1), _top_total(b3)
    assert p1 > 1.8 * p0
    assert p3 > 3.5 * p0


@pytest.mark.parametrize("topology", [
    Topology.SSSR, Topology.YASA, Topology.TORUS_NS,
    Topology.TORUS_NN, Topology.CORELESS,
])
def test_every_topology_has_at_least_one_winding_mesh(topology: Topology) -> None:
    cfg = AFPMConfig(topology=topology)
    bundle = build_geometry(cfg)
    names = _all_mesh_names(bundle)
    # Every topology now exposes per-phase coil meshes (A/B/C).
    phase_meshes = [n for n in names if "windings" in n
                    and n.endswith(("_A", "_B", "_C"))]
    assert phase_meshes, f"{topology}: no per-phase windings mesh"


# ---------------------------------------------------------------------------
# Phase distribution sanity.
# ---------------------------------------------------------------------------
def test_phase_distribution_changes_when_q_changes() -> None:
    """A different Q_s redistributes slots between phases.

    Q=24, p=8  -> q = 0.5  (fractional, concentrated)
    Q=36, p=6  -> q = 1.0  (integer, distributed)
    The split between A / B / C mesh sizes must change.
    """
    a = build_geometry(AFPMConfig(topology=Topology.SSSR, Q_s=24, p_pairs=8))
    b = build_geometry(AFPMConfig(topology=Topology.SSSR, Q_s=36, p_pairs=6))
    a_sig = tuple(a.meshes[f"windings_{ph}"].n_points for ph in "ABC")
    b_sig = tuple(b.meshes[f"windings_{ph}"].n_points for ph in "ABC")
    assert a_sig != b_sig
