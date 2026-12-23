"""Farms registry + stress report endpoints (M6 Geo)."""

from __future__ import annotations

import csv
import json
import logging
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query
from fastapi.concurrency import run_in_threadpool
from geodomain import STRESS_SEVERITY_TAXONOMY
from pydantic import BaseModel

from ...errors import GeoFrontError
from ...jobs import get_job_manager
from ...services.agent import get_agent_service
from ...state import get_state

router = APIRouter(prefix="/agent/farms", tags=["agent"])
log = logging.getLogger("geofront.agent.farms")

# ── helpers ──────────────────────────────────────────────────────────────────

CLASS_LABELS = {
    lbl.class_id: lbl.display_name.lower() for lbl in STRESS_SEVERITY_TAXONOMY.labels
}

# farm_id is used to select a report directory name. Reject traversal and
# separators rather than relying on string equality with a discovered slug.
_FARM_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,127}$")


def _safe_farm_slug(farm_id: str) -> str:
    fid = farm_id.strip()
    if not _FARM_ID_RE.fullmatch(fid) or ".." in fid:
        raise GeoFrontError(
            code="invalid_farm_id",
            message="Farm id must be a safe slug (letters, digits, space, '.', '_', '-').",
            status_code=422,
        )
    return fid


def _workspace_roots() -> list[Path]:
    roots: list[Path] = []
    state = get_state()
    if state.workspace_path is not None:
        roots.append(Path(state.workspace_path))
    try:
        svc = get_agent_service()
        if svc.is_initialized:
            # Same policy as /agent/maps: do not add the parent directory,
            # which would expose sibling workspaces and logs.
            roots.append(Path(svc.settings.workspace))
    except Exception as exc:  # noqa: BLE001
        log.debug("workspace roots lookup failed: %s", exc)
    # dedupe preserving order
    seen: set[str] = set()
    uniq: list[Path] = []
    for r in roots:
        s = str(r.resolve()) if r.exists() else str(r)
        if s not in seen:
            seen.add(s)
            uniq.append(r)
    return uniq


def _extract_farm_id(props: dict[str, Any]) -> str | None:
    for key in ("farm_id", "id", "FID", "farmId", "fid", "ID"):
        val = props.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return None


def _find_farms_geojson() -> tuple[Path | None, list[dict[str, Any]]]:
    candidates: list[Path] = []
    for root in _workspace_roots():
        if not root.exists():
            continue
        # common names first
        for pat in ("farms.geojson", "**/farms.geojson", "**/*farm*.geojson", "**/*.geojson"):
            candidates.extend(sorted(root.glob(pat)))
    # prefer shortest path with farm_id or alias features
    best: tuple[Path, list[dict[str, Any]]] | None = None
    for cand in candidates:
        if not cand.is_file():
            continue
        try:
            fc = json.loads(cand.read_text(encoding="utf-8"))
            feats = fc.get("features", []) if isinstance(fc, dict) else []
            valid_feats: list[dict[str, Any]] = []
            for f in feats:
                props = f.get("properties") or {}
                fid = _extract_farm_id(props)
                if fid is not None:
                    props["farm_id"] = fid
                    f["properties"] = props
                    valid_feats.append(f)
            if valid_feats:
                # prefer farm-named files
                score = 0 if "farm" in cand.name.lower() else 1
                if best is None or score < 0:
                    best = (cand, valid_feats)
                    if score == 0 and len(valid_feats) > 0:
                        return cand, valid_feats
        except Exception as exc:  # noqa: BLE001
            log.debug("skipping farms geojson %s: %s", cand, exc)
            continue
    if best is not None:
        return best

    # Search database-stored vector layers
    state = get_state()
    if state.is_open:
        try:
            ws = state.require_workspace()
            for asset in ws.list_assets():
                title = getattr(asset, "title", "") or ""
                mime = getattr(asset, "mime_type", "") or ""
                modality = getattr(asset, "modality", "") or ""
                if (
                    "farm" in title.lower()
                    or title.endswith(".geojson")
                    or "geojson" in mime
                    or modality == "vector"
                ):
                    rev_id = getattr(asset, "current_revision_id", None)
                    if rev_id:
                        rev = ws._revision_by_id(rev_id)
                        if rev and rev.hash:
                            raw = ws.objects.get(rev.hash)
                            if raw:
                                fc = json.loads(raw.decode("utf-8", errors="ignore"))
                                feats = fc.get("features", []) if isinstance(fc, dict) else []
                                valid_feats = []
                                for f in feats:
                                    props = f.get("properties") or {}
                                    fid = _extract_farm_id(props)
                                    if fid is not None:
                                        props["farm_id"] = fid
                                        f["properties"] = props
                                        valid_feats.append(f)
                                if valid_feats:
                                    return Path(title or "db_vector_layer.geojson"), valid_feats
        except Exception as exc:  # noqa: BLE001
            log.debug("database vector layer search error: %s", exc)

    return None, []


def _feature_bbox(geom: dict[str, Any]) -> list[float] | None:
    xs: list[float] = []
    ys: list[float] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            if node and isinstance(node[0], (int, float)):
                try:
                    xs.append(float(node[0]))
                    ys.append(float(node[1]))
                except Exception as exc:  # noqa: BLE001
                    log.debug("bbox coord parse failed: %s", exc)
            else:
                for part in node:
                    walk(part)

    try:
        walk(geom)
        if xs and ys:
            return [min(xs), min(ys), max(xs), max(ys)]
    except Exception as exc:  # noqa: BLE001
        log.debug("bbox walk failed: %s", exc)
    return None


def _report_dirs() -> list[Path]:
    dirs: list[Path] = []
    for root in _workspace_roots():
        for pat in ("runs/reports/*", "geoagent/runs/reports/*", "runs/reports/**/*"):
            for p in root.glob(pat):
                if p.is_dir() and ((p / "stats.csv").exists() or (p / "report.md").exists()):
                    dirs.append(p)
        # also direct run reports under agent workspace
        agent_rep = root / "runs" / "reports"
        if agent_rep.is_dir():
            for sub in agent_rep.iterdir():
                if (
                    sub.is_dir()
                    and sub not in dirs
                    and ((sub / "stats.csv").exists() or (sub / "report.md").exists())
                ):
                    dirs.append(sub)
    # dedupe
    uniq: dict[str, Path] = {}
    for d in dirs:
        uniq[str(d.resolve())] = d
    return sorted(uniq.values())


def _parse_stats(stats_path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        with open(stats_path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                # normalize
                norm: dict[str, Any] = dict(r)
                # coerce numeric
                for k in ("mean_ndvi", "mean", "mean_evi", "stress_class"):
                    if k in norm and norm[k] not in (None, ""):
                        try:
                            norm[k] = float(norm[k]) if "mean" in k else int(float(norm[k]))
                        except Exception as exc:  # noqa: BLE001
                            log.debug("stat coerce failed for %s: %s", k, exc)
                # ensure stress_label
                sc = norm.get("stress_class")
                if sc is not None:
                    try:
                        norm["stress_label"] = CLASS_LABELS.get(int(sc), "?")
                    except Exception as exc:  # noqa: BLE001
                        log.debug("stress label parse failed: %s", exc)
                        norm["stress_label"] = "?"
                rows.append(norm)
    except Exception as exc:  # noqa: BLE001
        log.debug("stats parse failed for %s: %s", stats_path, exc)
    return rows


def _resolve_report_dir(farm_id: str) -> Path | None:
    # exact slug match first
    slug = _safe_farm_slug(farm_id)
    for d in _report_dirs():
        if d.name == slug or d.name == farm_id:
            return d
        # also check stats.csv farm_id inside?
    # fallback: any report whose stats.csv contains farm_id column
    # not doing exhaustive; return None
    return None


# ── models ───────────────────────────────────────────────────────────────────


class FarmReportRequest(BaseModel):
    farms_path: str | None = None
    raster_glob: str | None = None
    raster_paths: list[str] | None = None
    indices: list[str] | None = None
    out_dir: str | None = None


# ── routes ───────────────────────────────────────────────────────────────────


@router.get("")
async def list_farms() -> dict[str, object]:
    state = get_state()
    if not state.is_open:
        raise GeoFrontError(
            code="workspace_not_open", message="No workspace is open.", status_code=409
        )

    farms_path, features = await run_in_threadpool(_find_farms_geojson)
    reports = await run_in_threadpool(_report_dirs)

    # map report dir name -> path
    report_index: dict[str, str] = {p.name: str(p) for p in reports}

    farms: list[dict[str, Any]] = []
    for f in features:
        props = f.get("properties") or {}
        fid = str(props.get("farm_id", ""))
        if not fid:
            continue
        slug = fid.replace("/", "_")
        farms.append(
            {
                "farm_id": fid,
                "properties": props,
                "bbox": _feature_bbox(f.get("geometry") or {}),
                "has_report": slug in report_index or fid in report_index,
                "report_dir": report_index.get(slug) or report_index.get(fid),
            }
        )

    return {
        "farms": farms,
        "count": len(farms),
        "source": str(farms_path) if farms_path else None,
        "reports": [{"dir": str(p), "name": p.name} for p in reports],
    }


@router.get("/{farm_id}")
async def get_farm(farm_id: str) -> dict[str, object]:
    slug = _safe_farm_slug(farm_id)
    state = get_state()
    if not state.is_open:
        raise GeoFrontError(
            code="workspace_not_open", message="No workspace is open.", status_code=409
        )

    _, features = await run_in_threadpool(_find_farms_geojson)
    match = next(
        (f for f in features if str((f.get("properties") or {}).get("farm_id")) == farm_id), None
    )
    if match is None:
        # fuzzy
        match = next(
            (
                f
                for f in features
                if farm_id.lower() in str((f.get("properties") or {}).get("farm_id", "")).lower()
            ),
            None,
        )
    if match is None:
        raise GeoFrontError(
            code="farm_not_found", message=f"Farm not found: {farm_id}", status_code=404
        )

    rdir = await run_in_threadpool(_resolve_report_dir, farm_id)
    if rdir is None:
        for p in await run_in_threadpool(_report_dirs):
            if p.name == slug:
                rdir = p
                break

    report_summary: dict[str, Any] | None = None
    if rdir is not None:
        stats = await run_in_threadpool(_parse_stats, rdir / "stats.csv")
        report_md = None
        md_path = rdir / "report.md"
        if md_path.exists():
            try:
                report_md = (await run_in_threadpool(md_path.read_text, encoding="utf-8"))[:20000]
            except Exception as exc:  # noqa: BLE001
                log.debug("report.md read failed: %s", exc)
                report_md = None
        map_png = rdir / "map.png"
        report_summary = {
            "dir": str(rdir),
            "has_report_md": (rdir / "report.md").exists(),
            "has_stats_csv": (rdir / "stats.csv").exists(),
            "has_map_png": map_png.exists(),
            "map_png": str(map_png) if map_png.exists() else None,
            "stats": stats,
            "report_md": report_md,
        }

    return {
        "farm": {
            "farm_id": farm_id,
            "properties": match.get("properties") or {},
            "geometry": match.get("geometry"),
            "bbox": _feature_bbox(match.get("geometry") or {}),
        },
        "report": report_summary,
    }


@router.get("/{farm_id}/report")
def get_farm_report(farm_id: str) -> dict[str, object]:
    slug = _safe_farm_slug(farm_id)
    state = get_state()
    if not state.is_open:
        raise GeoFrontError(
            code="workspace_not_open", message="No workspace is open.", status_code=409
        )

    candidates = [p for p in _report_dirs() if p.name == slug or p.name == farm_id]
    # also resolve via helper
    if not candidates:
        rdir = _resolve_report_dir(farm_id)
        if rdir is not None:
            candidates = [rdir]

    if not candidates:
        raise GeoFrontError(
            code="report_not_found", message=f"No report for farm {farm_id}", status_code=404
        )

    rdir = candidates[0]
    stats = _parse_stats(rdir / "stats.csv")
    report_md = ""
    md_path = rdir / "report.md"
    if md_path.exists():
        try:
            report_md = md_path.read_text(encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            log.debug("report.md read failed: %s", exc)
            report_md = ""
    # sources embedded in report.md — extract [S#] lines if present
    sources: list[dict[str, Any]] = []
    # also try to read structured sources if stats.csv sidecar not available; report.md lines
    # For now return raw md + parsed stats + map refs
    map_png = rdir / "map.png"
    zonal_csvs = sorted(rdir.glob("zonal_*.csv"))
    files = []
    for p in sorted(rdir.glob("*")):
        if p.is_file():
            files.append(
                {"path": str(p.relative_to(rdir)), "full": str(p), "size": p.stat().st_size}
            )

    # worst date / trend
    trend: dict[str, Any] | None = None
    if stats:
        # find mean key
        mean_key = next((k for k in stats[0] if k.startswith("mean_")), None)
        if mean_key:
            vals = [r.get(mean_key) for r in stats if isinstance(r.get(mean_key), (int, float))]
            if vals:
                worst = min(stats, key=lambda r: float(r.get(mean_key) or 0.0))
                trend = {
                    "first": stats[0].get(mean_key),
                    "last": stats[-1].get(mean_key),
                    "worst_date": worst.get("date"),
                    "worst_mean": worst.get(mean_key),
                    "worst_label": worst.get("stress_label"),
                    "count": len(stats),
                }

    return {
        "farm_id": farm_id,
        "dir": str(rdir),
        "report_md": report_md,
        "stats": stats,
        "map_png": str(map_png) if map_png.exists() else None,
        "zonal_csvs": [str(p) for p in zonal_csvs],
        "files": files,
        "trend": trend,
        "sources": sources,
    }


def _confine_farm_path(raw_path: str, label: str) -> str:
    """Ensure a user-supplied path stays inside an active workspace root."""
    roots = [r.resolve() for r in _workspace_roots()]
    if not roots:
        raise GeoFrontError(
            code="workspace_not_open", message="No workspace is open.", status_code=409
        )
    p = Path(raw_path).expanduser()
    if p.is_absolute():
        cand = p.resolve()
        if any(cand.is_relative_to(r) for r in roots):
            return str(cand)
    else:
        for r in roots:
            cand = (r / p).resolve()
            if cand.is_relative_to(r):
                return str(cand)
    raise GeoFrontError(
        code="path_outside_sandbox",
        message=f"{label} must stay inside the active workspace.",
        status_code=403,
    )


@router.post("/{farm_id}/report")
async def create_farm_report(farm_id: str, body: FarmReportRequest) -> dict[str, object]:
    _safe_farm_slug(farm_id)
    state = get_state()
    if not state.is_open:
        raise GeoFrontError(
            code="workspace_not_open", message="No workspace is open.", status_code=409
        )

    # validate farm exists loosely
    _, features = await run_in_threadpool(_find_farms_geojson)
    if not any(str((f.get("properties") or {}).get("farm_id")) == farm_id for f in features):
        # allow creation even if not in registry? Return 404 to be explicit
        raise GeoFrontError(
            code="farm_not_found", message=f"Farm not found: {farm_id}", status_code=404
        )

    farms_path = body.farms_path
    if not farms_path:
        # reuse discovered source
        src, _ = await run_in_threadpool(_find_farms_geojson)
        farms_path = str(src) if src else "farms.geojson"
    else:
        farms_path = _confine_farm_path(farms_path, "farms_path")
    raster_paths = (
        [_confine_farm_path(rp, "raster_paths") for rp in body.raster_paths]
        if body.raster_paths
        else None
    )
    out_dir = _confine_farm_path(body.out_dir, "out_dir") if body.out_dir else None
    raster_glob = body.raster_glob or "rasters/*.tif"
    indices = body.indices or ["NDVI"]

    service = get_agent_service()
    if not service.is_initialized:
        raise GeoFrontError(
            code="agent_not_ready", message="Agent not initialized", status_code=409
        )

    import time

    from geoagent.registry import RunContext

    def _run() -> dict[str, Any]:
        registry = service.registry
        tool_def = registry.get("geo_farm_report")
        if tool_def is None:
            raise RuntimeError("geo_farm_report tool not registered")
        ctx = RunContext(
            store=service.store,
            workspace_dir=service.settings.workspace,
            sandbox_roots=service.settings.resolve_sandbox_roots(),
            settings=service.settings,
            max_tool_calls=500,
            deadline=time.monotonic() + tool_def.timeout_s,
        )
        args: dict[str, Any] = {
            "farm_id": farm_id,
            "farms_path": farms_path,
            "raster_glob": raster_glob,
            "indices": indices,
        }
        if raster_paths:
            args["raster_paths"] = raster_paths
        if out_dir:
            args["out_dir"] = out_dir
        result = registry.call("geo_farm_report", args, ctx)
        dump: dict[str, Any] = result.model_dump(mode="json")
        return dump

    mgr = get_job_manager()
    record = await mgr.submit("farm_report", _run)
    return {"job_id": record.id, "status": record.status}


@router.get("/{farm_id}/recommend")
async def get_recommendation(
    farm_id: str,
    topic: str = Query(default="irrigation", pattern="^(irrigation|fertilization|spraying)$"),
    report_dir: str | None = Query(default=None),
) -> dict[str, object]:
    _safe_farm_slug(farm_id)
    state = get_state()
    if not state.is_open:
        raise GeoFrontError(
            code="workspace_not_open", message="No workspace is open.", status_code=409
        )

    service = get_agent_service()
    if not service.is_initialized:
        raise GeoFrontError(
            code="agent_not_ready", message="Agent not initialized", status_code=409
        )

    # resolve report_dir if not given
    if not report_dir:
        slug = farm_id.replace("/", "_")
        for p in await run_in_threadpool(_report_dirs):
            if p.name == slug:
                report_dir = str(p)
                break
    else:
        report_dir = _confine_farm_path(report_dir, "report_dir")

    import time

    from geoagent.registry import RunContext

    registry = service.registry
    tool_def = registry.get("geo_recommend")
    if tool_def is None:
        raise GeoFrontError(
            code="tool_not_found", message="geo_recommend not available", status_code=404
        )

    ctx = RunContext(
        store=service.store,
        workspace_dir=service.settings.workspace,
        sandbox_roots=service.settings.resolve_sandbox_roots(),
        settings=service.settings,
        max_tool_calls=50,
        deadline=time.monotonic() + tool_def.timeout_s,
    )
    args: dict[str, Any] = {"topic": topic, "farm_id": farm_id}
    if report_dir:
        args["report_dir"] = report_dir
    result = await run_in_threadpool(registry.call, "geo_recommend", args, ctx)
    dump: dict[str, Any] = result.model_dump(mode="json")
    return dump
