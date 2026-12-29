"""Tests for async index build/rebuild jobs and auto-download fallback behaviour."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient
from geomemory import GeoMemoryError

from geofront_api.errors import GeoFrontError
from geofront_api.state import get_state
from tests.integration._workspace import wait_job


class TestIndexAutoDownloadFallback:
    def test_build_without_workspace_returns_409(self, client: TestClient) -> None:
        resp = client.post("/api/v1/index/build")
        assert resp.status_code == 409
        assert resp.json()["error"]["code"] == "workspace_not_open"

    def test_rebuild_without_workspace_returns_409(self, client: TestClient) -> None:
        resp = client.post("/api/v1/index/rebuild")
        assert resp.status_code == 409
        assert resp.json()["error"]["code"] == "workspace_not_open"

    def test_build_calls_auto_download_onnx(self, client: TestClient, open_ws: dict) -> None:
        """With onnx backend, _auto_download_fallback is invoked before build."""
        client.put(
            "/api/v1/workspace/settings",
            json={"embedding_backend": "onnx", "offline": False},
        )

        called: list[str] = []

        def tracking_fallback(ws: Any) -> None:
            called.append(ws.settings.embedding_backend)

        with patch(
            "geofront_api.routers.index._auto_download_fallback",
            tracking_fallback,
        ):
            resp = client.post("/api/v1/index/build")
            assert resp.status_code == 202
            job = wait_job(client, resp.json()["job_id"])
            assert job["status"] == "completed"
            assert called == ["onnx"]

    def test_build_skips_auto_download_for_hashing(
        self, client: TestClient, open_ws: dict
    ) -> None:
        """With hashing backend, _auto_download_fallback returns early."""
        called: list[str] = []

        def tracking_fallback(ws: Any) -> None:
            called.append(ws.settings.embedding_backend)

        with patch(
            "geofront_api.routers.index._auto_download_fallback",
            tracking_fallback,
        ):
            resp = client.post("/api/v1/index/build")
            assert resp.status_code == 202
            job = wait_job(client, resp.json()["job_id"])
            assert job["status"] == "completed"
            assert called == ["hashing"]

    def test_get_index_manifest(self, client: TestClient, open_ws: dict) -> None:
        resp = client.get("/api/v1/index/manifest")
        assert resp.status_code == 200
        data = resp.json()
        assert "space_id" in data
        assert "exists" in data

    def test_build_resolves_active_space_id(self, client: TestClient, open_ws: dict) -> None:
        ws = get_state().require_workspace()
        with patch("geofront_api.routers.index._auto_download_fallback"):
            resp = client.post("/api/v1/index/build")
            assert resp.status_code == 202
            data = resp.json()
            assert data["job_id"]
            assert data["status"] == "pending"
            assert data["space_id"] == getattr(ws, "active_space_id", "text.nomic.v1")
            job = wait_job(client, data["job_id"])
            assert job["type"] == "index_build"
            assert job["status"] == "completed"
            assert job["result"] == {"status": "built", "space_id": data["space_id"]}

    def test_rebuild_enqueues_background_job(self, client: TestClient, open_ws: dict) -> None:
        ws = get_state().require_workspace()
        with patch("geofront_api.routers.index._auto_download_fallback"):
            resp = client.post("/api/v1/index/rebuild")
            assert resp.status_code == 202
            data = resp.json()
            assert data["job_id"]
            assert data["status"] == "pending"
            assert data["space_id"] == getattr(ws, "active_space_id", "text.nomic.v1")
            job = wait_job(client, data["job_id"])
            assert job["type"] == "index_rebuild"
            assert job["status"] == "completed"
            assert job["result"] == {"status": "rebuilt", "space_id": data["space_id"]}

    def test_build_releases_write_lock_during_auto_download(
        self, client: TestClient, open_ws: dict
    ) -> None:
        state = get_state()
        ws = state.require_workspace()
        observed: dict[str, bool] = {}

        def fake_download(_ws: object) -> None:
            observed["locked_during_download"] = state.write_lock.locked()

        def fake_build(_space_id: str) -> None:
            observed["locked_during_build"] = state.write_lock.locked()

        with (
            patch("geofront_api.routers.index._auto_download_fallback", fake_download),
            patch.object(ws, "build_index", fake_build),
        ):
            resp = client.post("/api/v1/index/build")
            assert resp.status_code == 202
            job = wait_job(client, resp.json()["job_id"])
            assert job["status"] == "completed"
        assert observed == {
            "locked_during_download": False,
            "locked_during_build": True,
        }

    def test_build_aborts_if_workspace_closed_during_download(
        self, client: TestClient, open_ws: dict
    ) -> None:
        state = get_state()
        ws = state.require_workspace()
        build_called = False

        def close_during_download(_ws: object) -> None:
            state.workspace = None

        def fake_build(_space_id: str) -> None:
            nonlocal build_called
            build_called = True

        try:
            with (
                patch(
                    "geofront_api.routers.index._auto_download_fallback",
                    close_during_download,
                ),
                patch.object(ws, "build_index", fake_build),
            ):
                resp = client.post("/api/v1/index/build")
                assert resp.status_code == 202
                job = wait_job(client, resp.json()["job_id"])
        finally:
            state.workspace = ws

        assert job["status"] == "error"
        assert job["error"] == "workspace_changed"
        assert job["error_id"]
        assert build_called is False

    def test_build_vector_backend_missing_records_stable_error_code(
        self, client: TestClient, open_ws: dict
    ) -> None:
        ws = get_state().require_workspace()

        def missing_backend(_space_id: str) -> None:
            raise ModuleNotFoundError("secret-vector-backend")

        with (
            patch("geofront_api.routers.index._auto_download_fallback"),
            patch.object(ws, "build_index", missing_backend),
        ):
            resp = client.post("/api/v1/index/build")
            assert resp.status_code == 202
            job = wait_job(client, resp.json()["job_id"])

        assert job["status"] == "error"
        assert job["error"] == "vector_backend_unavailable"
        assert job["error_id"]
        assert "secret-vector-backend" not in str(job)

    def test_rebuild_geomemory_error_records_stable_error_code(
        self, client: TestClient, open_ws: dict
    ) -> None:
        ws = get_state().require_workspace()

        def failing_rebuild(_space_id: str) -> None:
            raise GeoMemoryError("internal path /secret/db")

        with (
            patch("geofront_api.routers.index._auto_download_fallback"),
            patch.object(ws, "rebuild_index", failing_rebuild),
        ):
            resp = client.post("/api/v1/index/rebuild")
            assert resp.status_code == 202
            job = wait_job(client, resp.json()["job_id"])

        assert job["status"] == "error"
        assert job["error"] == "index_rebuild_failed"
        assert job["error_id"]
        assert "/secret/db" not in str(job)

    def test_build_offline_missing_model_records_embedding_unavailable(
        self, client: TestClient, open_ws: dict
    ) -> None:
        def offline_fail(_ws: object) -> None:
            raise GeoFrontError(
                code="embedding_unavailable",
                message="Model missing in offline mode /secret",
                status_code=503,
            )

        with patch("geofront_api.routers.index._auto_download_fallback", offline_fail):
            resp = client.post("/api/v1/index/build")
            assert resp.status_code == 202
            job = wait_job(client, resp.json()["job_id"])

        assert job["status"] == "error"
        assert job["error"] == "embedding_unavailable"
        assert job["error_id"]
        assert "/secret" not in str(job)

