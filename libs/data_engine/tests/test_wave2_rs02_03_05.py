"""Targeted regression tests for remaining Wave 2 RS fixes (RS-02, RS-03, RS-05)."""

from __future__ import annotations

import numpy as np
import pytest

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


class TestRS02CalibrationAndAnchors:
    def test_rank_cold_by_et_ratio_units_and_2d_indices(self) -> None:
        from data_engine.calibration.anchor_pixels import AnchorPixelSelector

        selector = AnchorPixelSelector(cluster_size=2)
        cold_candidates = np.zeros((4, 4), dtype=bool)
        # Deliberately place candidates in rows 2 and 3 so 2D row indices (2, 3)
        # differ from candidate-relative indices (0, 1, 2).
        cold_candidates[2, 1] = True  # LE = 200 W/m^2 -> 0.294 mm/hr
        cold_candidates[2, 3] = True  # LE = 367.5 W/m^2 -> 0.540 mm/hr (exact match)
        cold_candidates[3, 2] = True  # LE = 600 W/m^2 -> 0.882 mm/hr

        le = np.zeros((4, 4), dtype=np.float64)
        le[2, 1] = 200.0
        le[2, 3] = 367.5
        le[3, 2] = 600.0

        ranked = selector._rank_cold_by_et_ratio(cold_candidates, le, et0_inst=0.54)
        # Candidate-relative indices must be in [0, 2] and put (2, 3) (index 1) first.
        assert ranked.tolist() == [1, 0, 2]

    def test_select_converts_et0_inst_to_mm_per_hour(self, monkeypatch) -> None:
        import xarray as xr

        from data_engine.calibration.anchor_pixels import AnchorPixelSelector
        from data_engine.core.datacube import DataCube

        cube = DataCube()
        arr = np.full((2, 2), 1.0)
        cube.add("lwir11", xr.DataArray(arr * 300.0, dims=["y", "x"]))
        cube.add("et0_fao_evapotranspiration", xr.DataArray(arr * 5.0, dims=["y", "x"]))
        cube.add("shortwave_radiation", xr.DataArray(arr * 600.0, dims=["y", "x"]))
        cube.add("shortwave_radiation_sum", xr.DataArray(arr * 20.0, dims=["y", "x"]))

        selector = AnchorPixelSelector()
        captured: dict[str, float | None] = {}

        def fake_select(**kwargs):
            captured["et0_inst"] = kwargs.get("et0_inst")
            return object()

        monkeypatch.setattr(selector, "select_anchor_pixels", fake_select)
        selector.select(cube)

        # rs_daily_w = 20 * 1e6 / 86400 = 231.481 W/m^2
        # et0_day_equiv = 5.0 * (600 / 231.481) = 12.96 mm/day -> / 24 = 0.54 mm/hr
        assert captured["et0_inst"] is not None
        np.testing.assert_allclose(captured["et0_inst"], 0.54, rtol=1e-6)

    def test_select_anchor_pixels_with_rn_g_and_no_h_le(self) -> None:
        from data_engine.calibration.anchor_pixels import AnchorPixelSelector

        shape = (6, 6)
        ts = np.linspace(290.0, 320.0, 36).reshape(shape)
        ndvi = np.linspace(0.85, 0.05, 36).reshape(shape)
        albedo = np.linspace(0.10, 0.35, 36).reshape(shape)
        rn = np.full(shape, 500.0)
        g = np.full(shape, 50.0)

        result = AnchorPixelSelector(cluster_size=3).select_anchor_pixels(
            ts=ts, ndvi=ndvi, albedo=albedo, rn=rn, g=g
        )
        assert result.cold_cluster is not None
        assert result.hot_cluster is not None
        assert result.hot_cluster.ts_median > result.cold_cluster.ts_median

    def test_scene_prevalidation_without_roi_mask_or_qa_pixel(self) -> None:
        import xarray as xr

        from data_engine.calibration.dt_calibration import DTCalibration
        from data_engine.core.datacube import DataCube

        cal = DTCalibration.create()
        cube = DataCube()
        cube.add("ndvi", xr.DataArray(np.full((4, 4), 0.5), dims=["y", "x"]))
        cube.add("R_n", xr.DataArray(np.full((4, 4), 500.0), dims=["y", "x"]))
        cube.add("et0_fao_evapotranspiration", xr.DataArray(np.full((4, 4), 5.0), dims=["y", "x"]))
        cube.add("shortwave_radiation", xr.DataArray(np.full((4, 4), 600.0), dims=["y", "x"]))
        cube.add("shortwave_radiation_sum", xr.DataArray(np.full((4, 4), 20.0), dims=["y", "x"]))

        rejected, reason = cal._perform_scene_prevalidation(cube)
        assert rejected is False
        assert reason == ""

        # Reject when >70% of NDVI pixels are NaN.
        sparse = np.full((4, 4), np.nan)
        sparse[0, 0] = 0.5
        cube.add("ndvi", xr.DataArray(sparse, dims=["y", "x"]))
        rejected_sparse, reason_sparse = cal._perform_scene_prevalidation(cube)
        assert rejected_sparse is True
        assert "QA coverage too low" in reason_sparse


class TestRS05NoDataAndScaling:
    def test_landsat_reader_masks_nodata_after_scaling_and_resets_per_load(
        self, tmp_path
    ) -> None:
        import json

        import rasterio
        from rasterio.transform import from_origin

        from data_engine.io.landsat_reader import LandsatReader

        scene1 = tmp_path / "scene1"
        scene1.mkdir()
        for band, val, nodata in [("blue", 10000, 0), ("lwir11", 44178, 0)]:
            data = np.array([[val, 0], [val, val]], dtype=np.uint16)
            with rasterio.open(
                scene1 / f"{band}.tif",
                "w",
                driver="GTiff",
                height=2,
                width=2,
                count=1,
                dtype="uint16",
                crs="EPSG:32638",
                transform=from_origin(0, 60, 30, 30),
                nodata=nodata,
            ) as dst:
                dst.write(data, 1)
        (scene1 / "MTL.json").write_text(
            json.dumps(
                {
                    "item_id": "scene1",
                    "datetime": "2023-04-27",
                    "band_scaling": {
                        "blue": {"scale": 2.75e-5, "offset": -0.2},
                        "lwir11": {"scale": 0.00341802, "offset": 149.0},
                    },
                }
            )
        )

        reader = LandsatReader(band_mapping={"blue": "blue.tif", "lwir11": "lwir11.tif"})
        cube1 = reader.load(str(scene1))

        blue = cube1.get("blue")
        lwir = cube1.get("lwir11")
        assert blue is not None and lwir is not None
        # Pixel (0, 1) is DN=0 (nodata) -> must be NaN, never -0.2 or 149.0 K.
        assert np.isnan(blue.values[0, 1])
        assert np.isnan(lwir.values[0, 1])
        assert np.isnan(blue.attrs["nodata"]) and blue.attrs["source_nodata"] == 0
        np.testing.assert_allclose(blue.values[0, 0], 0.075, rtol=1e-5)
        np.testing.assert_allclose(lwir.values[0, 0], 44178 * 0.00341802 + 149.0, rtol=1e-5)

        # Second scene without band_scaling must NOT inherit scene1's scale/offset.
        scene2 = tmp_path / "scene2"
        scene2.mkdir()
        for band in ("blue", "lwir11"):
            with rasterio.open(
                scene2 / f"{band}.tif",
                "w",
                driver="GTiff",
                height=2,
                width=2,
                count=1,
                dtype="float32",
                crs="EPSG:32638",
                transform=from_origin(0, 60, 30, 30),
                nodata=-9999.0,
            ) as dst:
                dst.write(np.array([[0.25, -9999.0], [0.5, 0.75]], dtype=np.float32), 1)
        (scene2 / "MTL.json").write_text(json.dumps({"item_id": "scene2", "datetime": "2023-05-01"}))

        cube2 = reader.load(str(scene2))
        blue2 = cube2.get("blue")
        assert blue2 is not None
        np.testing.assert_allclose(blue2.values[0, 0], 0.25, rtol=1e-6)
        assert np.isnan(blue2.values[0, 1])

    def test_emissivity_pv_preserves_nan_ndvi(self) -> None:
        import xarray as xr

        from data_engine.core.datacube import DataCube
        from data_engine.surface.emissivity import EmissivityCalculator

        cube = DataCube()
        ndvi = xr.DataArray(np.array([[0.5, np.nan], [0.1, 0.8]]), dims=["y", "x"])
        cube.add("ndvi", ndvi)
        eps = EmissivityCalculator().compute_emissivity_pv(cube)
        assert np.isnan(eps.values[0, 1])
        assert np.isfinite(eps.values[0, 0])

    def test_roughness_ndvi_preserves_nan_and_dataarray(self) -> None:
        import xarray as xr

        from data_engine.core.datacube import DataCube
        from data_engine.surface.roughness import RoughnessCalculator

        cube = DataCube()
        ndvi = xr.DataArray(np.array([[-0.2, np.nan], [0.0, 0.5]]), dims=["y", "x"])
        cube.add("ndvi", ndvi)
        z0m = RoughnessCalculator(use_ndvi_method=True).compute_roughness_length(cube)
        assert isinstance(z0m, xr.DataArray)
        assert np.isnan(z0m.values[0, 1])
        assert np.isfinite(z0m.values[0, 0])
        assert np.isfinite(z0m.values[1, 1])

    def test_product_organizer_excludes_zero_nodata(self, tmp_path) -> None:
        import json

        import rasterio
        from rasterio.transform import from_origin

        from data_engine.output.product_organizer import ProductOrganizer

        tif = tmp_path / "product.tif"
        with rasterio.open(
            tif,
            "w",
            driver="GTiff",
            height=2,
            width=2,
            count=1,
            dtype="uint16",
            crs="EPSG:32638",
            transform=from_origin(0, 60, 30, 30),
            nodata=0,
        ) as dst:
            dst.write(np.array([[0, 10], [20, 30]], dtype=np.uint16), 1)

        organizer = ProductOrganizer(output_dir=str(tmp_path))
        organizer._create_product_metadata(tif, "test_type")
        meta = json.loads((tmp_path / "metadata" / "META_product.geojson").read_text())
        stats = meta["statistics"]
        assert stats["valid_pixels"] == 3
        np.testing.assert_allclose(stats["min"], 10.0)
        np.testing.assert_allclose(stats["mean"], 20.0)

    def test_write_multiband_geotiff_sets_nodata_tag(self, tmp_path) -> None:
        import rasterio
        from rasterio.transform import from_origin

        from data_engine.core.datacube import DataCube
        from data_engine.output.writer import write_multiband_geotiff

        cube = DataCube(crs="EPSG:32638", transform=from_origin(0, 60, 30, 30))
        out = tmp_path / "multi.tif"
        write_multiband_geotiff(
            str(out),
            {"ET_daily": np.array([[4.0, np.nan], [5.0, 6.0]], dtype=np.float32)},
            cube,
        )
        with rasterio.open(out) as src:
            assert src.nodata == -9999.0
            arr = src.read(1)
            assert arr[0, 1] == -9999.0
            assert arr[0, 0] == pytest.approx(4.0)
