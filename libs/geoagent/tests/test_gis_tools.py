"""GIS tools integration tests — synthetic raster/polygons, real rasterio."""

import json

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

pytest.importorskip("rasterio")

from geoagent.config import AgentSettings
from geoagent.registry import Registry, RunContext
from geoagent.store import Store
from geoagent.tools import gis_tools


@pytest.fixture()
def env(tmp_path):
    settings = AgentSettings(workspace=tmp_path / "ws")
    (tmp_path / "ws").mkdir(parents=True)
    store = Store(settings.workspace / "agent.db")
    registry = Registry()
    gis_tools.register(registry)
    ctx = RunContext(
        store=store,
        workspace_dir=settings.workspace,
        sandbox_roots=settings.resolve_sandbox_roots(),
        settings=settings,
    )
    return ctx, registry, tmp_path / "ws"


def make_tif(path, bands: dict[int, np.ndarray]):
    profile = {
        "driver": "GTiff",
        "height": bands[1].shape[0],
        "width": bands[1].shape[1],
        "count": len(bands),
        "dtype": "float32",
        "crs": "EPSG:4326",
        "transform": from_origin(48.3, 31.6, 0.01, 0.01),
        "nodata": -9999.0,
    }
    with rasterio.open(path, "w", **profile) as dst:
        for idx in sorted(bands):
            dst.write(bands[idx].astype("float32"), idx)


def test_compute_indices_reclassify_polygonize_chain(env):
    ctx, reg, ws = env
    rng = np.random.default_rng(42)
    tif = ws / "scene.tif"
    make_tif(
        tif,
        {1: rng.uniform(0, 2000, (32, 32)), 2: rng.uniform(0, 2000, (32, 32)),
         3: rng.uniform(0, 4000, (32, 32)), 4: rng.uniform(0, 8000, (32, 32))},
    )
    res = reg.call(
        "geo_compute_indices",
        {"input_tif": "scene.tif", "indices": ["NDVI", "NDWI"], "band_map": {"blue": 1, "green": 2, "red": 3, "nir": 4}},
        ctx,
    )
    assert res.status == "ok", res.error
    assert set(res.value["indices"]) == {"NDVI", "NDWI"}
    assert res.value["indices"]["NDVI"]["stats"]["count"] > 0

    rec = reg.call(
        "geo_reclassify",
        {
            "input_tif": str(res.value["indices"]["NDVI"]["tif"]),
            "rules": [
                {"min": -1, "max": 0.5, "out": 2},
                {"min": 0.5, "max": 1, "out": 0},
            ],
            "output_tif": "classes.tif",
        },
        ctx,
    )
    assert rec.status == "ok", rec.error
    assert set(rec.value["histogram"]) <= {"0", "2"}

    poly = reg.call(
        "geo_polygonize", {"input_tif": "classes.tif", "output_geojson": "classes.geojson"}, ctx
    )
    assert poly.status == "ok", poly.error
    assert poly.value["feature_count"] >= 1
    fc = json.loads((ws / "classes.geojson").read_text())
    assert fc["type"] == "FeatureCollection"
    assert all(f["properties"]["class"] in (0, 2) for f in fc["features"])


def test_reclassify_overlap_rejected(env):
    ctx, reg, ws = env
    tif = ws / "tiny.tif"
    make_tif(tif, {1: np.full((4, 4), 0.7)})
    res = reg.call(
        "geo_reclassify",
        {
            "input_tif": "tiny.tif",
            "rules": [{"min": 0, "max": 0.8, "out": 1}, {"min": 0.6, "max": 1, "out": 2}],
            "output_tif": "bad.tif",
        },
        ctx,
    )
    assert res.status == "validation_error"
    assert "overlap" in res.error.lower()


def test_zonal_stats(env):
    ctx, reg, ws = env
    rng = np.random.default_rng(7)
    tif = ws / "z.tif"
    make_tif(tif, {1: rng.uniform(0.2, 0.9, (16, 16))})
    fc = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"farm_id": "f1"},
             "geometry": {"type": "Polygon", "coordinates": [[[48.30, 31.59], [48.34, 31.59], [48.34, 31.55], [48.30, 31.55], [48.30, 31.59]]]}},
            {"type": "Feature", "properties": {"farm_id": "f2"},
             "geometry": {"type": "Polygon", "coordinates": [[[48.35, 31.60], [48.38, 31.60], [48.38, 31.57], [48.35, 31.57], [48.35, 31.60]]]}},
        ],
    }
    (ws / "farms.geojson").write_text(json.dumps(fc))
    res = reg.call(
        "geo_zonal_stats",
        {"raster_tif": "z.tif", "polygons_geojson": "farms.geojson", "id_field": "farm_id", "out_csv": "zones.csv"},
        ctx,
    )
    assert res.status == "ok", res.error
    assert res.value["row_count"] == 2
    assert (ws / "zones.csv").exists()


def test_symbology_png(env):
    ctx, reg, ws = env
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    fc = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"stress": v},
             "geometry": {"type": "Polygon",
                          "coordinates": [[[48.30 + 0.01 * i, 31.55], [48.33 + 0.01 * i, 31.55],
                                           [48.33 + 0.01 * i, 31.52], [48.30 + 0.01 * i, 31.52],
                                           [48.30 + 0.01 * i, 31.55]]]}}
            for i, v in enumerate([0.15, 0.45, 0.75])
        ],
    }
    (ws / "stress.geojson").write_text(json.dumps(fc))
    res = reg.call(
        "geo_symbology",
        {
            "input_geojson": "stress.geojson",
            "field": "stress",
            "classification": {"scheme": "quantiles", "n_classes": 3},
            "out_png": "stress.png",
        },
        ctx,
    )
    assert res.status == "ok", res.error
    assert len(res.value["classes"]) == 3
    assert sum(c["features"] for c in res.value["classes"]) == 3
    assert (ws / "stress.png").stat().st_size > 1000


def test_missing_dep_error_names_extra(tmp_path, monkeypatch):
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "rasterio":
            raise ImportError(name)
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)

    settings = AgentSettings(workspace=tmp_path / "ws4")
    (tmp_path / "ws4").mkdir(parents=True)
    store = Store(settings.workspace / "agent.db")
    registry = Registry()
    gis_tools.register(registry)
    ctx = RunContext(store=store, workspace_dir=settings.workspace,
                     sandbox_roots=[settings.workspace], settings=settings)
    res = registry.call("geo_reclassify", {
        "input_tif": "x.tif", "rules": [{"min": 0, "max": 1, "out": 1}], "output_tif": "y.tif"
    }, ctx)
    assert res.status == "failed"
    assert "geoagent[rs]" in res.error


def test_resolve_rejects_traversal_and_escaping_symlinks(env, tmp_path):
    ctx, _, ws = env
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret.tif"
    secret.write_bytes(b"secret")
    inside = ws / "inside.tif"
    inside.write_bytes(b"ok")

    # Valid relative, absolute-inside, and internal symlink resolve cleanly.
    assert gis_tools._resolve(ctx, "inside.tif") == inside.resolve()
    assert gis_tools._resolve(ctx, str(inside)) == inside.resolve()
    internal_link = ws / "internal_link.tif"
    internal_link.symlink_to(inside)
    assert gis_tools._resolve(ctx, "internal_link.tif") == inside.resolve()

    # Escaping relative, absolute, tilde, and NUL paths are rejected.
    for bad in ("../outside/secret.tif", "sub/../../outside/secret.tif", str(secret), "~/x.tif", "a\x00b"):
        with pytest.raises(ValueError):
            gis_tools._resolve(ctx, bad)

    # Symlink file and symlink directory pointing outside workspace are rejected.
    file_link = ws / "escape_file.tif"
    file_link.symlink_to(secret)
    dir_link = ws / "escape_dir"
    dir_link.symlink_to(outside)
    for bad in (
        "escape_file.tif",
        str(file_link),
        "escape_dir/secret.tif",
        "escape_dir/new_output.tif",
        f"escape_dir/../{ws.name}/inside.tif",
    ):
        with pytest.raises(ValueError):
            gis_tools._resolve(ctx, bad)


def test_zonal_stats_nodata_share_uses_interior_pixels_and_handles_empty(env):
    import csv

    from rasterio.mask import raster_geometry_mask

    ctx, reg, ws = env
    arr = np.arange(100, dtype="float32").reshape((10, 10))
    # Diamond polygon inside [0..10] x [0..10] in pixel coords (origin 48.3, 31.6, res 0.01).
    diamond = {
        "type": "Polygon",
        "coordinates": [[[48.35, 31.60], [48.40, 31.55], [48.35, 31.50], [48.30, 31.55], [48.35, 31.60]]],
    }
    # All-nodata polygon in top-left 2x2 block.
    all_nd = {
        "type": "Polygon",
        "coordinates": [[[48.30, 31.60], [48.32, 31.60], [48.32, 31.58], [48.30, 31.58], [48.30, 31.60]]],
    }
    arr[0:2, 0:2] = -9999.0
    # Put 2 nodata values (one sentinel, one NaN) strictly inside the diamond.
    arr[5, 5] = -9999.0
    arr[4, 5] = np.nan
    # Valid small polygon with lower mean than diamond so we test sorting.
    low_poly = {
        "type": "Polygon",
        "coordinates": [[[48.30, 31.52], [48.32, 31.52], [48.32, 31.50], [48.30, 31.50], [48.30, 31.52]]],
    }
    arr[8:10, 0:2] = 1.0
    # Disjoint polygon outside raster extent.
    disjoint = {
        "type": "Polygon",
        "coordinates": [[[50.0, 35.0], [50.1, 35.0], [50.1, 35.1], [50.0, 35.1], [50.0, 35.0]]],
    }
    tif = ws / "diag.tif"
    make_tif(tif, {1: arr})

    with rasterio.open(tif) as src:
        outside_mask, _, window = raster_geometry_mask(src, [diamond], crop=True)
        interior = ~outside_mask
        assert interior.sum() < outside_mask.size  # bbox strictly larger than diamond
        raw_vals = src.read(1, window=window).astype(np.float64)[interior]
        valid = raw_vals[np.isfinite(raw_vals) & (raw_vals != -9999.0)]
        expected_nd_share = round(float(interior.sum() - valid.size) / float(interior.sum()), 4)
        expected_mean = round(float(np.mean(valid)), 4)

    fc = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"farm_id": "diamond"}, "geometry": diamond},
            {"type": "Feature", "properties": {"farm_id": "all_nd"}, "geometry": all_nd},
            {"type": "Feature", "properties": {"farm_id": "low"}, "geometry": low_poly},
            {"type": "Feature", "properties": {"farm_id": "disjoint"}, "geometry": disjoint},
        ],
    }
    (ws / "polys.geojson").write_text(json.dumps(fc), encoding="utf-8")
    res = reg.call(
        "geo_zonal_stats",
        {"raster_tif": "diag.tif", "polygons_geojson": "polys.geojson", "out_csv": "out.csv"},
        ctx,
    )
    assert res.status == "ok", res.error
    assert res.value["row_count"] == 4
    # All-nodata and disjoint polygons must not appear in lowest_mean_first.
    assert [r["farm_id"] for r in res.value["lowest_mean_first"]] == ["low", "diamond"]
    rows = {r["farm_id"]: r for r in csv.DictReader((ws / "out.csv").open(encoding="utf-8"))}
    assert float(rows["diamond"]["nodata_share"]) == expected_nd_share
    assert float(rows["diamond"]["mean"]) == expected_mean
    assert float(rows["diamond"]["count"]) == float(valid.size)
    assert float(rows["all_nd"]["count"]) == 0.0
    assert float(rows["all_nd"]["nodata_share"]) == 1.0
    assert rows["all_nd"]["mean"] == ""
    assert rows["disjoint"]["error"]


def test_zonal_stats_overlapping_nested_sliver_and_half_pixel_edges(env):
    import csv

    from rasterio.mask import raster_geometry_mask

    ctx, reg, ws = env
    arr = np.arange(100, dtype="float32").reshape((10, 10))
    arr[2, 2] = -9999.0
    tif = ws / "overlap.tif"
    make_tif(tif, {1: arr})

    # Outer covers [0..6) x [0..6); nested sits fully inside outer [2..4) x [2..4);
    # half_px starts at 0.45 px inside col 6 / row 6 so round_offsets() would drop col 6 / row 6
    # or shift the window; sliver sits strictly between pixel centers.
    outer = {
        "type": "Polygon",
        "coordinates": [[[48.30, 31.60], [48.36, 31.60], [48.36, 31.54], [48.30, 31.54], [48.30, 31.60]]],
    }
    nested = {
        "type": "Polygon",
        "coordinates": [[[48.32, 31.58], [48.34, 31.58], [48.34, 31.56], [48.32, 31.56], [48.32, 31.58]]],
    }
    half_px = {
        "type": "Polygon",
        "coordinates": [[[48.364, 31.536], [48.386, 31.536], [48.386, 31.514], [48.364, 31.514], [48.364, 31.536]]],
    }
    sliver = {
        "type": "Polygon",
        "coordinates": [[[48.391, 31.599], [48.393, 31.599], [48.393, 31.597], [48.391, 31.597], [48.391, 31.599]]],
    }
    fc = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"farm_id": "outer"}, "geometry": outer},
            {"type": "Feature", "properties": {"farm_id": "nested"}, "geometry": nested},
            {"type": "Feature", "properties": {"farm_id": "half_px"}, "geometry": half_px},
            {"type": "Feature", "properties": {"farm_id": "sliver"}, "geometry": sliver},
        ],
    }
    (ws / "ov.geojson").write_text(json.dumps(fc), encoding="utf-8")

    # Compute exact reference per polygon using raster_geometry_mask.
    expected = {}
    with rasterio.open(tif) as src:
        for feat in fc["features"]:
            outside, _, win = raster_geometry_mask(src, [feat["geometry"]], crop=True)
            data = np.ma.filled(src.read(1, window=win, masked=True).astype(np.float64), np.nan)
            vals = data[~outside]
            valid = vals[np.isfinite(vals) & (vals != -9999.0)]
            if valid.size:
                expected[feat["properties"]["farm_id"]] = {
                    "count": float(valid.size),
                    "min": round(float(np.min(valid)), 4),
                    "max": round(float(np.max(valid)), 4),
                    "mean": round(float(np.mean(valid)), 4),
                    "std": round(float(np.std(valid)), 4),
                    "p05": round(float(np.percentile(valid, 5)), 4),
                    "p95": round(float(np.percentile(valid, 95)), 4),
                    "nodata_share": round(float(vals.size - valid.size) / float(vals.size), 4),
                }
            else:
                expected[feat["properties"]["farm_id"]] = {
                    "count": 0.0,
                    "nodata_share": 1.0 if vals.size else 0.0,
                }

    res = reg.call(
        "geo_zonal_stats",
        {"raster_tif": "overlap.tif", "polygons_geojson": "ov.geojson", "out_csv": "ov.csv"},
        ctx,
    )
    assert res.status == "ok", res.error
    rows = {r["farm_id"]: r for r in csv.DictReader((ws / "ov.csv").open(encoding="utf-8"))}
    for fid, exp in expected.items():
        for key, val in exp.items():
            assert float(rows[fid][key]) == val, f"{fid}.{key}: {rows[fid][key]} != {val}"


def test_zonal_stats_empty_features_and_nodata_none(env):
    import csv

    ctx, reg, ws = env
    tif = ws / "no_nd.tif"
    profile = {
        "driver": "GTiff",
        "height": 6,
        "width": 6,
        "count": 1,
        "dtype": "float32",
        "crs": "EPSG:4326",
        "transform": from_origin(48.3, 31.6, 0.01, 0.01),
        "nodata": None,
    }
    arr = np.full((6, 6), 5.0, dtype="float32")
    arr[1, 1] = np.nan
    with rasterio.open(tif, "w", **profile) as dst:
        dst.write(arr, 1)

    (ws / "empty.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": []}), encoding="utf-8"
    )
    res_empty = reg.call(
        "geo_zonal_stats",
        {"raster_tif": "no_nd.tif", "polygons_geojson": "empty.geojson", "out_csv": "empty.csv"},
        ctx,
    )
    assert res_empty.status == "ok", res_empty.error
    assert res_empty.value["row_count"] == 0
    assert res_empty.value["lowest_mean_first"] == []

    fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"farm_id": "p1"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[48.30, 31.60], [48.32, 31.60], [48.32, 31.58], [48.30, 31.58], [48.30, 31.60]]],
                },
            }
        ],
    }
    (ws / "p1.geojson").write_text(json.dumps(fc), encoding="utf-8")
    res_p1 = reg.call(
        "geo_zonal_stats",
        {"raster_tif": "no_nd.tif", "polygons_geojson": "p1.geojson", "out_csv": "p1.csv"},
        ctx,
    )
    assert res_p1.status == "ok", res_p1.error
    row = next(csv.DictReader((ws / "p1.csv").open(encoding="utf-8")))
    assert float(row["count"]) == 3.0
    assert float(row["nodata_share"]) == 0.25
    assert float(row["mean"]) == 5.0


def test_zonal_stats_sparse_wide_raster_fallback(env):
    import csv

    ctx, reg, ws = env
    tif = ws / "sparse.tif"
    profile = {
        "driver": "GTiff",
        "height": 2200,
        "width": 2200,
        "count": 1,
        "dtype": "float32",
        "crs": "EPSG:4326",
        "transform": from_origin(0.0, 22.0, 0.01, 0.01),
        "nodata": -9999.0,
        "tiled": True,
        "compress": "deflate",
    }
    arr = np.full((2200, 2200), 2.0, dtype="float32")
    arr[0:2, 0:2] = 10.0
    arr[2198:2200, 2198:2200] = 20.0
    with rasterio.open(tif, "w", **profile) as dst:
        dst.write(arr, 1)

    fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"farm_id": "nw"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[0.0, 22.0], [0.02, 22.0], [0.02, 21.98], [0.0, 21.98], [0.0, 22.0]]],
                },
            },
            {
                "type": "Feature",
                "properties": {"farm_id": "se"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[21.98, 0.02], [22.0, 0.02], [22.0, 0.0], [21.98, 0.0], [21.98, 0.02]]],
                },
            },
        ],
    }
    (ws / "sparse.geojson").write_text(json.dumps(fc), encoding="utf-8")
    res = reg.call(
        "geo_zonal_stats",
        {"raster_tif": "sparse.tif", "polygons_geojson": "sparse.geojson", "out_csv": "sparse.csv"},
        ctx,
    )
    assert res.status == "ok", res.error
    rows = {r["farm_id"]: r for r in csv.DictReader((ws / "sparse.csv").open(encoding="utf-8"))}
    assert float(rows["nw"]["mean"]) == 10.0
    assert float(rows["se"]["mean"]) == 20.0
    assert float(rows["nw"]["count"]) == 4.0
    assert float(rows["se"]["count"]) == 4.0
