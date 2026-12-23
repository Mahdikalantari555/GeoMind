"""Memory tools wrapping the GeoMemory public facade only.

Invariant: `import geomemory` root exports exclusively; never GeoMemory's DB.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

from geoagent.config import AgentSettings
from geoagent.registry import Registry, RunContext, ToolDefinition, ToolResult

_MEMORY: Any = None
_SETTINGS_REF: AgentSettings | None = None
_WRITE_LOCK: Any = None
_IS_EXPLICIT: bool = False

MAX_HIT_CHARS = 1200


def set_memory(memory: Any, write_lock: Any = None) -> None:
    """Explicitly register an active GeoMemory workspace instance and optional write lock."""
    global _MEMORY, _SETTINGS_REF, _WRITE_LOCK, _IS_EXPLICIT
    _MEMORY = memory
    _WRITE_LOCK = write_lock
    _IS_EXPLICIT = memory is not None


def get_memory() -> Any:
    """Return the active GeoMemory instance if registered or opened."""
    return _MEMORY


def _get_memory(settings: AgentSettings) -> Any:
    global _MEMORY, _SETTINGS_REF, _IS_EXPLICIT
    if _IS_EXPLICIT and _MEMORY is not None:
        return _MEMORY

    if not settings.memory_workspace:
        _MEMORY = None
        _SETTINGS_REF = None
        raise RuntimeError(
            "memory_workspace is not set in agent.yaml — point it at an existing "
            "GeoMemory workspace or create one with `geomemory init`."
        )

    if _MEMORY is not None and hasattr(_MEMORY, "path") and isinstance(getattr(_MEMORY, "path", None), (str, Path)):
        try:
            if Path(_MEMORY.path).resolve() != Path(settings.memory_workspace).resolve():
                _MEMORY = None
        except Exception:
            _MEMORY = None

    if _MEMORY is None or _SETTINGS_REF is not settings:
        try:
            geomemory = importlib.import_module("geomemory")
        except ImportError as exc:
            raise RuntimeError(
                "geomemory is not installed. Install it (pip install -e ../GeoMemory) "
                "and set memory_workspace in agent.yaml."
            ) from exc
        _MEMORY = geomemory.GeoMemory.open(settings.memory_workspace)
        _SETTINGS_REF = settings
    return _MEMORY


def _resolve_collection(memory: Any, name: str) -> str:
    for col in memory.list_collections():
        if col.name == name:
            return str(col.id)
    return str(memory.create_collection(name).id)


def register(registry: Registry) -> None:
    @registry.register(
        ToolDefinition(
            name="geo_ingest",
            description=(
                "Ingest a local file (PDF/MD/TXT/CSV/PY/GeoJSON/GeoTIFF) into a named "
                "GeoMemory collection. Duplicate content short-circuits as skipped."
            ),
            params={
                "type": "object",
                "properties": {
                    "source_path": {"type": "string", "description": "path to the source file"},
                    "collection": {"type": "string", "description": "collection name"},
                },
                "required": ["source_path", "collection"],
                "additionalProperties": False,
            },
            returns="asset_id, revision_id, segment_count (or skipped duplicate info)",
            timeout_s=300.0,
        )
    )
    def geo_ingest(args: dict[str, Any], ctx: RunContext) -> ToolResult:
        settings: AgentSettings = ctx.settings
        memory = _get_memory(settings)
        src = Path(args["source_path"])
        src = src if src.is_absolute() else ctx.workspace_dir / src
        collection_id = _resolve_collection(memory, args["collection"])
        if _WRITE_LOCK is not None and hasattr(_WRITE_LOCK, "__enter__"):
            with _WRITE_LOCK:
                job = memory.ingest(str(src), collection_id)
        else:
            job = memory.ingest(str(src), collection_id)
        value = dict(job.result or {})
        value["collection"] = args["collection"]
        return ToolResult(status="ok", value=value)

    @registry.register(
        ToolDefinition(
            name="geo_search",
            description=(
                "Hybrid (sparse+dense) search over the GeoMemory knowledge base. "
                "bbox is [west, south, east, north] WGS84 lon/lat."
            ),
            params={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "top_k": {"type": "integer", "minimum": 1, "maximum": 50},
                    "collections": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "restrict to collection names",
                    },
                    "bbox": {
                        "type": "array",
                        "items": {"type": "number"},
                        "minItems": 4,
                        "maxItems": 4,
                        "description": "[w, s, e, n] lon/lat",
                    },
                    "date_range": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 2,
                        "maxItems": 2,
                        "description": "[from ISO date, to ISO date]",
                    },
                    "sensors": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
            returns="hits with id/score/text/locator/metadata; empty hits means no evidence",
            cacheable=False,
        )
    )
    def geo_search(args: dict[str, Any], ctx: RunContext) -> ToolResult:
        settings: AgentSettings = ctx.settings
        memory = _get_memory(settings)
        from geomemory import SpatialFilter, TemporalFilter

        collections = args.get("collections")
        scope = (ctx.context_scope or {}).get("collections")
        if scope:
            # Intersect with the scope allowlist even when the model supplied
            # its own list — otherwise an omitted/renamed collection escapes
            # the restriction just by being named in the tool call (S-019).
            if collections:
                collections = [name for name in collections if name in scope]
                if not collections:
                    return ToolResult(
                        status="validation_error",
                        error="requested collections are outside context_scope",
                    )
            else:
                collections = list(scope)
        collection_ids = None
        if collections is not None:
            known = {c.name: c.id for c in memory.list_collections()}
            collection_ids = [known[name] for name in collections if name in known]
            if not collection_ids:
                return ToolResult(status="ok", value={"hits": [], "total_hits": 0})
        spatial = SpatialFilter(bbox=tuple(args["bbox"])) if args.get("bbox") else None
        temporal = (
            TemporalFilter.model_validate({"from": args["date_range"][0], "to": args["date_range"][1]})
            if args.get("date_range")
            else None
        )
        result = memory.search(
            args["query"],
            top_k=int(args.get("top_k") or 5),
            collections=collection_ids,
            spatial=spatial,
            temporal=temporal,
            sensor=args.get("sensors"),
        )
        hits = []
        for hit in result.hits:
            text = hit.text[:MAX_HIT_CHARS]
            hits.append(
                {
                    "id": hit.id,
                    "score": round(hit.score, 4),
                    "text": text,
                    "locator": hit.locator,
                    "metadata": hit.metadata,
                }
            )
        return ToolResult(status="ok", value={"hits": hits, "total_hits": len(hits)})

    @registry.register(
        ToolDefinition(
            name="geo_list_collections",
            description="List GeoMemory collections (id, name, description).",
            params={"type": "object", "properties": {}, "additionalProperties": False},
        )
    )
    def geo_list_collections(args: dict[str, Any], ctx: RunContext) -> ToolResult:
        settings: AgentSettings = ctx.settings
        memory = _get_memory(settings)
        cols = [
            {"id": c.id, "name": c.name, "description": c.description}
            for c in memory.list_collections()
        ]
        return ToolResult(status="ok", value={"collections": cols})

    @registry.register(
        ToolDefinition(
            name="geo_create_collection",
            description="Create a GeoMemory collection.",
            params={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                },
                "required": ["name"],
                "additionalProperties": False,
            },
        )
    )
    def geo_create_collection(args: dict[str, Any], ctx: RunContext) -> ToolResult:
        settings: AgentSettings = ctx.settings
        memory = _get_memory(settings)
        if _WRITE_LOCK is not None and hasattr(_WRITE_LOCK, "__enter__"):
            with _WRITE_LOCK:
                col = memory.create_collection(args["name"], args.get("description", ""))
        else:
            col = memory.create_collection(args["name"], args.get("description", ""))
        return ToolResult(status="ok", value={"id": col.id, "name": col.name})
