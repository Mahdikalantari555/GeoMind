"""Unit tests for scripts/seed_demo_workspace.py (no live network)."""

from __future__ import annotations

import base64
import hashlib
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

import scripts.seed_demo_workspace as sdw


def _json_response(status: int, payload: object) -> sdw.HttpResponse:
    return sdw.HttpResponse(status=status, body=json.dumps(payload).encode("utf-8"))


class _FakeGateway:
    """In-memory mock transport implementing the Gateway /api/v1 contract."""

    def __init__(
        self,
        *,
        health_status: int = 200,
        workspace_state: dict[str, object] | None = None,
        create_status: int = 201,
        suggestions: list[dict[str, object]] | None = None,
        existing_assets: list[dict[str, object]] | None = None,
        existing_rois: list[dict[str, object]] | None = None,
        index_statuses: list[dict[str, object]] | None = None,
        require_token: str | None = None,
        echo_token_on_error: bool = False,
    ) -> None:
        self.health_status = health_status
        self.workspace_state: dict[str, object] = workspace_state or {
            "status": "closed",
            "path": None,
            "settings": None,
        }
        self.create_status = create_status
        self.suggestions = suggestions or []
        self.existing_assets = list(existing_assets or [])
        self.existing_rois = list(existing_rois or [])
        self.index_statuses = list(
            index_statuses
            or [
                {"id": "job-idx-1", "type": "index_build", "status": "pending"},
                {"id": "job-idx-1", "type": "index_build", "status": "running"},
                {
                    "id": "job-idx-1",
                    "type": "index_build",
                    "status": "completed",
                    "result": {"status": "built", "space_id": "text.nomic.v1"},
                },
            ]
        )
        self.require_token = require_token
        self.echo_token_on_error = echo_token_on_error
        self.requests: list[tuple[str, str, dict[str, str], dict[str, object] | None]] = []
        self.jobs: dict[str, list[dict[str, object]]] = {}
        self._ingest_counter = 0

    def __call__(self, req: urllib.request.Request, timeout: float) -> sdw.HttpResponse:
        del timeout
        method = req.get_method()
        full_url = req.full_url
        path = full_url.split("://", 1)[1].split("/", 1)[1]
        route = "/" + path
        headers = {k.lower(): v for k, v in req.header_items()}
        body: dict[str, object] | None = None
        if req.data:
            body = json.loads(req.data.decode("utf-8"))
        self.requests.append((method, route, headers, body))

        if self.require_token is not None:
            expected = f"Bearer {self.require_token}"
            if headers.get("authorization") != expected:
                msg = f"unauthorized {self.require_token}" if self.echo_token_on_error else "unauthorized"
                return _json_response(401, {"error": {"code": "unauthorized", "message": msg}})

        if route == "/api/v1/health":
            if self.health_status != 200:
                msg = "down"
                if self.echo_token_on_error and self.require_token:
                    msg = f"bad token {self.require_token}"
                return _json_response(
                    self.health_status, {"error": {"code": "error", "message": msg}}
                )
            return _json_response(
                200,
                {
                    "status": "ok",
                    "version": "0.1.0",
                    "workspace": {"status": self.workspace_state["status"], "path": None, "name": None},
                    "llm": {"provider": "api", "key_configured": False},
                },
            )

        if route == "/api/v1/workspace" and method == "GET":
            return _json_response(200, self.workspace_state)

        if route == "/api/v1/workspace/create" and method == "POST":
            if self.create_status == 409:
                return _json_response(
                    409,
                    {"error": {"code": "workspace_exists", "message": "already exists"}},
                )
            assert body is not None
            ws_path = f"/ws/{body['name']}"
            return _json_response(
                self.create_status,
                {"status": "open", "path": ws_path, "settings": {"name": body["name"]}},
            )

        if route == "/api/v1/workspace/suggestions" and method == "GET":
            return _json_response(200, {"root": "/ws", "suggestions": self.suggestions})

        if route == "/api/v1/workspace/open" and method == "POST":
            assert body is not None
            return _json_response(
                200,
                {"status": "open", "path": body["path"], "settings": {"name": "GeoMind Demo"}},
            )

        if route == "/api/v1/collections" and method == "GET":
            return _json_response(200, [])

        if route == "/api/v1/collections" and method == "POST":
            assert body is not None
            return _json_response(201, {"id": "col-demo", "name": body["name"]})

        if route.startswith("/api/v1/assets") and method == "GET":
            return _json_response(200, self.existing_assets)

        if route == "/api/v1/ingest/bytes" and method == "POST":
            assert body is not None
            self._ingest_counter += 1
            job_id = f"job-ing-{self._ingest_counter}"
            raw = base64.b64decode(str(body["data_base64"]))
            sha = hashlib.sha256(raw).hexdigest()
            self.existing_assets.append({"id": f"asset-{self._ingest_counter}", "sha256": sha})
            self.jobs[job_id] = [
                {"id": job_id, "type": "ingestion", "status": "running"},
                {
                    "id": job_id,
                    "type": "ingestion",
                    "status": "completed",
                    "result": {"asset_id": f"asset-{self._ingest_counter}"},
                },
            ]
            return _json_response(202, {"job_id": job_id, "status": "accepted"})

        if route == "/api/v1/rois" and method == "GET":
            return _json_response(200, {"rois": self.existing_rois, "count": len(self.existing_rois)})

        if route == "/api/v1/rois" and method == "POST":
            assert body is not None
            roi = {"id": f"roi-{len(self.existing_rois) + 1}", "name": body["name"]}
            self.existing_rois.append(roi)
            return _json_response(201, roi)

        if route == "/api/v1/index/build" and method == "POST":
            self.jobs["job-idx-1"] = list(self.index_statuses)
            return _json_response(
                202,
                {"job_id": "job-idx-1", "status": "pending", "space_id": "text.nomic.v1"},
            )

        if route.startswith("/api/v1/jobs/") and method == "GET":
            job_id = route.rsplit("/", 1)[1]
            queue = self.jobs.get(job_id, [])
            if not queue:
                return _json_response(404, {"error": {"code": "job_not_found", "message": job_id}})
            state = queue.pop(0) if len(queue) > 1 else queue[0]
            return _json_response(200, state)

        raise AssertionError(f"Unhandled request: {method} {route}")


@pytest.fixture
def sample_dir(tmp_path: Path) -> Path:
    d = tmp_path / "sample"
    d.mkdir()
    (d / "notes.md").write_text("# Demo notes\nIrrigated wheat plot.\n", encoding="utf-8")
    (d / "sidecar.qmd").write_text("<qgis/>", encoding="utf-8")
    (d / "farms.geojson").write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"name": "North Field"},
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [
                                [
                                    [48.20, 30.96, 0.0],
                                    [48.26, 30.96, 0.0],
                                    [48.26, 31.02, 0.0],
                                    [48.20, 31.02, 0.0],
                                ]
                            ],
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return d


@pytest.mark.parametrize(
    "bad_url",
    [
        "file:///etc/passwd",
        "ftp://127.0.0.1:8000",
        "http://",
        "http://user:pass@127.0.0.1:8000",
        "http://127.0.0.1:8000?token=secret",
        "http://127.0.0.1:8000#frag",
    ],
)
def test_validate_base_url_rejects_unsafe_urls(bad_url: str) -> None:
    with pytest.raises(sdw.SeedError):
        sdw.validate_base_url(bad_url)


def test_health_unreachable_exits_nonzero(
    sample_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def _fail(req: urllib.request.Request, timeout: float) -> sdw.HttpResponse:
        raise sdw.SeedError("Gateway unreachable: connection refused.")

    rc = sdw.main(["--sample-dir", str(sample_dir)], transport=_fail)
    captured = capsys.readouterr()
    assert rc == 1
    assert "unreachable" in captured.err.lower()
    assert captured.out == ""


def test_default_urlopen_maps_urlerror(monkeypatch: pytest.MonkeyPatch) -> None:
    class _RaisingOpener:
        def open(self, req: urllib.request.Request, timeout: float) -> Any:
            raise urllib.error.URLError("refused")

    monkeypatch.setattr(sdw.urllib.request, "build_opener", lambda *a: _RaisingOpener())
    req = urllib.request.Request("http://127.0.0.1:8000/api/v1/health")
    with pytest.raises(sdw.SeedError, match="unreachable"):
        sdw._default_urlopen(req, 5.0)


def test_redirect_handler_refuses_redirects() -> None:
    handler = sdw._NoRedirectHandler()
    req = urllib.request.Request(
        "http://127.0.0.1:8000/api/v1/workspace",
        headers={"Authorization": "Bearer super-secret"},
    )
    assert handler.redirect_request(req, None, 302, "Found", None, "https://evil.example/") is None  # type: ignore[arg-type]


def test_401_on_health_exits_nonzero_without_leaking_token(
    sample_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret = "tok-super-secret-value-123"
    monkeypatch.setenv("CUSTOM_TOKEN_ENV", "wrong-token-abc")
    gw = _FakeGateway(require_token=secret, echo_token_on_error=True)

    rc = sdw.main(
        ["--sample-dir", str(sample_dir), "--token-env", "CUSTOM_TOKEN_ENV"],
        transport=gw,
    )
    captured = capsys.readouterr()
    assert rc == 1
    assert "401" in captured.err
    assert "CUSTOM_TOKEN_ENV" in captured.err
    assert "wrong-token-abc" not in captured.err
    assert "wrong-token-abc" not in captured.out
    assert secret not in captured.err


def test_auth_header_propagated_and_not_printed(
    sample_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret = "geomind-secret-token-xyz"
    monkeypatch.setenv("GEOMIND_API_TOKEN", secret)
    gw = _FakeGateway(require_token=secret)

    with patch("time.sleep", return_value=None):
        rc = sdw.main(["--sample-dir", str(sample_dir)], transport=gw)
    captured = capsys.readouterr()
    assert rc == 0
    assert gw.requests
    for _method, _route, headers, _body in gw.requests:
        assert headers.get("authorization") == f"Bearer {secret}"
    assert secret not in captured.out
    assert secret not in captured.err


def test_seed_creates_workspace_ingests_imports_roi_polls_index_and_prints_script(
    sample_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("GEOMIND_API_TOKEN", raising=False)
    gw = _FakeGateway(existing_rois=[{"id": "roi-0", "name": "Existing ROI"}])

    with patch("time.sleep", return_value=None):
        rc = sdw.main(["--sample-dir", str(sample_dir)], transport=gw)
    captured = capsys.readouterr()
    assert rc == 0

    ingest_calls = [r for r in gw.requests if r[1] == "/api/v1/ingest/bytes"]
    ingested_names = sorted(str(r[3]["filename"]) for r in ingest_calls if r[3])
    assert ingested_names == ["farms.geojson", "notes.md"]
    for _m, _route, _h, body in ingest_calls:
        assert body is not None
        assert body["index_after"] is False

    roi_posts = [r for r in gw.requests if r[0] == "POST" and r[1] == "/api/v1/rois"]
    assert len(roi_posts) == 1
    roi_body = roi_posts[0][3]
    assert roi_body is not None
    assert roi_body["name"] == "North Field"
    assert roi_body["kind"] == "polygon"
    coords = roi_body["coords"]
    assert isinstance(coords, list)
    # 3D coordinates stripped to 2D and ring closed.
    assert coords[0] == [48.20, 30.96]
    assert coords[-1] == coords[0]
    assert all(len(pt) == 2 for pt in coords)

    # Async 202 index build polled through pending -> running -> completed.
    idx_polls = [r for r in gw.requests if r[1] == "/api/v1/jobs/job-idx-1"]
    assert len(idx_polls) == 3

    out = captured.out
    assert "sidecar.qmd" in out
    assert "Assets: 2 ingested, 1 skipped" in out
    assert "ROIs: 1 created, 0 skipped" in out
    assert "Index: built" in out
    for step in ("ROI", "Search", "Download", "Render", "Ask", "Cite", "Train"):
        assert step in out


def test_workspace_409_falls_back_to_suggestions_open_and_idempotent_rerun(
    sample_dir: Path,
) -> None:
    existing_sha = hashlib.sha256((sample_dir / "notes.md").read_bytes()).hexdigest()
    gw = _FakeGateway(
        create_status=409,
        suggestions=[{"name": "GeoMind Demo", "path": "/ws/GeoMind Demo"}],
        existing_assets=[{"id": "a-1", "sha256": existing_sha}],
        existing_rois=[{"id": "r-1", "name": "North Field"}],
    )
    client = sdw.GatewayClient(
        "http://127.0.0.1:8000/",
        transport=gw,
        sleep=lambda _: None,
    )
    summary = sdw.seed_workspace(
        client,
        name="GeoMind Demo",
        path=None,
        sample_dir=sample_dir,
        skip_index=True,
    )
    assert summary.workspace_action == "opened"
    assert summary.workspace_path == "/ws/GeoMind Demo"
    assert summary.ingested_files == ["farms.geojson"]
    assert summary.created_rois == []
    assert summary.skipped_rois == ["North Field"]
    assert summary.index_status == "skipped"
    assert not any(r[1] == "/api/v1/index/build" for r in gw.requests)


def test_workspace_reused_when_already_open_with_same_name(sample_dir: Path) -> None:
    gw = _FakeGateway(
        workspace_state={
            "status": "open",
            "path": "/ws/GeoMind Demo",
            "settings": {"name": "GeoMind Demo"},
        }
    )
    client = sdw.GatewayClient("http://127.0.0.1:8000", transport=gw, sleep=lambda _: None)
    summary = sdw.seed_workspace(
        client,
        name="GeoMind Demo",
        path=None,
        sample_dir=sample_dir,
        skip_index=True,
    )
    assert summary.workspace_action == "reused"
    assert not any(r[1] == "/api/v1/workspace/create" for r in gw.requests)


def test_index_job_failure_exits_nonzero(
    sample_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    gw = _FakeGateway(
        index_statuses=[
            {"id": "job-idx-1", "type": "index_build", "status": "running"},
            {
                "id": "job-idx-1",
                "type": "index_build",
                "status": "error",
                "error": "embedding_unavailable",
                "error_id": "err-42",
            },
        ]
    )
    with patch("time.sleep", return_value=None):
        rc = sdw.main(["--sample-dir", str(sample_dir)], transport=gw)
    captured = capsys.readouterr()
    assert rc == 1
    assert "embedding_unavailable" in captured.err
    assert "err-42" in captured.err


def test_index_job_timeout_raises_seed_error(sample_dir: Path) -> None:
    del sample_dir
    gw = _FakeGateway(
        index_statuses=[{"id": "job-idx-1", "type": "index_build", "status": "running"}]
    )
    ticks = iter([0.0, 0.5, 1.5, 5.0])
    client = sdw.GatewayClient(
        "http://127.0.0.1:8000",
        timeout=1.0,
        transport=gw,
        monotonic=lambda: next(ticks),
        sleep=lambda _: None,
    )
    with pytest.raises(sdw.SeedError, match="Timed out"):
        sdw.build_index(client)


def test_workspace_409_with_explicit_path_skips_suggestions(sample_dir: Path) -> None:
    gw = _FakeGateway(create_status=409)
    client = sdw.GatewayClient("http://127.0.0.1:8000", transport=gw, sleep=lambda _: None)
    summary = sdw.seed_workspace(
        client,
        name="GeoMind Demo",
        path="/ws/custom",
        sample_dir=sample_dir,
        skip_index=True,
    )
    assert summary.workspace_action == "opened"
    assert summary.workspace_path == "/ws/custom"
    assert not any(r[1] == "/api/v1/workspace/suggestions" for r in gw.requests)


def test_redirect_response_raises_seed_error() -> None:
    client = sdw.GatewayClient(
        "http://127.0.0.1:8000",
        token="secret-tok",
        transport=lambda req, timeout: sdw.HttpResponse(status=302, body=b""),
    )
    with pytest.raises(sdw.SeedError, match="redirect"):
        client.request("GET", "/api/v1/workspace")


def test_sample_real_geojson_files_parse_cleanly() -> None:
    repo_sample = Path(__file__).resolve().parents[2] / "sample"
    found: dict[str, int] = {}
    for p in sorted(repo_sample.glob("*.geojson")):
        found[p.name] = len(sdw._geojson_roi_candidates(p))
    assert found["sample.geojson"] == 1
    assert found["farms.geojson"] == 2
    assert found["Farms_subset.geojson"] == 32
