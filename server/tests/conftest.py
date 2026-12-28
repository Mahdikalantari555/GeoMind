from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path

_repo_root = Path(__file__).resolve().parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))
if "tests" in sys.modules and str(_repo_root / "tests") not in getattr(
    sys.modules["tests"], "__path__", []
):
    sys.modules["tests"].__path__.append(str(_repo_root / "tests"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from geofront_api.events import reset_event_bus  # noqa: E402
from geofront_api.jobs import reset_job_manager  # noqa: E402
from geofront_api.main import create_app  # noqa: E402
from geofront_api.services.agent import reset_agent_service  # noqa: E402
from geofront_api.state import reset_state  # noqa: E402
from tests.integration._workspace import (  # noqa: E402
    create_workspace,
    make_collection,
    wait_job,
)

__all__ = ["create_workspace", "make_collection", "wait_job", "open_ws", "client"]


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
    )
    saved = {key: os.environ.get(key) for key in watched}
    os.environ["GEOMIND_WORKSPACE"] = ws_root
    os.environ.pop("GEOFOND_WORKSPACE", None)
    os.environ["GEOMIND_STATE_PATH"] = state_path
    os.environ["GEOFONT_STATE_PATH"] = state_path
    os.environ["GEOMIND_BIND"] = "127.0.0.1"
    # Pop GEOMIND_AUTH alongside token vars so auth is off by default, while
    # tests that set GEOMIND_API_TOKEN via monkeypatch (e.g. test_security_fixes.py)
    # still enable auth without having to override GEOMIND_AUTH="off".
    os.environ.pop("GEOMIND_AUTH", None)
    os.environ.pop("GEOMIND_API_TOKEN", None)
    os.environ.pop("GEOMIND_ADMIN_TOKEN", None)
    os.environ.pop("GEOMIND_ALLOW_INSECURE_BIND", None)
    try:
        yield
    finally:
        for key, old in saved.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old


@pytest.fixture()
def client() -> Iterator[TestClient]:
    reset_state()
    reset_job_manager()
    reset_event_bus()
    reset_agent_service()
    app = create_app()
    with TestClient(app) as c:
        yield c
    reset_state()
    reset_job_manager()
    reset_event_bus()
    reset_agent_service()


@pytest.fixture()
def open_ws(client: TestClient, tmp_path: pytest.PathFactory) -> dict[str, object]:
    """Create + open a workspace; return {'path': str}."""
    path = str(tmp_path / "ws")
    return create_workspace(client, path=path, name="M2")
