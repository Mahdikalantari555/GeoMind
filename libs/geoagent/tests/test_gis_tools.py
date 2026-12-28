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
