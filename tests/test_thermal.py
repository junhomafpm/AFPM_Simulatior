"""Sanity tests for the 4-node LPTN thermal model."""

from __future__ import annotations

import pytest

from afpm_studio.geometry import AFPMConfig
from afpm_studio.sim.thermal import (
    LPTN4,
    ThermalState,
    build_lptn,
    step_lptn,
    steady_state,
)


def test_lptn_resistors_and_capacitances_positive() -> None:
    lptn = build_lptn(AFPMConfig())
    assert lptn.C_winding > 0
    assert lptn.C_iron > 0
    assert lptn.C_magnet > 0
    for R in (lptn.R_wi, lptn.R_ia, lptn.R_wa, lptn.R_mi, lptn.R_ma):
        assert R > 0


def test_zero_input_holds_ambient() -> None:
    """No heat sources -> all nodes converge to T_ambient."""
    lptn = build_lptn(AFPMConfig())
    st = steady_state(lptn, T_ambient=25.0, Q_w=0.0, Q_i=0.0, Q_m=0.0)
    assert st.T_winding == pytest.approx(25.0, abs=1e-6)
    assert st.T_iron == pytest.approx(25.0, abs=1e-6)
    assert st.T_magnet == pytest.approx(25.0, abs=1e-6)


def test_winding_hotter_than_ambient_under_copper_loss() -> None:
    lptn = build_lptn(AFPMConfig())
    st = steady_state(lptn, T_ambient=25.0, Q_w=100.0, Q_i=0.0, Q_m=0.0)
    # Some rise expected; bounded by overheating sanity (< 250 °C)
    assert 25.0 < st.T_winding < 250.0
    # Iron and magnet must be cooler than winding but hotter than ambient
    assert st.T_iron > 25.0
    assert st.T_iron < st.T_winding


def test_steady_state_linear_in_heat_input() -> None:
    """Linear LPTN -> doubling Q doubles ΔT."""
    lptn = build_lptn(AFPMConfig())
    s1 = steady_state(lptn, T_ambient=20.0, Q_w=50.0, Q_i=20.0, Q_m=2.0)
    s2 = steady_state(lptn, T_ambient=20.0, Q_w=100.0, Q_i=40.0, Q_m=4.0)
    d1 = s1.T_winding - 20.0
    d2 = s2.T_winding - 20.0
    assert d2 == pytest.approx(2.0 * d1, rel=1e-6)


def test_transient_step_warms_up_winding_first() -> None:
    """Time-domain step: winding heats faster than iron under copper load
    (lowest C_w and direct heat injection)."""
    lptn = build_lptn(AFPMConfig())
    st = ThermalState(T_winding=25.0, T_iron=25.0, T_magnet=25.0, T_ambient=25.0)
    for _ in range(100):
        step_lptn(st, lptn, Q_w=100.0, Q_i=20.0, Q_m=2.0, dt=1.0)  # 100 s
    assert st.T_winding > st.T_iron
    assert st.T_iron > st.T_ambient


def test_transient_converges_to_steady_state() -> None:
    """Long-time integration must approach the linear steady-state
    solution within 0.5 K."""
    cfg = AFPMConfig()
    lptn = build_lptn(cfg)
    Q_w, Q_i, Q_m = 80.0, 25.0, 1.0
    Ta = 30.0
    target = steady_state(lptn, T_ambient=Ta, Q_w=Q_w, Q_i=Q_i, Q_m=Q_m)
    st = ThermalState(T_winding=Ta, T_iron=Ta, T_magnet=Ta, T_ambient=Ta)
    for _ in range(20000):  # 20000 s = 5.5 h (well past τ for 4-node)
        step_lptn(st, lptn, Q_w=Q_w, Q_i=Q_i, Q_m=Q_m, dt=1.0)
    assert abs(st.T_winding - target.T_winding) < 0.5
    assert abs(st.T_iron - target.T_iron) < 0.5
