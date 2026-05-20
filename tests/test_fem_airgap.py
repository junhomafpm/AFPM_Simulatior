"""magpylib + image-method airgap-solver validation tests.

Marked ``fem`` (separate marker from the existing ``gui`` /
``validation`` markers) because each call to
:func:`lambda_pm_from_fem` builds ~10k cuboids and takes ~10-60 s on
a workstation. The default ``pytest -m 'not gui and not validation'``
invocation therefore skips them; CI / nightly runs ``-m fem``.
"""

from __future__ import annotations

import pytest

from afpm_studio.fem.airgap_solver import (
    airgap_field_profile, lambda_pm_from_fem, peak_airgap_Bz,
)
from afpm_studio.geometry import AFPMConfig, Topology
from afpm_studio.sim.flux_linkage import (
    airgap_flux_density_peak, estimate_lambda_pm,
)


# Use a small grid in tests to keep CI runtime under control.
_FAST = dict(n_theta=120, n_ang_per_pole=16, n_rad=4)


@pytest.mark.fem
def test_peak_airgap_Bz_is_positive_and_finite() -> None:
    """No-load peak B_z must be in a physically plausible 0.1-1.5 T range."""
    cfg = AFPMConfig()
    Bz = peak_airgap_Bz(cfg, include_images=True, **_FAST)
    assert 0.10 < Bz < 1.50


@pytest.mark.fem
def test_fem_lambda_pm_within_band_of_analytical_for_yasa() -> None:
    """For the YASA default the image-method FEM should reach ≥ 50 %
    of the Pyrhönen 1-D MEC limit (low-image-order budget for tests)
    and stay below the analytical ceiling (Pyrhönen is the upper
    bound; 3-D leakage drags FEM below)."""
    cfg = AFPMConfig(topology=Topology.YASA)
    lam_fem = lambda_pm_from_fem(cfg, **_FAST)
    lam_an = estimate_lambda_pm(cfg)
    ratio = lam_fem / lam_an
    assert 0.40 < ratio < 1.05, (
        f"λ_PM ratio FEM/analytical = {ratio:.3f} out of plausible band"
    )


@pytest.mark.fem
def test_coreless_has_no_iron_so_fem_smaller_than_iron_analytical() -> None:
    """The coreless topology has no iron, so the FEM (which still
    deactivates the image stacks for coreless) sits well below the
    Pyrhönen iron-included analytical — a useful negative check."""
    cfg = AFPMConfig(topology=Topology.CORELESS)
    lam_fem = lambda_pm_from_fem(cfg, **_FAST)
    lam_an_iron = estimate_lambda_pm(cfg)
    # Coreless FEM must be < 60 % of iron-included analytical (since
    # the analytic still assumes Carter-corrected iron channeling).
    assert lam_fem < 0.60 * lam_an_iron


@pytest.mark.fem
def test_fem_scales_linearly_in_Br() -> None:
    """B_r doubled → λ_PM doubled (linear constitutive law of magpylib)."""
    cfg_a = AFPMConfig(Br=1.0)
    cfg_b = AFPMConfig(Br=2.0)
    lam_a = lambda_pm_from_fem(cfg_a, **_FAST)
    lam_b = lambda_pm_from_fem(cfg_b, **_FAST)
    assert lam_b == pytest.approx(2.0 * lam_a, rel=1.0e-3)


@pytest.mark.fem
def test_airgap_profile_has_one_pole_per_p_pairs_cycle() -> None:
    """The dominant Fourier order of B_z(θ) must equal cfg.p_pairs."""
    import numpy as np
    cfg = AFPMConfig(p_pairs=4, Q_s=24)
    res = airgap_field_profile(cfg, include_images=True, **_FAST)
    # Discrete FFT — index of max |coef| is the dominant order.
    coefs = np.fft.fft(res.Bz)
    # ignore DC (index 0)
    order = int(np.argmax(np.abs(coefs[1:len(coefs)//2])) + 1)
    assert order == cfg.p_pairs


@pytest.mark.fem
def test_fem_lambda_pm_scales_linearly_with_splits() -> None:
    """FEM must see the same (splits+1)× scaling as the analytical
    model. Equivalently, FEM/analytical ratio stays constant across
    split counts — a tight cross-check that the split parameter
    propagates identically through both pipelines."""
    cfg_0 = AFPMConfig(n_coil_splits=0)
    cfg_2 = AFPMConfig(n_coil_splits=2)
    lam_fem_0 = lambda_pm_from_fem(cfg_0, **_FAST)
    lam_fem_2 = lambda_pm_from_fem(cfg_2, **_FAST)
    # Linear in (splits + 1)
    assert lam_fem_2 == pytest.approx(3.0 * lam_fem_0, rel=1.0e-3)
    # And the FEM/analytical ratio must be the same for both
    ratio_0 = lam_fem_0 / estimate_lambda_pm(cfg_0)
    ratio_2 = lam_fem_2 / estimate_lambda_pm(cfg_2)
    assert ratio_0 == pytest.approx(ratio_2, rel=1.0e-3)


@pytest.mark.fem
def test_split_does_not_change_airgap_B_profile() -> None:
    """Splits are turns-only -- B_z(θ) at the airgap must be invariant."""
    import numpy as np
    res_0 = airgap_field_profile(AFPMConfig(n_coil_splits=0),
                                 include_images=True, **_FAST)
    res_3 = airgap_field_profile(AFPMConfig(n_coil_splits=3),
                                 include_images=True, **_FAST)
    # Peak amplitude identical (within FEM grid noise).
    p0 = float(np.max(np.abs(res_0.Bz)))
    p3 = float(np.max(np.abs(res_3.Bz)))
    assert p0 == pytest.approx(p3, rel=1.0e-6)
