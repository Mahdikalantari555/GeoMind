"""Targeted unit tests for Wave 2 fixes (RS-01, RS-04, RS-06, RS-07)."""

from __future__ import annotations

import numpy as np
import pytest
import xarray as xr

from data_engine.core.datacube import DataCube
from data_engine.energy_balance.manager import EnergyBalanceManager
from data_engine.preprocess.cloud_mask import CloudMasker
from data_engine.preprocess.resampling import Resampler
from data_engine.radiation.net_radiation import NetRadiation


class TestRS01NetRadiationSign:
    def test_compute_net_radiation_from_components_adds_rnl(self) -> None:
        nr = NetRadiation(clip_negative=False)
        r_ns = xr.DataArray(np.full((2, 2), 600.0))
        # longwave.py defines R_nl = R_l_down - R_l_up (negative in daytime)
        r_nl = xr.DataArray(np.full((2, 2), -100.0))

        r_n = nr.compute_net_radiation_from_components(r_ns, r_nl)
        np.testing.assert_allclose(r_n.values, 500.0)
        assert r_n.attrs["method"] == "R_ns + R_nl"

    def test_compute_net_radiation_from_cube_adds_rnl(self) -> None:
        cube = DataCube()
        cube.add("albedo", xr.DataArray(np.full((2, 2), 0.2)))
        cube.add("Rs_down", xr.DataArray(np.full((2, 2), 800.0)))
        cube.add("R_l_down", xr.DataArray(np.full((2, 2), 320.0)))
        cube.add("R_l_up", xr.DataArray(np.full((2, 2), 420.0)))

        nr = NetRadiation(clip_negative=False)
        r_n = nr.compute_net_radiation(cube)
        # R_ns = (1 - 0.2) * 800 = 640; R_nl = 320 - 420 = -100; R_n = 540
        np.testing.assert_allclose(r_n.values, 540.0)
        assert r_n.attrs["method"] == "R_ns + R_nl"


class TestRS04EnergyBalanceManager:
    def test_missing_required_bands_raises_value_error(self) -> None:
        cube = DataCube()
        manager = EnergyBalanceManager()
        with pytest.raises(ValueError, match="Missing required data in cube"):
            manager.calculate(cube)

    def test_converts_surface_pressure_hpa_to_pa(self, monkeypatch: pytest.MonkeyPatch) -> None:
        cube = DataCube()
        arr = np.full((2, 2), 1.0)
        cube.add("R_n", arr * 500.0)
        cube.add("lwir11", arr * 300.0)
        cube.add("temperature_2m", arr * 295.0)
        cube.add("wind_speed_10m", arr * 2.0)
        cube.add("z0m", arr * 0.05)
        cube.add("ndvi", arr * 0.5)
        cube.add("surface_pressure", arr * 1013.25)

        manager = EnergyBalanceManager()
        captured: dict[str, np.ndarray | None] = {}
        orig = manager.calculate_from_arrays

        def spy(**kwargs):
            captured["pressure_pa"] = kwargs.get("pressure_pa")
            return orig(**kwargs)

        monkeypatch.setattr(manager, "calculate_from_arrays", spy)
        manager.calculate(cube)
        assert captured["pressure_pa"] is not None
        np.testing.assert_allclose(captured["pressure_pa"], 101325.0)


class TestRS06CloudMask:
    def test_valid_from_qa_masks_fill_and_cirrus(self) -> None:
        qa = np.array(
            [
                0,  # clear
                1 << CloudMasker.QA_FILL_BIT,
                1 << CloudMasker.QA_CIRRUS_BIT,
                1 << CloudMasker.QA_DILATED_CLOUD_BIT,
                1 << CloudMasker.QA_CLOUD_BIT,
                1 << CloudMasker.QA_CLOUD_SHADOW_BIT,
            ],
            dtype=np.uint32,
        )
        valid = CloudMasker.valid_from_qa(qa)
        assert valid.tolist() == [True, False, False, False, False, False]

    def test_valid_from_qa_handles_float_nan(self) -> None:
        qa = np.array([0.0, np.nan, np.inf], dtype=np.float64)
        valid = CloudMasker.valid_from_qa(qa)
        assert valid.tolist() == [True, False, False]

    def test_detect_cloud_shadow_dilates_shadow_not_clear(self) -> None:
        nir = np.full((7, 7), 0.5, dtype=np.float32)
        nir[3, 3] = 0.05  # single dark shadow pixel
        cloud_mask = xr.DataArray(np.ones((7, 7), dtype=bool), dims=["y", "x"])
        nir_da = xr.DataArray(nir, dims=["y", "x"])

        masker = CloudMasker()
        shadow = masker.detect_cloud_shadow(nir_da, cloud_mask, sun_elevation=45.0, sun_azimuth=180.0)
        # Shadow pixel and its immediate 8-neighbors should be True; far corners False
        assert bool(shadow.values[3, 3]) is True
        assert bool(shadow.values[3, 4]) is True
        assert bool(shadow.values[0, 0]) is False


class TestRS07Resampling:
    def test_resample_dataarray_preserves_transform_d(self) -> None:
        transform = (30.0, 0.0, 1000.0, 0.5, -30.0, 2000.0)
        da = xr.DataArray(
            np.arange(16, dtype=np.float32).reshape(4, 4),
            dims=["y", "x"],
            attrs={"transform": transform},
        )
        resampler = Resampler()
        out = resampler._resample_dataarray(da, target_resolution=60, interpolation="bilinear")
        assert out.attrs["transform"][3] == pytest.approx(0.5)
        assert out.attrs["transform"][0] == pytest.approx(60.0)
        assert out.attrs["transform"][4] == pytest.approx(-60.0)

    def test_categorical_band_uses_nearest_resampling(self) -> None:
        transform = (30.0, 0.0, 0.0, 0.0, -30.0, 120.0)
        qa_vals = np.array(
            [
                [0, 0, 8, 8],
                [0, 0, 8, 8],
                [0, 0, 24, 24],
                [0, 0, 24, 24],
            ],
            dtype=np.float32,
        )
        cube = DataCube()
        cube.add("qa_pixel", xr.DataArray(qa_vals, dims=["y", "x"], attrs={"transform": transform}))
        resampler = Resampler()
        out_cube = resampler.to_resolution(cube, target_resolution=60, interpolation="bilinear")
        unique_vals = set(np.unique(out_cube.get("qa_pixel").values).tolist())
        assert unique_vals.issubset({0.0, 8.0, 24.0})
