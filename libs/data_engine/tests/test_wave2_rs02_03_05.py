"""Targeted regression tests for remaining Wave 2 RS fixes (RS-02, RS-03, RS-05)."""

from __future__ import annotations

import numpy as np

from data_engine.energy_balance.sensible_heat_flux import (
    SensibleHeatFlux,
    SensibleHeatFluxConfig,
)


class TestRS03MoninObukhovStability:
    def test_stability_parameter_sign_and_bounds(self) -> None:
        shf = SensibleHeatFlux()
        rah = np.array([50.0, 50.0, 50.0])
        rho = np.full(3, 1.18)
        ta = np.full(3, 300.0)
        u_star = np.full(3, 0.25)

        # Daytime H > 0 -> unstable (z/L < 0); neutral H = 0 -> 0; stable H < 0 -> z/L > 0.
        z_l = shf.calculate_stability_parameter(
            np.array([200.0, 0.0, -100.0]), rah, rho, ta, z_measure=2.0, u_star=u_star
        )
        assert z_l[0] < 0.0
        assert z_l[1] == 0.0
        assert z_l[2] > 0.0

        # Exact dimensionless check for H = 200 W/m^2, u* = 0.25 m/s, z = 2.0 m.
        expected = -(0.41 * 9.81 * 2.0 * 200.0) / (1.18 * 1013.0 * 300.0 * 0.25**3)
        np.testing.assert_allclose(z_l[0], expected, rtol=1e-6)

        # Extreme values clamp to [-5, 5]; NaN stays NaN.
        extreme = shf.calculate_stability_parameter(
            np.array([1e6, -1e6, np.nan]), rah, rho, ta, z_measure=2.0, u_star=u_star
        )
        assert extreme[0] == -5.0
        assert extreme[1] == 5.0
        assert np.isnan(extreme[2])

    def test_stability_parameter_legacy_signature_without_u_star(self) -> None:
        shf = SensibleHeatFlux()
        z_l = shf.calculate_stability_parameter(
            np.array([200.0, -100.0]),
            np.array([50.0, 50.0]),
            np.array([1.18, 1.18]),
            np.array([300.0, 300.0]),
        )
        assert z_l[0] < 0.0
        assert z_l[1] > 0.0

    def test_psi_functions_paulson_unstable_and_stable(self) -> None:
        shf = SensibleHeatFlux()
        z_l = np.array([-0.5, 0.0, 0.5, np.nan])
        psi_m, psi_h = shf.calculate_psi_functions(z_l, z=2.0)

        # Paulson (1970) reference values for z/L = -0.5 (x = 9^0.25, y = 9^0.5 = 3).
        x = (1.0 - 16.0 * (-0.5)) ** 0.25
        y = (1.0 - 16.0 * (-0.5)) ** 0.5
        expected_psi_m = (
            2.0 * np.log((1.0 + x) / 2.0)
            + np.log((1.0 + x**2) / 2.0)
            - 2.0 * np.arctan(x)
            + np.pi / 2.0
        )
        expected_psi_h = 2.0 * np.log((1.0 + y) / 2.0)
        np.testing.assert_allclose(psi_m[0], expected_psi_m, rtol=1e-6)
        np.testing.assert_allclose(psi_h[0], expected_psi_h, rtol=1e-6)
        assert psi_m[0] > 0.0 and psi_h[0] > 0.0

        # Neutral = 0, stable = -5 * z/L, NaN preserved.
        assert psi_m[1] == 0.0 and psi_h[1] == 0.0
        np.testing.assert_allclose(psi_m[2], -2.5)
        np.testing.assert_allclose(psi_h[2], -2.5)
        assert np.isnan(psi_m[3]) and np.isnan(psi_h[3])

        # Independent of z parameter because z_L is already dimensionless.
        psi_m_10, psi_h_10 = shf.calculate_psi_functions(z_l[:1], z=10.0)
        np.testing.assert_allclose(psi_m_10[0], expected_psi_m, rtol=1e-6)
        np.testing.assert_allclose(psi_h_10[0], expected_psi_h, rtol=1e-6)

    def test_iterative_rah_decreases_unstable_increases_stable_and_handles_nan(self) -> None:
        shf = SensibleHeatFlux(SensibleHeatFluxConfig(use_stability_correction=True))
        z0m = np.full(3, 0.05)
        z0h = z0m * 0.1
        d = np.full(3, 0.3)
        u = np.full(3, 3.0)
        rho = np.full(3, 1.18)
        ta = np.full(3, 300.0)
        h = np.array([250.0, 0.0, -100.0])

        rah_neutral = shf.calculate_neutral_rah(z0m, z0h, d, u, 10.0, 2.0)
        rah_corr = shf.calculate_rah_iterative(z0m, z0h, d, u, h, rho, ta, 10.0, 2.0)

        assert rah_corr[0] < rah_neutral[0]  # unstable enhances turbulent transfer
        np.testing.assert_allclose(rah_corr[1], rah_neutral[1], rtol=1e-6)
        assert rah_corr[2] > rah_neutral[2]  # stable suppresses turbulent transfer

        # Extreme unstable psi must not flip log terms negative; NaN propagates cleanly.
        rah_ext = shf.calculate_rah_iterative(
            np.array([0.2, 0.05]),
            np.array([0.1, 0.005]),
            np.array([0.0, 0.3]),
            np.array([0.5, 3.0]),
            np.array([800.0, np.nan]),
            np.array([1.18, 1.18]),
            np.array([300.0, 300.0]),
            10.0,
            2.0,
        )
        assert np.isfinite(rah_ext[0]) and rah_ext[0] >= shf.config.min_rah
        assert np.isnan(rah_ext[1])
