"""Smoke tests for Step 1 scaffold.

These tests must pass without a display server: they exercise the pure-Python
layers (units, constants, schema) and verify that the Qt MainWindow can be
*constructed* under the offscreen platform plugin without crashing.
"""

from __future__ import annotations

import os
import sys

import pytest


def test_version_string() -> None:
    import afpm_studio

    assert isinstance(afpm_studio.__version__, str)
    assert afpm_studio.__version__.count(".") >= 1


def test_unit_roundtrip() -> None:
    from afpm_studio.units import Quantity, from_si, to_si

    assert to_si(150.0, "mm") == pytest.approx(0.150)
    assert from_si(0.150, "mm") == pytest.approx(150.0)
    assert to_si(25.0, "degC") == pytest.approx(298.15)
    assert from_si(298.15, "degC") == pytest.approx(25.0)
    q = Quantity.from_user(3000.0, "rpm")
    assert q.in_unit("rad/s") == pytest.approx(2 * 3.141592653589793 * 50.0, rel=1e-9)


def test_constants_load() -> None:
    from afpm_studio import constants as c

    assert c.MU_0 > 0
    assert c.VALIDATION_TOL["A_airgap_pm_rms"] == 0.01


def test_parameter_schema_has_full_geometry_keys() -> None:
    """Tree exposes design groups; Winding moved to its own tab/widget."""
    from afpm_studio.ui.parameter_tree import _schema

    names = {p.name for p in _schema()}
    for required in ("Geometry", "Slot", "Magnet", "Electrical", "Thermal"):
        assert required in names, f"missing top-level group {required!r}"
    # Winding now lives in WindingDesignerWidget, not the tree.
    assert "Winding" not in names


@pytest.mark.gui
def test_main_window_constructs() -> None:
    """Confirm the Qt window can be instantiated under offscreen Qt."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("AFPM_HEADLESS", "1")
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        pytest.skip("PySide6 not installed in this environment")

    app = QApplication.instance() or QApplication(sys.argv)
    from afpm_studio.ui.main_window import MainWindow

    win = MainWindow()
    try:
        assert win.windowTitle().startswith("AFPM-Studio")
        assert win.centralWidget() is not None
    finally:
        win.close()
        app.processEvents()
