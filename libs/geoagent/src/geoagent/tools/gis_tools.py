"""GIS tools: spectral indices, reclassify, polygonize, symbology, zonal stats.

All rasterio/geopandas/shapely/matplotlib imports are lazy (inside functions)
so the base install works without the ``rs`` extras. All tools are
deterministic and cacheable; file outputs are artifact-hashed by the registry.
"""

from __future__ import annotations

import csv
import json
import math
import os

# Headless-safe rendering: must precede any matplotlib import. Tools execute
# in registry worker threads; a GUI backend (Tk) would abort at teardown.
os.environ.setdefault("MPLBACKEND", "Agg")

from pathlib import Path
from typing import Any, cast

import numpy as np
from geospatial_core import (
    band_statistics,
    compute_spectral_index,
    polygonize_array,
    reclassify_array,
    zonal_statistics,
)
from geospatial_core import (
    evi as _geo_evi,
)
from geospatial_core import (
    ndvi as _geo_ndvi,
)
from geospatial_core import (
    ndwi as _geo_ndwi,
)
from geospatial_core import (
    savi as _geo_savi,
)

from geoagent.registry import (
    ArtifactRef,
    Registry,
    RunContext,
    ToolDefinition,
    ToolResult,
)

DEFAULT_BAND_MAP = {"blue": 2, "green": 3, "red": 4, "nir": 8}
NODATA_FLOAT = -9999.0
NODATA_INT = -9999


def _require(module: str, extra: str = "geoagent[rs]") -> Any:
    try:
        return __import__(module)
    except ImportError as exc:
        raise RuntimeError(f"'{module}' is required for this tool — install {extra}") from exc


def _ndvi(nir: np.ndarray, red: np.ndarray) -> np.ndarray:
    return cast(np.ndarray, _geo_ndvi(nir, red))


def _evi(nir: np.ndarray, red: np.ndarray, blue: np.ndarray) -> np.ndarray:
    return cast(np.ndarray, _geo_evi(nir, red, blue))


def _ndwi(green: np.ndarray, nir: np.ndarray) -> np.ndarray:
    return cast(np.ndarray, _geo_ndwi(green, nir))


def _savi(red: np.ndarray, nir: np.ndarray, light_coeff: float = 0.5) -> np.ndarray:
    return cast(np.ndarray, _geo_savi(red, nir, light_coeff=light_coeff))


def _compute_index(name: str, bands: dict[str, np.ndarray]) -> np.ndarray:
    return cast(np.ndarray, compute_spectral_index(name, bands))


def _stats(arr: np.ndarray) -> dict[str, float]:
    return cast(dict[str, float], band_statistics(arr))


def _resolve(ctx: RunContext, raw: str) -> Path:
    if not raw or "\x00" in raw or raw.startswith("~"):
        raise ValueError(f"path '{raw}' escapes workspace root")
    root = ctx.workspace_dir.resolve()
    candidate = Path(raw)
    joined = candidate if candidate.is_absolute() else ctx.workspace_dir / candidate
    try:
        resolved = joined.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"path '{raw}' cannot be resolved: {exc}") from exc
    if not resolved.is_relative_to(root):
        raise ValueError(f"path '{raw}' escapes workspace root")
    # Reject any symlink component inside the workspace that targets outside
    # the workspace root (including chains that traverse back via '..').
    rel_parts: tuple[str, ...] | None = None
    if not candidate.is_absolute():
        rel_parts = candidate.parts
    else:
        for base in (ctx.workspace_dir, root):
            try:
                rel_parts = candidate.relative_to(base).parts
                break
            except ValueError:
                continue
    if rel_parts is not None:
        cur = root
        for part in rel_parts:
            if part in ("", "."):
                continue
            cur = cur / part
            if cur.is_symlink():
                try:
                    target = cur.resolve(strict=False)
                except (OSError, RuntimeError) as exc:
                    raise ValueError(f"path '{raw}' cannot be resolved: {exc}") from exc
                if not target.is_relative_to(root):
                    raise ValueError(f"path '{raw}' escapes workspace root via symlink")
    return resolved


def register(registry: Registry) -> None:
    @registry.register(
        ToolDefinition(
            name="geo_compute_indices",
            description=(
                "Compute spectral indices (NDVI, EVI, NDWI, SAVI) from a multiband "
                "GeoTIFF; writes one float32 GeoTIFF per index plus summary stats. "
                "Default Sentinel-2 band map: blue=2 green=3 red=4 nir=8 (1-based)."
            ),
            params={
                "type": "object",
                "properties": {
                    "input_tif": {"type": "string"},
                    "indices": {
                        "type": "array",
                        "items": {"type": "string", "enum": ["NDVI", "EVI", "NDWI", "SAVI"]},
                        "minItems": 1,
                    },
                    "band_map": {
                        "type": "object",
                        "properties": {
                            name: {"type": "integer"} for name in ("blue", "green", "red", "nir")
                        },
                        "description": "1-based band indices per name",
                    },
                    "output_dir": {"type": "string"},
                },
                "required": ["input_tif", "indices"],
                "additionalProperties": False,
            },
            returns="per-index stats + output tif paths",
            timeout_s=300.0,
            cacheable=True,
        )
    )
    def geo_compute_indices(args: dict[str, Any], ctx: RunContext) -> ToolResult:
        rasterio = _require("rasterio")
        src_path = _resolve(ctx, args["input_tif"])
        band_map = {**DEFAULT_BAND_MAP, **(args.get("band_map") or {})}
        out_dir = _resolve(ctx, args.get("output_dir") or f"runs/indices/{src_path.stem}")
        out_dir.mkdir(parents=True, exist_ok=True)

        with rasterio.open(src_path) as src:
            profile = src.profile.copy()
            arrs: dict[str, np.ndarray] = {}
            for idx_name in args["indices"]:
                for b in _NEEDS[idx_name.upper()]:
                    if b not in arrs:
                        arrs[b] = src.read(band_map[b]).astype(np.float64)

        profile.update(count=1, dtype="float32", nodata=NODATA_FLOAT)
        artifacts: list[ArtifactRef] = []
        summary: dict[str, Any] = {}
        for idx_name in args["indices"]:
            upper = idx_name.upper()
            missing = [b for b in _NEEDS[upper] if b not in arrs]
            if missing:
                return ToolResult(status="validation_error", error=f"{upper} needs bands {missing}")
            result_arr = _compute_index(upper, arrs)
            result_arr = np.nan_to_num(result_arr, nan=NODATA_FLOAT)
            out_path = out_dir / f"{src_path.stem}_{upper.lower()}.tif"
            with rasterio.open(out_path, "w", **profile) as dst:
                dst.write(result_arr.astype("float32"), 1)
            clean = result_arr[result_arr != NODATA_FLOAT]
            summary[upper] = {"stats": _stats(clean), "tif": str(out_path)}
            artifacts.append(ArtifactRef(path=str(out_path)))
        return ToolResult(status="ok", value={"indices": summary}, artifacts=artifacts)

    @registry.register(
        ToolDefinition(
            name="geo_reclassify",
            description=(
                "Reclassify raster values into classes via rules [{min,max,out}] "
                "(min inclusive, max exclusive). Pixels outside all rules become nodata."
            ),
            params={
                "type": "object",
                "properties": {
                    "input_tif": {"type": "string"},
                    "rules": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "min": {"type": "number"},
                                "max": {"type": "number"},
                                "out": {"type": "integer"},
                            },
                            "required": ["min", "max", "out"],
                        },
                        "minItems": 1,
                    },
                    "output_tif": {"type": "string"},
                },
                "required": ["input_tif", "rules", "output_tif"],
                "additionalProperties": False,
            },
            returns="class histogram + output path",
            timeout_s=300.0,
            cacheable=True,
        )
    )
    def geo_reclassify(args: dict[str, Any], ctx: RunContext) -> ToolResult:
        rasterio = _require("rasterio")

        src_path = _resolve(ctx, args["input_tif"])
        out_path = _resolve(ctx, args["output_tif"])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with rasterio.open(src_path) as src:
            # Delegate all rule validation (min < max, non-colliding integer
            # classes, no overlaps) to the core implementation (L-068).
            try:
                out, histogram = reclassify_array(
                    src.read(1),
                    args["rules"],
                    nodata_in=src.nodata,
                    nodata_out=NODATA_INT,
                )
            except ValueError as exc:
                return ToolResult(status="validation_error", error=str(exc))
            profile = src.profile.copy()
            profile.update(count=1, dtype="int32", nodata=NODATA_INT)
            with rasterio.open(out_path, "w", **profile) as dst:
                dst.write(out, 1)
        return ToolResult(
            status="ok",
            value={"histogram": histogram, "nodata_pixels": int((out == NODATA_INT).sum())},
            artifacts=[ArtifactRef(path=str(out_path))],
        )

    @registry.register(
        ToolDefinition(
            name="geo_polygonize",
            description=(
                "Convert a classified raster to polygons (GeoJSON FeatureCollection). "
                "Optional simplify_tolerance in CRS units (requires shapely)."
            ),
            params={
                "type": "object",
                "properties": {
                    "input_tif": {"type": "string"},
                    "output_geojson": {"type": "string"},
                    "value_field": {"type": "string"},
                    "simplify_tolerance": {"type": "number"},
                },
                "required": ["input_tif", "output_geojson"],
                "additionalProperties": False,
            },
            returns="feature count + class areas summary",
            timeout_s=300.0,
            cacheable=True,
        )
    )
    def geo_polygonize(args: dict[str, Any], ctx: RunContext) -> ToolResult:
        rasterio = _require("rasterio")

        src_path = _resolve(ctx, args["input_tif"])
        out_path = _resolve(ctx, args["output_geojson"])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        value_field = args.get("value_field") or "class"
        tolerance = args.get("simplify_tolerance")

        with rasterio.open(src_path) as src:
            data = src.read(1)
            mask = data != (src.nodata if src.nodata is not None else NODATA_INT)
            # Core owns the CRS-aware area calculation (L-067); this tool only
            # adapts the field name and adds a per-class share.
            core_features = polygonize_array(
                data,
                src.transform,
                mask=mask,
                nodata=src.nodata,
                simplify_tolerance=tolerance,
                crs=src.crs,
            )
            epsg = src.crs.to_epsg() if src.crs else None
            projected = bool(core_features and "area_m2" in core_features[0]["properties"])
            area_field = "area_m2" if projected else "area_deg2"
            features = []
            class_area: dict[str, float] = {}
            for feature in core_features:
                props = feature["properties"]
                value = props.pop("class")
                area = float(props[area_field])
                props[value_field] = int(value)
                features.append(feature)
                key = str(int(value))
                class_area[key] = class_area.get(key, 0.0) + area
            # With no features, fall back to the CRS itself for the unit.
            if not core_features and src.crs is not None:
                projected = not src.crs.is_geographic

        fc = {
            "type": "FeatureCollection",
            "features": features,
            **({"crs": {"type": "name", "properties": {"name": f"EPSG:{epsg}"}}} if epsg else {}),
        }
        out_path.write_text(json.dumps(fc), encoding="utf-8")
        total = sum(class_area.values()) or 1.0
        share = {k: round(100.0 * v / total, 2) for k, v in class_area.items()}
        return ToolResult(
            status="ok",
            value={
                "feature_count": len(features),
                "area_unit": "m2" if projected else "deg2",
                "area_share_pct_by_class": share,
            },
            artifacts=[ArtifactRef(path=str(out_path))],
        )

    @registry.register(
        ToolDefinition(
            name="geo_zonal_stats",
            description=(
                "Per-polygon statistics of a raster: mean/min/max/std/count/nodata_share. "
                "Writes CSV; id_field names the polygon property used as row key."
            ),
            params={
                "type": "object",
                "properties": {
                    "raster_tif": {"type": "string"},
                    "polygons_geojson": {"type": "string"},
                    "id_field": {"type": "string"},
                    "out_csv": {"type": "string"},
                },
                "required": ["raster_tif", "polygons_geojson", "out_csv"],
                "additionalProperties": False,
            },
            returns="rows summary + worst-mean ids first",
            timeout_s=300.0,
            cacheable=True,
        )
    )
    def geo_zonal_stats(args: dict[str, Any], ctx: RunContext) -> ToolResult:
        rasterio = _require("rasterio")
        from rasterio.features import MergeAlg, rasterize
        from rasterio.features import bounds as geom_bounds
        from rasterio.windows import Window

        raster_path = _resolve(ctx, args["raster_tif"])
        poly_path = _resolve(ctx, args["polygons_geojson"])
        out_path = _resolve(ctx, args["out_csv"])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        id_field = args.get("id_field") or "farm_id"

        fc = json.loads(poly_path.read_text(encoding="utf-8"))
        features = fc.get("features", [])
        rows: list[dict[str, Any] | None] = [None] * len(features)

        with rasterio.open(raster_path) as src:
            nodata = src.nodata
            sentinel = float("nan") if nodata is None else nodata
            inv_transform = ~src.transform
            valid: list[tuple[int, Any, Any, tuple[int, int, int, int]]] = []
            for idx, feature in enumerate(features):
                props = feature.get("properties", {})
                row_id = props.get(id_field, f"poly_{idx}")
                try:
                    geom = feature["geometry"]
                    left, bottom, right, top = geom_bounds(geom)
                    corners = (
                        inv_transform @ (left, top),
                        inv_transform @ (right, top),
                        inv_transform @ (right, bottom),
                        inv_transform @ (left, bottom),
                    )
                    cols = [pt[0] for pt in corners]
                    rws = [pt[1] for pt in corners]
                    # Pad window bounds outward with floor/ceil (never round_offsets())
                    # so edge pixels whose centers lie inside a polygon are kept.
                    c0 = max(0, math.floor(min(cols)))
                    r0 = max(0, math.floor(min(rws)))
                    c1 = min(src.width, math.ceil(max(cols)))
                    r1 = min(src.height, math.ceil(max(rws)))
                except ValueError as exc:
                    rows[idx] = {id_field: row_id, "error": str(exc)[:120]}
                    continue
                if c1 <= c0 or r1 <= r0:
                    rows[idx] = {
                        id_field: row_id,
                        "error": "Input shapes do not overlap raster.",
                    }
                    continue
                valid.append((idx, row_id, geom, (c0, r0, c1, r1)))

            if valid:
                boxes = [b for *_, b in valid]
                u_c0 = min(b[0] for b in boxes)
                u_r0 = min(b[1] for b in boxes)
                u_c1 = max(b[2] for b in boxes)
                u_r1 = max(b[3] for b in boxes)
                union_area = (u_c1 - u_c0) * (u_r1 - u_r0)
                sum_area = sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes)

                if union_area > 4_000_000 and union_area > 4 * sum_area:
                    # Widely scattered tiny polygons on a huge raster: avoid
                    # allocating/reading a mostly empty union window.
                    for idx, row_id, geom, (c0, r0, c1, r1) in valid:
                        sub_win = Window(c0, r0, c1 - c0, r1 - r0)
                        sub_mask = rasterize(
                            [(geom, 1)],
                            out_shape=(r1 - r0, c1 - c0),
                            transform=src.window_transform(sub_win),
                            fill=0,
                            all_touched=False,
                            dtype=np.uint8,
                        ).astype(bool)
                        sub_raw = src.read(1, window=sub_win, masked=True).astype(np.float64)
                        vals = np.ma.filled(sub_raw, np.nan)[sub_mask]
                        st = zonal_statistics(vals, nodata=sentinel)
                        rows[idx] = _format_zonal_row(id_field, row_id, st)
                else:
                    u_win = Window(u_c0, u_r0, u_c1 - u_c0, u_r1 - u_r0)
                    u_transform = src.window_transform(u_win)
                    win_shape = (u_r1 - u_r0, u_c1 - u_c0)
                    if len(valid) <= 255:
                        label_dtype: Any = np.uint8
                    elif len(valid) <= 65535:
                        label_dtype = np.uint16
                    else:
                        label_dtype = np.int32
                    labels = rasterize(
                        [(geom, zid) for zid, (_, _, geom, _) in enumerate(valid, start=1)],
                        out_shape=win_shape,
                        transform=u_transform,
                        fill=0,
                        all_touched=False,
                        dtype=label_dtype,
                    )
                    raw = src.read(1, window=u_win, masked=True)
                    flat_labels = labels.ravel()
                    nz = np.flatnonzero(flat_labels)
                    if nz.size:
                        zone_ids = flat_labels[nz]
                        zone_vals = np.asarray(raw.data).ravel()[nz].astype(np.float64, copy=True)
                        mask = np.ma.getmask(raw)
                        if mask is not np.ma.nomask:
                            zone_vals[np.broadcast_to(mask, raw.shape).ravel()[nz]] = np.nan
                        order = np.argsort(zone_ids, kind="quicksort")
                        sorted_ids = zone_ids[order]
                        sorted_vals = zone_vals[order]
                        counts = np.bincount(sorted_ids, minlength=len(valid) + 1)
                    else:
                        sorted_vals = np.empty(0, dtype=np.float64)
                        counts = np.zeros(len(valid) + 1, dtype=np.int64)
                    offsets = np.zeros(len(counts) + 1, dtype=np.int64)
                    np.cumsum(counts, out=offsets[1:])

                    overlap_mask: np.ndarray | None = None
                    if _has_bbox_overlap(boxes):
                        ov = rasterize(
                            [(geom, 1) for _, _, geom, _ in valid],
                            out_shape=win_shape,
                            transform=u_transform,
                            fill=0,
                            all_touched=False,
                            merge_alg=MergeAlg.add,
                            dtype=np.int32,
                        )
                        if ov.max() > 1:
                            overlap_mask = ov > 1

                    for zid, (idx, row_id, geom, (c0, r0, c1, r1)) in enumerate(valid, start=1):
                        rl0, rl1 = r0 - u_r0, r1 - u_r0
                        cl0, cl1 = c0 - u_c0, c1 - u_c0
                        if overlap_mask is not None and overlap_mask[rl0:rl1, cl0:cl1].any():
                            sub_win = Window(c0, r0, c1 - c0, r1 - r0)
                            sub_mask = rasterize(
                                [(geom, 1)],
                                out_shape=(r1 - r0, c1 - c0),
                                transform=src.window_transform(sub_win),
                                fill=0,
                                all_touched=False,
                                dtype=np.uint8,
                            ).astype(bool)
                            sub_raw = raw[rl0:rl1, cl0:cl1].astype(np.float64)
                            vals = np.ma.filled(sub_raw, np.nan)[sub_mask]
                        else:
                            vals = sorted_vals[offsets[zid] : offsets[zid + 1]]
                        st = zonal_statistics(vals, nodata=sentinel)
                        rows[idx] = _format_zonal_row(id_field, row_id, st)

        final_rows = [r for r in rows if r is not None]
        fieldnames = sorted({k for r in final_rows for k in r})
        with open(out_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(final_rows)

        numeric = [
            r
            for r in final_rows
            if isinstance(r.get(id_field), (str, int))
            and isinstance(r.get("mean"), (int, float))
            and np.isfinite(r["mean"])
        ]
        worst = sorted(numeric, key=lambda r: r["mean"])[:5]
        return ToolResult(
            status="ok",
            value={
                "row_count": len(final_rows),
                "csv": str(out_path),
                "lowest_mean_first": [
                    {id_field: r[id_field], "mean": r["mean"]} for r in worst
                ],
            },
            artifacts=[ArtifactRef(path=str(out_path))],
        )

    @registry.register(
        ToolDefinition(
            name="geo_symbology",
            description=(
                "Render a classified choropleth PNG from GeoJSON. classification: "
                "{scheme: quantiles|equal_interval|manual, n_classes, breaks} over "
                "numeric `field`. Returns class-break table + feature counts."
            ),
            params={
                "type": "object",
                "properties": {
                    "input_geojson": {"type": "string"},
                    "field": {"type": "string"},
                    "classification": {
                        "type": "object",
                        "properties": {
                            "scheme": {
                                "type": "string",
                                "enum": ["quantiles", "equal_interval", "manual"],
                            },
                            "n_classes": {"type": "integer", "minimum": 2},
                            "breaks": {"type": "array", "items": {"type": "number"}},
                        },
                        "required": ["scheme"],
                    },
                    "palette": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "hex colors; default RdYlGn_r",
                    },
                    "out_png": {"type": "string"},
                },
                "required": ["input_geojson", "field", "classification", "out_png"],
                "additionalProperties": False,
            },
            returns="break table, count per class, png path",
            timeout_s=180.0,
            cacheable=True,
        )
    )
    def geo_symbology(args: dict[str, Any], ctx: RunContext) -> ToolResult:
        _require("matplotlib")
        os.environ.setdefault("MPLBACKEND", "Agg")
        import matplotlib.pyplot as plt
        from matplotlib.colors import to_rgba
        from matplotlib.patches import Patch

        fc = json.loads(_resolve(ctx, args["input_geojson"]).read_text(encoding="utf-8"))
        features = fc.get("features", [])
        field = args["field"]
        values = [f["properties"].get(field) for f in features]
        numeric = [float(v) for v in values if isinstance(v, (int, float))]
        if not numeric:
            return ToolResult(status="validation_error", error=f"no numeric values for field '{field}'")

        cls = args["classification"]
        scheme = cls["scheme"]
        if scheme == "manual":
            breaks = sorted(float(b) for b in cls.get("breaks") or [])
            if len(breaks) < 2:
                return ToolResult(status="validation_error", error="manual scheme needs >= 2 breaks")
            if len(set(breaks)) != len(breaks):
                return ToolResult(
                    status="validation_error", error="manual scheme breaks must be unique"
                )
            if breaks[0] >= min(numeric) or breaks[-1] < max(numeric):
                return ToolResult(
                    status="validation_error",
                    error=(
                        f"manual breaks must span the data range "
                        f"[{min(numeric):g}, {max(numeric):g}]"
                    ),
                )
        elif scheme == "quantiles":
            n = int(cls.get("n_classes") or 4)
            # A constant or near-constant field yields repeated quantiles, so
            # every class collapses to [v, v] and the legend shows four
            # identical ranges with counts 0,0,0,N.
            lo, hi = min(numeric), max(numeric)
            if lo == hi:
                return ToolResult(
                    status="validation_error",
                    error=(
                        f"field '{field}' is constant ({lo:g}); quantile classification "
                        "would produce empty classes — use manual breaks"
                    ),
                )
            qs = [float(q) for q in np.quantile(numeric, [i / n for i in range(1, n)])]
            # Collapse duplicate breaks but keep n classes by nudging edges.
            breaks = [lo]
            for q in qs:
                if q > breaks[-1]:
                    breaks.append(q)
            if hi > breaks[-1]:
                breaks.append(hi)
            if len(breaks) < 2:
                return ToolResult(
                    status="validation_error",
                    error=f"cannot build quantile breaks for '{field}' ({len(numeric)} values)",
                )
        else:
            n = int(cls.get("n_classes") or 4)
            lo, hi = min(numeric), max(numeric)
            breaks = list(np.linspace(lo, hi, n + 1))

        palette = args.get("palette") or ["#d73027", "#fc8d59", "#fee08b", "#d9ef8b", "#91cf60", "#1a9850"]
        colors = [palette[i % len(palette)] for i in range(len(breaks) - 1)]

        def class_index_for(v: Any) -> int | None:
            if not isinstance(v, (int, float)):
                return None
            for i in range(len(breaks) - 1):
                lo_i, hi_i = breaks[i], breaks[i + 1]
                if (lo_i <= v < hi_i) or (i == len(breaks) - 2 and v <= hi_i):
                    return i
            return None

        out_png = _resolve(ctx, args["out_png"])
        out_png.parent.mkdir(parents=True, exist_ok=True)
        fig, ax = plt.subplots(figsize=(8, 8))
        counts: dict[int, int] = {}
        for feature in features:
            idx = class_index_for(feature["properties"].get(field))
            if idx is None:
                continue
            geom = feature["geometry"]
            if geom["type"] == "Polygon":
                polygon_parts = [geom["coordinates"]]
            else:
                polygon_parts = geom["coordinates"]
            for rings in polygon_parts:
                exterior = rings[0]
                xs = [pt[0] for pt in exterior]
                ys = [pt[1] for pt in exterior]
                ax.fill(xs, ys, facecolor=to_rgba(colors[idx], 0.75), edgecolor="#333333", linewidth=0.4)
            counts[idx] = counts.get(idx, 0) + 1

        handles = [
            Patch(facecolor=colors[i], edgecolor="#333333",
                  label=f"[{breaks[i]:.3g}, {breaks[i+1]:.3g})" + ("]" if i == len(colors) - 1 else ")"))
            for i in range(len(colors))
        ]
        ax.legend(handles=handles, title=field, loc="lower left", fontsize=8)
        ax.set_aspect("equal")
        ax.set_title(field)
        fig.savefig(out_png, dpi=150, bbox_inches="tight")
        plt.close(fig)

        break_table = [
            {"class": i, "range": [breaks[i], breaks[i + 1]], "color": colors[i],
             "features": counts.get(i, 0)}
            for i in range(len(colors))
        ]
        return ToolResult(
            status="ok",
            value={"png": str(out_png), "classes": break_table},
            artifacts=[ArtifactRef(path=str(out_png))],
        )


def _format_zonal_row(
    id_field: str, row_id: Any, stats: dict[str, float | None]
) -> dict[str, Any]:
    return {
        id_field: row_id,
        **{k: (round(v, 4) if v is not None else None) for k, v in stats.items()},
    }


def _has_bbox_overlap(boxes: list[tuple[int, int, int, int]]) -> bool:
    ordered = sorted(boxes)
    for i, (_, r0_a, c1_a, r1_a) in enumerate(ordered):
        for c0_b, r0_b, _, r1_b in ordered[i + 1 :]:
            if c0_b >= c1_a:
                break
            if r0_b < r1_a and r1_b > r0_a:
                return True
    return False


_NEEDS: dict[str, tuple[str, ...]] = {
    "NDVI": ("nir", "red"),
    "EVI": ("nir", "red", "blue"),
    "NDWI": ("green", "nir"),
    "SAVI": ("red", "nir"),
}

