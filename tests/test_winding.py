"""Tests for the stator winding designer.

Two layers:

* :class:`AFPMConfig` carries the winding fields end-to-end through
  :meth:`to_dict` / :meth:`from_dict` (preset round-trip).
* :class:`WindingDesignerWidget` exposes the same fields and emits a
  fresh config on edit. Smoke-only -- runs under offscreen Qt.
"""

from __future__ import annotations

import math
import os
import sys

import pytest

from afpm_studio.geometry import AFPMConfig, WindingPattern, WireType


# ---------------------------------------------------------------------------
# AFPMConfig serialisation
# ---------------------------------------------------------------------------
def test_defaults_are_round_solid_concentrated() -> None:
    cfg = AFPMConfig()
    assert cfg.wire_type == WireType.ROUND_SOLID
    assert cfg.winding_pattern == WindingPattern.CONCENTRATED
    assert cfg.turns_per_coil == 24


def test_to_from_dict_round_trips_enums() -> None:
    cfg = AFPMConfig(
        wire_type=WireType.MSO,
        winding_pattern=WindingPattern.FRACTIONAL_SLOT,
        turns_per_coil=18,
        n_strands=60,
        strand_diameter=0.0003,
        n_coil_splits=2,
    )
    d = cfg.to_dict()
    # JSON-friendly string in the dict form.
    assert d["wire_type"] == "mso"
    assert d["winding_pattern"] == "fractional_slot"
    assert d["n_coil_splits"] == 2
    back = AFPMConfig.from_dict(d)
    assert back == cfg


def test_n_coil_splits_defaults_to_unsplit() -> None:
    assert AFPMConfig().n_coil_splits == 0


def test_from_dict_ignores_unknown_keys_and_falls_back_for_missing() -> None:
    """Old presets without winding fields still load with sensible defaults."""
    legacy = {
        "topology": "yasa", "D_o": 0.20, "D_i": 0.10, "L_axial": 0.05,
        "g": 0.001, "h_m": 0.005, "p_pairs": 8, "Q_s": 24, "alpha_p": 0.78,
        "Br": 1.32, "lambda_PM": 0.08,
    }
    cfg = AFPMConfig.from_dict(legacy)
    # Defaults applied:
    assert cfg.wire_type == WireType.ROUND_SOLID
    assert cfg.winding_pattern == WindingPattern.CONCENTRATED
    assert cfg.turns_per_coil == 24


# ---------------------------------------------------------------------------
# Widget smoke (offscreen Qt)
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("AFPM_HEADLESS", "1")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication(sys.argv)


@pytest.mark.gui
def test_widget_loads_and_returns_matching_config(qapp) -> None:
    from afpm_studio.ui.winding_designer import WindingDesignerWidget

    w = WindingDesignerWidget()
    cfg = AFPMConfig(
        wire_type=WireType.ROUND_LITZ,
        winding_pattern=WindingPattern.DISTRIBUTED_WAVE,
        turns_per_coil=30, n_strands=45, strand_diameter=0.00035,
    )
    w.load_config(cfg)
    out = w.current_config()
    assert out.wire_type == WireType.ROUND_LITZ
    assert out.winding_pattern == WindingPattern.DISTRIBUTED_WAVE
    assert out.turns_per_coil == 30
    assert out.n_strands == 45
    assert out.strand_diameter == pytest.approx(0.00035, abs=1e-8)


@pytest.mark.gui
def test_widget_emits_winding_changed_on_edit(qapp) -> None:
    from afpm_studio.ui.winding_designer import WindingDesignerWidget

    w = WindingDesignerWidget()
    received: list[AFPMConfig] = []
    w.winding_changed.connect(lambda cfg: received.append(cfg))
    w._sb_turns.setValue(42)  # type: ignore[attr-defined]   # noqa: SLF001
    assert received, "winding_changed must fire on a spinbox edit"
    assert received[-1].turns_per_coil == 42


@pytest.mark.gui
def test_apply_button_emits_winding_applied(qapp) -> None:
    """Editing alone must NOT fire winding_applied; only the button does."""
    from afpm_studio.ui.winding_designer import WindingDesignerWidget

    w = WindingDesignerWidget()
    applied: list[AFPMConfig] = []
    w.winding_applied.connect(lambda cfg: applied.append(cfg))

    # Edit several fields -- no applied signal yet.
    w._sb_turns.setValue(36)        # noqa: SLF001
    w._sb_splits.setValue(2)        # noqa: SLF001
    assert applied == []

    # Now click the Apply button.
    w._btn_apply.click()            # noqa: SLF001
    assert len(applied) == 1
    cfg = applied[0]
    assert cfg.turns_per_coil == 36
    assert cfg.n_coil_splits == 2


@pytest.mark.gui
def test_winding_preview_redraws_across_wire_types(qapp) -> None:
    """WindingPreviewView must accept every WireType without raising."""
    from afpm_studio.ui.winding_preview import WindingPreviewView

    view = WindingPreviewView()
    for wt in WireType:
        cfg = AFPMConfig(wire_type=wt)
        view.update_from_config(cfg)  # must not raise
    # Overflow path: stuff too many turns into a tiny coil window.
    cfg_overflow = AFPMConfig(turns_per_coil=500, wire_diameter=0.003)
    view.update_from_config(cfg_overflow)


@pytest.mark.gui
def test_winding_preview_handles_all_patterns(qapp) -> None:
    from afpm_studio.geometry import WindingPattern
    from afpm_studio.ui.winding_preview import WindingPreviewView

    view = WindingPreviewView()
    for wp in WindingPattern:
        cfg = AFPMConfig(winding_pattern=wp)
        view.update_from_config(cfg)


@pytest.mark.gui
def test_winding_preview_renders_radial_splits(qapp) -> None:
    """0..5 radial splits must all redraw without raising."""
    from afpm_studio.ui.winding_preview import WindingPreviewView

    view = WindingPreviewView()
    for n in (0, 1, 2, 3, 5):
        view.update_from_config(AFPMConfig(n_coil_splits=n))
    # Pathological case: more splits than fit in the radial extent.
    view.update_from_config(AFPMConfig(n_coil_splits=50))


# ---------------------------------------------------------------------------
# Engineering ballparks (numeric sanity)
# ---------------------------------------------------------------------------
def test_round_solid_area_matches_pi_r_squared() -> None:
    from afpm_studio.ui.winding_designer import _conductor_area

    cfg = AFPMConfig(wire_type=WireType.ROUND_SOLID, wire_diameter=0.002)
    A = _conductor_area(cfg)
    assert A == pytest.approx(math.pi * 0.001 ** 2)


def test_litz_area_scales_with_strand_count() -> None:
    from afpm_studio.ui.winding_designer import _conductor_area

    cfg_1 = AFPMConfig(wire_type=WireType.ROUND_LITZ,
                       strand_diameter=0.0003, n_strands=20)
    cfg_2 = AFPMConfig(wire_type=WireType.ROUND_LITZ,
                       strand_diameter=0.0003, n_strands=40)
    assert _conductor_area(cfg_2) == pytest.approx(2.0 * _conductor_area(cfg_1))


def test_dc_resistance_scales_with_turns() -> None:
    from afpm_studio.ui.winding_designer import (
        _coil_dc_resistance,
        _conductor_area,
        _mean_turn_length,
    )

    cfg = AFPMConfig(turns_per_coil=10, wire_diameter=0.0015)
    A = _conductor_area(cfg)
    L = _mean_turn_length(cfg)
    R10 = _coil_dc_resistance(cfg, A, L)

    cfg2 = AFPMConfig(turns_per_coil=20, wire_diameter=0.0015)
    R20 = _coil_dc_resistance(cfg2, A, L)

    assert R20 == pytest.approx(2.0 * R10)
