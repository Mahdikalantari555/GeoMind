"""Regression tests for SRV-01, SRV-02, SRV-03, and SRV-04."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from geofront_api.auth import validate_bind_auth
from geofront_api.main import create_app
from geofront_api.routers.agent.farms import _confine_farm_path
from geofront_api.routers.workspace import _validate_key_env


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_app())


def _fake_agent_service(ws_path: Path) -> SimpleNamespace:
    return SimpleNamespace(
        is_initialized=True,
        workspace_path=ws_path,
        settings=SimpleNamespace(workspace=ws_path),
    )


def _fake_state(ws_path: Path) -> SimpleNamespace:
    return SimpleNamespace(is_open=True, workspace_path=ws_path)


# ── SRV-01: artifact & map file access ───────────────────────────────────────


@pytest.mark.parametrize(
    "rel_path",
    [
        ".geofront/secrets.json",
        ".env",
        "geomemory.db",
        "geomemory.db-wal",
        "settings.yaml",
    ],
)
def test_srv01_files_deny_sensitive_paths(client: TestClient, tmp_path: Path, rel_path: str) -> None:
    target = tmp_path / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("secret", encoding="utf-8")

    svc = _fake_agent_service(tmp_path)
    with patch("geofront_api.routers.agent.files.get_agent_service", return_value=svc):
        r_dl = client.get("/api/v1/agent/files/download", params={"path": rel_path})
        r_pv = client.get("/api/v1/agent/files/preview", params={"path": rel_path})
    assert r_dl.status_code == 403
    assert r_pv.status_code == 403


def test_srv01_maps_geojson_suffix_and_schema(client: TestClient, tmp_path: Path) -> None:
    (tmp_path / "notes.json").write_text(json.dumps({"a": 1}), encoding="utf-8")
    (tmp_path / "bad.geojson").write_text(json.dumps({"hello": "world"}), encoding="utf-8")
    (tmp_path / "good.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": []}), encoding="utf-8"
    )
    (tmp_path / "data.txt").write_text("a,b\n1,2\n", encoding="utf-8")
    (tmp_path / "data.csv").write_text("a,b\n1,2\n", encoding="utf-8")

    state = _fake_state(tmp_path)
    svc = _fake_agent_service(tmp_path)
    with (
        patch("geofront_api.routers.agent.maps.get_state", return_value=state),
        patch("geofront_api.routers.agent.maps.get_agent_service", return_value=svc),
    ):
        assert client.get("/api/v1/agent/maps/geojson", params={"path": "notes.json"}).status_code == 403
        assert client.get("/api/v1/agent/maps/geojson", params={"path": "bad.geojson"}).status_code == 422
        assert client.get("/api/v1/agent/maps/geojson", params={"path": "good.geojson"}).status_code == 200
        assert client.get("/api/v1/agent/maps/zonal", params={"path": "data.txt"}).status_code == 403
        assert client.get("/api/v1/agent/maps/zonal", params={"path": "data.csv"}).status_code == 200


# ── SRV-02: env var regex & no plaintext secret persistence ──────────────────


def test_srv02_validate_key_env_tightened() -> None:
    assert _validate_key_env("GEOMEMORY_LLM_API_KEY") == "GEOMEMORY_LLM_API_KEY"
    assert _validate_key_env("GEOMEMORY_OPENAI_API_TOKEN") == "GEOMEMORY_OPENAI_API_TOKEN"
    assert _validate_key_env("GEOMEMORY_API_KEY") == "GEOMEMORY_API_KEY"
    assert _validate_key_env("GEOMEMORY_RANDOM_VAR") is None
    assert _validate_key_env("PATH") is None
    assert _validate_key_env("GEOMEMORY_LLM_API_BASE_URL") is None


# ── SRV-03: path confinement ─────────────────────────────────────────────────


def test_srv03_workspace_create_and_open_reject_escape(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    outside = tmp_path / "outside"
    monkeypatch.setenv("GEOMIND_WORKSPACE", str(allowed))

    r_create = client.post(
        "/api/v1/workspace/create",
        json={"path": str(outside), "name": "escape"},
    )
    assert r_create.status_code == 403
    assert not (outside / "escape").exists()

    r_open = client.post("/api/v1/workspace/open", json={"path": str(outside)})
    assert r_open.status_code == 403


def test_srv03_farms_confine_rejects_escape(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    state = _fake_state(ws)
    svc = _fake_agent_service(ws)
    with (
        patch("geofront_api.routers.agent.farms.get_state", return_value=state),
        patch("geofront_api.routers.agent.farms.get_agent_service", return_value=svc),
    ):
        assert _confine_farm_path("farms.geojson", "farms_path") == str((ws / "farms.geojson").resolve())
        with pytest.raises(Exception) as exc_info:
            _confine_farm_path("../outside.geojson", "farms_path")
        assert getattr(exc_info.value, "status_code", None) == 403


# ── SRV-04: bind guard & admin scope ─────────────────────────────────────────


def test_srv04_bind_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEOMIND_API_TOKEN", raising=False)
    monkeypatch.delenv("GEOMIND_ALLOW_INSECURE_BIND", raising=False)
    monkeypatch.setenv("GEOMIND_BIND", "0.0.0.0")
    with pytest.raises(RuntimeError, match="non-loopback"):
        validate_bind_auth()

    monkeypatch.setenv("GEOMIND_ALLOW_INSECURE_BIND", "1")
    validate_bind_auth()

    monkeypatch.delenv("GEOMIND_ALLOW_INSECURE_BIND", raising=False)
    monkeypatch.setenv("GEOMIND_API_TOKEN", "secret-token")
    validate_bind_auth()

    monkeypatch.delenv("GEOMIND_API_TOKEN", raising=False)
    monkeypatch.setenv("GEOMIND_BIND", "127.0.0.1")
    validate_bind_auth()


def test_srv04_admin_routes_require_admin_token(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEOMIND_API_TOKEN", "user-tok")
    monkeypatch.setenv("GEOMIND_ADMIN_TOKEN", "admin-tok")
    user_hdr = {"Authorization": "Bearer user-tok"}

    for method, url in [
        ("POST", "/api/v1/workspace/create"),
        ("POST", "/api/v1/workspace/open"),
        ("POST", "/api/v1/workspace/close"),
        ("GET", "/api/v1/doctor"),
        ("GET", "/api/v1/doctor/llm"),
        ("POST", "/api/v1/index/build"),
        ("POST", "/api/v1/index/rebuild"),
        ("POST", "/api/v1/agent/run"),
        ("POST", "/api/v1/agent/tools/foo/call"),
        ("POST", "/api/v1/agent/playbooks/foo/run"),
        ("POST", "/api/v1/agent/playbooks/save"),
    ]:
        kwargs = {"headers": user_hdr}
        if method == "POST":
            kwargs["json"] = {}
        resp = client.request(method, url, **kwargs)
        assert resp.status_code == 403, f"{method} {url} returned {resp.status_code}"
    # Ensure env cleanup isn't leaking
    assert os.environ.get("GEOMIND_ADMIN_TOKEN") == "admin-tok"
