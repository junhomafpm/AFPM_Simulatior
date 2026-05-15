"""JSON preset roundtrip + sample preset sanity tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from afpm_studio.geometry import AFPMConfig, Topology
from afpm_studio.io import load_preset, save_preset

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = REPO_ROOT / "data" / "presets"


def test_roundtrip_preserves_fields(tmp_path: Path) -> None:
    cfg = AFPMConfig(
        topology=Topology.TORUS_NN,
        D_o=0.250, D_i=0.140, L_axial=0.070,
        g=0.0012, h_m=0.007,
        p_pairs=10, Q_s=30,
        alpha_p=0.82, Br=1.30, lambda_PM=0.075,
        h_yoke=0.009, h_rotor_back=0.007, D_shaft=0.028,
        tooth_fill=0.62,
    )
    out = tmp_path / "rt.json"
    save_preset(cfg, out)
    cfg2 = load_preset(out)
    assert cfg2.topology == Topology.TORUS_NN
    assert cfg2.D_o == pytest.approx(0.250)
    assert cfg2.p_pairs == 10
    assert cfg2.Q_s == 30
    assert cfg2.alpha_p == pytest.approx(0.82)


def test_unknown_keys_are_dropped(tmp_path: Path) -> None:
    """Old-schema presets keep loading after schema growth."""
    raw = tmp_path / "legacy.json"
    raw.write_text(
        '{"topology": "sssr", "D_o": 0.2, "future_field": 42}',
        encoding="utf-8",
    )
    cfg = load_preset(raw)
    assert cfg.topology == Topology.SSSR
    assert cfg.D_o == pytest.approx(0.2)


def test_load_rejects_non_dict_root(tmp_path: Path) -> None:
    raw = tmp_path / "bad.json"
    raw.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(ValueError):
        load_preset(raw)


@pytest.mark.parametrize("name,expected_topology", [
    ("yasa-15kW.json",     Topology.YASA),
    ("torus-5kW.json",     Topology.TORUS_NS),
    ("coreless-2kW.json",  Topology.CORELESS),
])
def test_sample_preset_loads(name: str, expected_topology: Topology) -> None:
    """Each shipped sample preset is well-formed and produces a buildable cfg."""
    from afpm_studio.geometry import build_geometry

    p = SAMPLE_DIR / name
    assert p.exists(), f"missing sample preset: {p}"
    cfg = load_preset(p)
    assert cfg.topology == expected_topology
    bundle = build_geometry(cfg)
    assert bundle.meshes.n_blocks > 0
    assert len(bundle.rotor_actor_names) >= 2
