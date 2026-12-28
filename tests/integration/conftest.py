from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path

# Ensure repo root is importable
_repo_root = Path(__file__).resolve().parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

import pytest
from fastapi.testclient import TestClient
from geofront_api.events import reset_event_bus
from geofront_api.jobs import reset_job_manager
from geofront_api.main import create_app
from geofront_api.services.agent import reset_agent_service
from geofront_api.state import reset_state
from geomemory.core.models import GenerationRequest, GenerationResult

from tests.integration._workspace import create_workspace


class DeterministicLLMBackend:
    """Deterministic LLM backend for integration testing."""

    model_id = "deterministic-mock"

    def generate(self, request: GenerationRequest) -> GenerationResult:
        context_preview = request.context[0].text[:40] if request.context else "synthesized"
        text = f"Remote sensing analysis confirms: {context_preview} [1]"
        return GenerationResult(
            text=text,
            prompt_hash="mock_hash",
            model_id=self.model_id,
        )

    def count_tokens(self, text: str) -> int:
        return max(1, len(text) // 4)


@pytest.fixture(autouse=True)
def _isolate_geofront_state(tmp_path: Path) -> Iterator[None]:
    state_path = str(tmp_path / "active_workspace")
    ws_root = str(tmp_path)
    watched = (
        "GEOMIND_WORKSPACE",
        "GEOFOND_WORKSPACE",
        "GEOMIND_STATE_PATH",
        "GEOFONT_STATE_PATH",
        "GEOMIND_AUTH",
        "GEOMIND_BIND",
        "GEOMIND_API_TOKEN",
        "GEOMIND_ADMIN_TOKEN",
        "GEOMIND_ALLOW_INSECURE_BIND",
        "GEOMEMORY_EMBEDDING_PROVIDER",
    )
    saved = {key: os.environ.get(key) for key in watched}
    os.environ["GEOMIND_WORKSPACE"] = ws_root
    os.environ.pop("GEOFOND_WORKSPACE", None)
    os.environ["GEOMIND_STATE_PATH"] = state_path
    os.environ["GEOFONT_STATE_PATH"] = state_path
    os.environ["GEOMIND_BIND"] = "127.0.0.1"
    os.environ.pop("GEOMIND_AUTH", None)
    os.environ.pop("GEOMIND_API_TOKEN", None)
    os.environ.pop("GEOMIND_ADMIN_TOKEN", None)
    os.environ.pop("GEOMIND_ALLOW_INSECURE_BIND", None)
    os.environ["GEOMEMORY_EMBEDDING_PROVIDER"] = "hashing"
    try:
        yield
    finally:
        for key, old in saved.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old


@pytest.fixture()
def _llm_backend(monkeypatch: pytest.MonkeyPatch) -> DeterministicLLMBackend:
    backend = DeterministicLLMBackend()
    import geomemory.qa.backend_factory as bf

    monkeypatch.setattr(bf, "build_llm_backend", lambda settings: (backend, 2000))
    return backend


@pytest.fixture()
def gateway(tmp_path: Path) -> Iterator[TestClient]:
    reset_state()
    reset_job_manager()
    reset_event_bus()
    reset_agent_service()
    app = create_app()
    with TestClient(app) as client:
        ws_path = str(tmp_path / "ws")
        create_workspace(client, path=ws_path, name="IntegrationWS", embedding_backend="hashing")
        yield client
    reset_state()
    reset_job_manager()
    reset_event_bus()
    reset_agent_service()
