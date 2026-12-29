from __future__ import annotations

import logging
from collections.abc import Callable

import anyio
from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool
from geomemory import GeoMemory, GeoMemoryError

from ..auth import ADMIN_DEPS
from ..errors import GeoFrontError
from ..jobs import get_job_manager
from ..state import get_state

router = APIRouter(prefix="/index", tags=["index"])
log = logging.getLogger("geofront.index")


def _auto_download_fallback(ws: GeoMemory) -> None:
    """Attempt inline download when no local model and offline is False.

    Raises ``GeoFrontError`` 503 when offline or download fails.
    """
    settings = ws.settings
    backend = settings.embedding_backend
    if backend not in ("sentence-transformers", "onnx"):
        return
    model_name = settings.onnx_model_name if backend == "onnx" else settings.st_model_name
    tag = "onnx" if backend == "onnx" else "st"
    models = ws.list_available_models()
    if any(m.get("name") == model_name and m.get("backend") == tag for m in models):
        return
    if settings.offline:
        raise GeoFrontError(
            code="embedding_unavailable",
            message=f"Model '{model_name}' is not cached locally and workspace is offline.",
            status_code=503,
            detail={"offline": True, "hint": "set offline=false or pre-download"},
        )
    try:
        ws.download_model(model_name, tag)
    except Exception as exc:
        raise GeoFrontError(
            code="embedding_download_failed",
            message=f"Failed to auto-download model '{model_name}': {exc}",
            status_code=503,
            detail={"offline": settings.offline, "hint": "set offline=false or pre-download"},
        ) from exc


@router.get("/manifest")
async def get_index_manifest(space_id: str | None = None) -> dict[str, object]:
    """Get index manifest statistics for a space or the active space."""
    ws: GeoMemory = get_state().require_workspace()
    target_space = space_id or getattr(ws, "active_space_id", "text.nomic.v1")
    manifest = await run_in_threadpool(ws.get_index_manifest, target_space)
    if manifest is None:
        return {
            "space_id": target_space,
            "manifest": None,
            "exists": False,
        }
    return {
        "space_id": target_space,
        "manifest": manifest,
        "exists": True,
    }


async def _enqueue_index_job(
    *,
    ws: GeoMemory,
    job_type: str,
    stage: str,
    done_status: str,
    failure_code: str,
    operation: Callable[[str], object],
    space_id: str | None,
) -> dict[str, object]:
    """Run index model prep outside write_lock, then build/rebuild behind write_lock."""
    state = get_state()
    target_space: str = space_id or str(getattr(ws, "active_space_id", "text.nomic.v1"))
    manager = get_job_manager()

    async def _run(job_id: str) -> dict[str, object]:
        # Run model check / HF auto-download outside write_lock so SQLite writes
        # are never blocked across network downloads.
        manager.update_progress(
            job_id,
            stage="preparing_model",
            percent=10,
            detail=target_space,
        )
        await anyio.to_thread.run_sync(_auto_download_fallback, ws)
        async with state.write_lock:
            if state.workspace is not ws:
                raise GeoFrontError(
                    code="workspace_changed",
                    message="Workspace was closed or changed before indexing started.",
                    status_code=409,
                )
            manager.update_progress(
                job_id,
                stage=stage,
                percent=50,
                detail=target_space,
            )
            try:
                await anyio.to_thread.run_sync(operation, target_space)
            except (ImportError, ModuleNotFoundError) as exc:
                raise GeoFrontError(
                    code="vector_backend_unavailable",
                    message=f"Vector index backend unavailable: {exc}",
                    status_code=503,
                ) from exc
            except GeoMemoryError as exc:
                raise GeoFrontError(code=failure_code, message=str(exc)) from exc
        return {"status": done_status, "space_id": target_space}

    record = await manager.submit(job_type, _run)
    log.info(
        "index job enqueued: type=%s space_id=%s job=%s",
        job_type,
        target_space,
        record.id,
    )
    return {"job_id": record.id, "status": record.status, "space_id": target_space}


@router.post("/build", status_code=202, dependencies=ADMIN_DEPS)
async def build_index(space_id: str | None = None) -> dict[str, object]:
    """Enqueue a background build of the retrieval index for a space -> 202."""
    ws: GeoMemory = get_state().require_workspace()
    return await _enqueue_index_job(
        ws=ws,
        job_type="index_build",
        stage="building",
        done_status="built",
        failure_code="index_build_failed",
        operation=ws.build_index,
        space_id=space_id,
    )


@router.post("/rebuild", status_code=202, dependencies=ADMIN_DEPS)
async def rebuild_index(space_id: str | None = None) -> dict[str, object]:
    """Enqueue a background rebuild of the index from SQLite -> 202."""
    ws: GeoMemory = get_state().require_workspace()
    return await _enqueue_index_job(
        ws=ws,
        job_type="index_rebuild",
        stage="rebuilding",
        done_status="rebuilt",
        failure_code="index_rebuild_failed",
        operation=ws.rebuild_index,
        space_id=space_id,
    )
