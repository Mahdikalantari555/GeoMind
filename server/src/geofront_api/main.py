from __future__ import annotations

import logging
import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response

try:
    from dotenv import load_dotenv

    # Load .env (and GEOMEMORY_LLM_API_KEY) for local dev. Missing dotenv or
    # file is non-fatal — production injects env vars directly.
    load_dotenv()
except Exception as exc:  # noqa: BLE001 - optional dependency / missing file
    logging.getLogger("geofront").debug("dotenv load skipped: %s", exc)

from . import __version__
from .auth import API_DEPS
from .errors import (
    GeoFrontError,
    geofront_error_handler,
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from .events import get_event_bus
from .health import router as health_router
from .routers.agent.chat import router as agent_chat_router
from .routers.agent.conversations import router as agent_conversations_router
from .routers.agent.farms import router as agent_farms_router
from .routers.agent.files import router as agent_files_router
from .routers.agent.maps import router as agent_maps_router
from .routers.agent.playbooks import router as agent_playbooks_router
from .routers.agent.tools import router as agent_tools_router
from .routers.ask import router as ask_router
from .routers.collections import router as collections_router
from .routers.data import router as data_router
from .routers.doctor import router as doctor_router
from .routers.entities import router as entities_router
from .routers.environment import router as environment_router
from .routers.eval import router as eval_router
from .routers.events import router as events_router
from .routers.feedback import router as feedback_router
from .routers.index import router as index_router
from .routers.ingest import router as ingest_router
from .routers.jobs import router as jobs_router
from .routers.memory import memory_router, research_router
from .routers.models import router as models_router
from .routers.providers import router as providers_router
from .routers.rois import router as rois_router
from .routers.search import router as search_router
from .routers.workspace import router as workspace_router

API_PREFIX = "/api/v1"

log = logging.getLogger("geofront")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s [%(name)s] %(message)s",
)

DEV_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
]


def cors_origins() -> list[str]:
    """Operator-configured origins; dev defaults when unset."""
    raw = os.environ.get("GEOMIND_CORS_ORIGINS", "").strip()
    if not raw:
        return list(DEV_ORIGINS)
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    import asyncio

    from fastapi.concurrency import run_in_threadpool

    from .auth import validate_bind_auth
    from .jobs import get_job_manager
    from .routers.workspace import _open_workspace_path
    from .services.agent import get_agent_service
    from .state import get_state, restore_active_workspace

    validate_bind_auth()
    get_event_bus().bind(asyncio.get_running_loop())
    get_job_manager().startup()
    log.info("GeoMind gateway starting up (api_prefix=%s)", API_PREFIX)

    # Reopen the persisted active workspace (if any) transparently.
    state = get_state()
    persisted = restore_active_workspace()
    if persisted is not None:
        try:
            ws = await run_in_threadpool(_open_workspace_path, str(persisted))
            async with state.write_lock:
                await state._close_locked()
                state.workspace = ws
                state.set_active(ws.path)
            await run_in_threadpool(get_agent_service().init, ws.path, ws.settings, workspace=ws)
            log.info("restored active workspace on startup: %s", state.workspace_path)
        except Exception as exc:  # noqa: BLE001 - never block startup on a stale marker
            log.warning("could not restore active workspace %s: %s", persisted, exc)

    log.info("GeoMind gateway ready")
    yield
    from .jobs import get_job_manager
    from .services.agent import reset_agent_service

    await get_job_manager().aclose()
    await get_state().close()
    reset_agent_service()


def create_app() -> FastAPI:
    app = FastAPI(
        title="GeoMind Gateway",
        version=__version__,
        description=(
            "Data-sovereign AI platform for remote sensing research. "
            "HTTP facade over the geomemory and geoagent public APIs."
        ),
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def request_id_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        import uuid

        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        request.state.request_id = rid
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000
        response.headers["X-Request-ID"] = rid
        # Include request_id and workspace for correlation
        from .state import get_state

        ws_id = str(get_state().workspace_path) if get_state().workspace_path else "-"
        log.info(
            "%s %s -> %d (%.1fms) rid=%s ws=%s",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
            rid,
            ws_id,
        )
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins(),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # /health stays public: it is a readiness probe and exposes no paths or
    # credentials. Every /api/v1 router requires the bearer token when auth is
    # enabled; privileged endpoints add ADMIN_DEPS on top.
    app.include_router(health_router)
    app.include_router(health_router, prefix=API_PREFIX)
    app.include_router(workspace_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(environment_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(collections_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(data_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(ingest_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(jobs_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(memory_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(research_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(search_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(ask_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(feedback_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(index_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(models_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(providers_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(rois_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(eval_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(doctor_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(entities_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(events_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(agent_chat_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(agent_conversations_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(agent_tools_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(agent_playbooks_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(agent_files_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(agent_farms_router, prefix=API_PREFIX, dependencies=API_DEPS)
    app.include_router(agent_maps_router, prefix=API_PREFIX, dependencies=API_DEPS)

    app.add_exception_handler(GeoFrontError, geofront_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, unhandled_exception_handler)

    return app


app = create_app()
