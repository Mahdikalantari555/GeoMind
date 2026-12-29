"""Seed a GeoMind demo workspace via the Gateway HTTP API (`/api/v1`).

Creates or opens a workspace, ingests supported files from ``sample/``,
imports GeoJSON polygons as ROIs, optionally builds the retrieval index
(polling the async ``202`` job until completion), and prints a concise
60-second demo script.

Uses the Python standard library only and communicates exclusively over
Gateway HTTP ``/api/v1`` (never imports ``libs/`` or ``server/``).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from http.client import HTTPMessage
from pathlib import Path
from typing import IO, cast

# Mirrors ACCEPTED_EXTENSIONS in server/src/geofront_api/routers/ingest.py.
ACCEPTED_EXTENSIONS = frozenset(
    {
        ".txt",
        ".md",
        ".markdown",
        ".csv",
        ".pdf",
        ".py",
        ".js",
        ".ipynb",
        ".geojson",
        ".gpkg",
        ".tif",
        ".tiff",
    }
)

TERMINAL_JOB_STATUSES = frozenset({"completed", "failed", "error"})
FAILED_JOB_STATUSES = frozenset({"failed", "error"})
DEFAULT_COLLECTION_NAME = "demo"
DEFAULT_POLL_INTERVAL = 0.25
MAX_ERROR_SNIPPET = 300
MAX_ROI_NAME_LEN = 200


class SeedError(RuntimeError):
    """Expected CLI failure reported cleanly with a non-zero exit code."""


@dataclass(frozen=True)
class HttpResponse:
    status: int
    body: bytes

    def json_obj(self, path: str) -> dict[str, object]:
        parsed = self.json_any(path)
        if not isinstance(parsed, dict):
            raise SeedError(f"Expected JSON object from {path}, got {type(parsed).__name__}.")
        return cast(dict[str, object], parsed)

    def json_list(self, path: str) -> list[object]:
        parsed = self.json_any(path)
        if not isinstance(parsed, list):
            raise SeedError(f"Expected JSON list from {path}, got {type(parsed).__name__}.")
        return cast(list[object], parsed)

    def json_any(self, path: str) -> object:
        try:
            return json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise SeedError(f"Invalid JSON response from {path}: {exc}") from exc


@dataclass
class SeedSummary:
    workspace_name: str
    workspace_path: str
    workspace_action: str
    collection_name: str
    collection_id: str
    ingested_files: list[str] = field(default_factory=list)
    skipped_files: list[str] = field(default_factory=list)
    created_rois: list[str] = field(default_factory=list)
    skipped_rois: list[str] = field(default_factory=list)
    index_status: str = "skipped"


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Disable HTTP redirects so Bearer tokens are never forwarded off-origin."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        return None


def _scrub(text: str, token: str) -> str:
    if token and token in text:
        return text.replace(token, "[REDACTED]")
    return text


def validate_base_url(raw_url: str) -> str:
    """Validate and normalize the gateway base URL (http/https only)."""
    cleaned = raw_url.strip()
    parsed = urllib.parse.urlsplit(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise SeedError(
            f"Invalid --base-url scheme {parsed.scheme!r}: only http and https are allowed."
        )
    if not parsed.hostname:
        raise SeedError(f"Invalid --base-url {raw_url!r}: missing hostname.")
    if parsed.username is not None or parsed.password is not None:
        raise SeedError("Invalid --base-url: embedded credentials are not allowed.")
    if parsed.query or parsed.fragment:
        raise SeedError("Invalid --base-url: query strings and fragments are not allowed.")
    normalized_path = parsed.path.rstrip("/")
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, normalized_path, "", ""))


def _extract_error_message(body: bytes, token: str) -> str:
    raw_text = body.decode("utf-8", errors="replace").strip()
    try:
        parsed = json.loads(raw_text)
    except ValueError:
        snippet = raw_text[:MAX_ERROR_SNIPPET]
        return _scrub(snippet, token) if snippet else "no error body"
    if isinstance(parsed, dict):
        err = parsed.get("error")
        if isinstance(err, dict):
            code = err.get("code")
            message = err.get("message")
            parts = [str(p) for p in (code, message) if p]
            if parts:
                return _scrub(": ".join(parts), token)
        detail = parsed.get("detail")
        if detail:
            return _scrub(str(detail)[:MAX_ERROR_SNIPPET], token)
    return _scrub(raw_text[:MAX_ERROR_SNIPPET], token) if raw_text else "no error body"


def _default_urlopen(request: urllib.request.Request, timeout: float) -> HttpResponse:
    opener = urllib.request.build_opener(_NoRedirectHandler())
    try:
        with opener.open(request, timeout=timeout) as resp:
            return HttpResponse(status=int(resp.getcode()), body=resp.read())
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read()
        finally:
            exc.close()
        return HttpResponse(status=int(exc.code), body=body)
    except urllib.error.URLError as exc:
        raise SeedError(
            f"Gateway unreachable: {exc.reason}. "
            "Start it with `uvicorn geofront_api.main:app --port 8000` or check --base-url."
        ) from exc
    except (TimeoutError, OSError) as exc:
        raise SeedError(f"Gateway request failed: {exc}") from exc


TransportFn = Callable[[urllib.request.Request, float], HttpResponse]


class GatewayClient:
    """Minimal HTTP client for Gateway ``/api/v1`` routes."""

    def __init__(
        self,
        base_url: str,
        *,
        token: str = "",
        token_env: str = "GEOMIND_API_TOKEN",
        timeout: float = 30.0,
        poll_interval: float = DEFAULT_POLL_INTERVAL,
        transport: TransportFn | None = None,
        monotonic: Callable[[], float] | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self.base_url = validate_base_url(base_url)
        self._token = token.strip()
        self.token_env = token_env
        self.timeout = timeout
        self.poll_interval = poll_interval
        self._transport = transport or _default_urlopen
        self._monotonic = monotonic or time.monotonic
        self._sleep = sleep or time.sleep

    def request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, object] | None = None,
        expected: Sequence[int] = (200,),
        allow_statuses: Sequence[int] = (),
    ) -> HttpResponse:
        if not path.startswith("/api/v1/"):
            raise SeedError(f"Refusing non-/api/v1 request path: {path!r}")
        url = f"{self.base_url}{path}"
        headers: dict[str, str] = {"Accept": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        data: bytes | None = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            resp = self._transport(req, self.timeout)
        except SeedError as exc:
            raise SeedError(_scrub(str(exc), self._token)) from exc
        if resp.status == 401:
            raise SeedError(
                f"Authentication failed (HTTP 401) for {method} {path}. "
                f"Set a valid bearer token in {self.token_env}."
            )
        if resp.status == 403 and 403 not in allowed_set(expected, allow_statuses):
            detail = _extract_error_message(resp.body, self._token)
            raise SeedError(
                f"Access denied (HTTP 403) for {method} {path} ({detail}). "
                f"Admin scope may be required via {self.token_env}."
            )
        if 300 <= resp.status < 400:
            raise SeedError(
                f"Unexpected redirect (HTTP {resp.status}) from {method} {path}; "
                "refusing to follow redirects with gateway credentials."
            )
        if resp.status not in allowed_set(expected, allow_statuses):
            detail = _extract_error_message(resp.body, self._token)
            raise SeedError(f"{method} {path} failed (HTTP {resp.status}): {detail}")
        return resp

    def poll_job(self, job_id: str, *, label: str) -> dict[str, object]:
        deadline = self._monotonic() + self.timeout
        while True:
            resp = self.request("GET", f"/api/v1/jobs/{urllib.parse.quote(job_id, safe='')}")
            job = resp.json_obj(f"/api/v1/jobs/{job_id}")
            status = str(job.get("status") or "")
            if status in TERMINAL_JOB_STATUSES:
                if status in FAILED_JOB_STATUSES:
                    err_code = _scrub(str(job.get("error") or "job_failed"), self._token)
                    err_id = job.get("error_id")
                    suffix = f" (error_id={err_id})" if err_id else ""
                    raise SeedError(f"{label} job {job_id} failed: {err_code}{suffix}")
                return job
            if self._monotonic() >= deadline:
                raise SeedError(
                    f"Timed out waiting for {label} job {job_id} after {self.timeout:g}s "
                    f"(last status: {status or 'unknown'})."
                )
            self._sleep(self.poll_interval)


def allowed_set(expected: Sequence[int], allow_statuses: Sequence[int]) -> set[int]:
    return set(expected) | set(allow_statuses)


def _paths_match(actual: str, requested: str, name: str) -> bool:
    actual_norm = actual.rstrip("/")
    req_norm = requested.rstrip("/")
    return actual_norm == req_norm or actual_norm == f"{req_norm}/{name}"


def ensure_workspace(client: GatewayClient, *, name: str, path: str | None) -> tuple[str, str]:
    """Ensure the requested workspace is open; return ``(workspace_path, action)``."""
    ws_resp = client.request("GET", "/api/v1/workspace")
    ws_data = ws_resp.json_obj("/api/v1/workspace")
    if ws_data.get("status") == "open":
        settings = ws_data.get("settings")
        current_name = settings.get("name") if isinstance(settings, dict) else None
        current_path = str(ws_data.get("path") or "")
        if current_name == name and (path is None or _paths_match(current_path, path, name)):
            return current_path, "reused"

    create_payload: dict[str, object] = {"name": name}
    if path:
        create_payload["path"] = path
    create_resp = client.request(
        "POST",
        "/api/v1/workspace/create",
        payload=create_payload,
        expected=(201, 200),
        allow_statuses=(409,),
    )
    if create_resp.status in (200, 201):
        created = create_resp.json_obj("/api/v1/workspace/create")
        return str(created.get("path") or ""), "created"

    # HTTP 409: workspace already exists — locate its path and open it.
    open_path = path
    if not open_path:
        sug_resp = client.request("GET", "/api/v1/workspace/suggestions")
        sug_data = sug_resp.json_obj("/api/v1/workspace/suggestions")
        raw_suggestions = sug_data.get("suggestions")
        if isinstance(raw_suggestions, list):
            for entry in raw_suggestions:
                if isinstance(entry, dict) and entry.get("name") == name and entry.get("path"):
                    open_path = str(entry["path"])
                    break
    if not open_path:
        detail = _extract_error_message(create_resp.body, client._token)
        raise SeedError(
            f"Workspace {name!r} already exists ({detail}), but its path could not be resolved "
            "from /api/v1/workspace/suggestions. Pass --path explicitly."
        )

    open_resp = client.request(
        "POST",
        "/api/v1/workspace/open",
        payload={"path": open_path},
        expected=(200, 201),
    )
    opened = open_resp.json_obj("/api/v1/workspace/open")
    return str(opened.get("path") or open_path), "opened"


def ensure_collection(client: GatewayClient) -> tuple[str, str]:
    """Return ``(collection_id, collection_name)`` reusing demo/default when present."""
    cols = client.request("GET", "/api/v1/collections").json_list("/api/v1/collections")
    by_name: dict[str, str] = {}
    for col in cols:
        if isinstance(col, dict) and col.get("name") and col.get("id"):
            by_name[str(col["name"])] = str(col["id"])
    for candidate in (DEFAULT_COLLECTION_NAME, "default"):
        if candidate in by_name:
            return by_name[candidate], candidate
    created = client.request(
        "POST",
        "/api/v1/collections",
        payload={"name": DEFAULT_COLLECTION_NAME, "description": "Seeded demo sample data"},
        expected=(201, 200),
    ).json_obj("/api/v1/collections")
    col_id = str(created.get("id") or "")
    if not col_id:
        raise SeedError("POST /api/v1/collections succeeded without returning an id.")
    return col_id, str(created.get("name") or DEFAULT_COLLECTION_NAME)


def _list_existing_hashes(client: GatewayClient, collection_id: str) -> set[str]:
    query = urllib.parse.urlencode({"collection_id": collection_id, "limit": 5000})
    assets = client.request("GET", f"/api/v1/assets?{query}").json_list("/api/v1/assets")
    hashes: set[str] = set()
    for asset in assets:
        if isinstance(asset, dict):
            sha = asset.get("sha256")
            if isinstance(sha, str) and sha:
                hashes.add(sha)
    return hashes


def ingest_sample_files(
    client: GatewayClient,
    sample_dir: Path,
    collection_id: str,
) -> tuple[list[str], list[str]]:
    """Ingest accepted files from ``sample_dir`` via ``/api/v1/ingest/bytes``."""
    existing_hashes = _list_existing_hashes(client, collection_id)
    ingested: list[str] = []
    skipped: list[str] = []

    for entry in sorted(sample_dir.iterdir(), key=lambda p: p.name):
        if not entry.is_file():
            continue
        if entry.name.startswith("."):
            skipped.append(f"{entry.name} (hidden)")
            continue
        suffix = entry.suffix.lower()
        if suffix not in ACCEPTED_EXTENSIONS:
            skipped.append(f"{entry.name} (unsupported extension {suffix or 'none'})")
            continue
        raw = entry.read_bytes()
        if not raw:
            skipped.append(f"{entry.name} (empty)")
            continue
        digest = hashlib.sha256(raw).hexdigest()
        if digest in existing_hashes:
            skipped.append(f"{entry.name} (already ingested)")
            continue
        payload: dict[str, object] = {
            "filename": entry.name,
            "data_base64": base64.b64encode(raw).decode("ascii"),
            "collection_id": collection_id,
            "index_after": False,
        }
        resp = client.request(
            "POST",
            "/api/v1/ingest/bytes",
            payload=payload,
            expected=(202, 200, 201),
        )
        data = resp.json_obj("/api/v1/ingest/bytes")
        job_id = data.get("job_id")
        if not isinstance(job_id, str) or not job_id:
            raise SeedError(f"POST /api/v1/ingest/bytes did not return a job_id for {entry.name}.")
        job = client.poll_job(job_id, label=f"ingest {entry.name}")
        result = job.get("result")
        if isinstance(result, dict) and result.get("skipped"):
            skipped.append(f"{entry.name} (already ingested)")
        else:
            ingested.append(entry.name)
        existing_hashes.add(digest)

    return ingested, skipped


def _extract_feature_name(props: object, stem: str, index: int, total: int) -> str:
    if isinstance(props, dict):
        for key in ("name", "Farm", "farm_id", "title"):
            val = props.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()[:MAX_ROI_NAME_LEN]
    if total == 1:
        return stem[:MAX_ROI_NAME_LEN]
    return f"{stem}-{index + 1}"[:MAX_ROI_NAME_LEN]


def _normalize_polygon_ring(geometry: object) -> list[list[float]] | None:
    if not isinstance(geometry, dict) or geometry.get("type") != "Polygon":
        return None
    coords = geometry.get("coordinates")
    if not isinstance(coords, list) or not coords or not isinstance(coords[0], list):
        return None
    ring: list[list[float]] = []
    for pt in coords[0]:
        if not isinstance(pt, list) or len(pt) < 2:
            return None
        try:
            lon = float(pt[0])
            lat = float(pt[1])
        except (TypeError, ValueError):
            return None
        if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
            return None
        ring.append([lon, lat])
    if len(ring) < 3:
        return None
    if ring[0] != ring[-1]:
        ring.append([ring[0][0], ring[0][1]])
    distinct = {(p[0], p[1]) for p in ring}
    if len(distinct) < 3:
        return None
    return ring


def _geojson_roi_candidates(path: Path) -> list[tuple[str, list[list[float]]]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise SeedError(f"Failed to parse GeoJSON {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise SeedError(f"GeoJSON {path} must contain a JSON object.")
    gtype = data.get("type")
    if gtype == "FeatureCollection":
        raw_features = data.get("features")
        features = raw_features if isinstance(raw_features, list) else []
    elif gtype == "Feature":
        features = [data]
    else:
        return []
    candidates: list[tuple[str, list[list[float]]]] = []
    total = len(features)
    for idx, feature in enumerate(features):
        if not isinstance(feature, dict):
            continue
        ring = _normalize_polygon_ring(feature.get("geometry"))
        if ring is None:
            continue
        name = _extract_feature_name(feature.get("properties"), path.stem, idx, total)
        candidates.append((name, ring))
    return candidates


def import_geojson_rois(
    client: GatewayClient,
    sample_dir: Path,
) -> tuple[list[str], list[str]]:
    """Import Polygon features from ``*.geojson`` files into ``/api/v1/rois``."""
    existing_resp = client.request("GET", "/api/v1/rois").json_obj("/api/v1/rois")
    raw_rois = existing_resp.get("rois")
    seen_names: set[str] = set()
    if isinstance(raw_rois, list):
        for roi in raw_rois:
            if isinstance(roi, dict) and isinstance(roi.get("name"), str):
                seen_names.add(roi["name"].strip())

    created: list[str] = []
    skipped: list[str] = []
    for path in sorted(sample_dir.iterdir(), key=lambda p: p.name):
        if not path.is_file() or path.suffix.lower() != ".geojson":
            continue
        for name, ring in _geojson_roi_candidates(path):
            if name in seen_names:
                skipped.append(name)
                continue
            client.request(
                "POST",
                "/api/v1/rois",
                payload={"name": name, "kind": "polygon", "coords": ring},
                expected=(201, 200),
            )
            seen_names.add(name)
            created.append(name)
    return created, skipped


def build_index(client: GatewayClient) -> str:
    """Trigger ``POST /api/v1/index/build`` (``202``) and poll until terminal."""
    resp = client.request(
        "POST",
        "/api/v1/index/build",
        expected=(202, 200),
    )
    data = resp.json_obj("/api/v1/index/build")
    job_id = data.get("job_id")
    if isinstance(job_id, str) and job_id:
        job = client.poll_job(job_id, label="index build")
        result = job.get("result")
        if isinstance(result, dict) and result.get("status"):
            return str(result["status"])
        return "completed"
    return str(data.get("status") or "completed")


def format_demo_script(summary: SeedSummary) -> str:
    """Render a concise seed summary and numbered 60-second demo script."""
    roi_hint = (
        summary.created_rois[0]
        if summary.created_rois
        else (summary.skipped_rois[0] if summary.skipped_rois else "sample")
    )
    lines = [
        f"Workspace: {summary.workspace_name} ({summary.workspace_action})"
        + (f" at {summary.workspace_path}" if summary.workspace_path else ""),
        f"Collection: {summary.collection_name} ({summary.collection_id})",
        f"Assets: {len(summary.ingested_files)} ingested, {len(summary.skipped_files)} skipped",
    ]
    if summary.skipped_files:
        lines.append("  Skipped: " + ", ".join(summary.skipped_files))
    lines.extend(
        [
            f"ROIs: {len(summary.created_rois)} created, {len(summary.skipped_rois)} skipped",
            f"Index: {summary.index_status}",
            "",
            "60-Second GeoMind Demo Script:",
            f"  1. ROI      - Select '{roi_hint}' in the map ROI panel.",
            "  2. Search   - Search Landsat/Sentinel scenes covering that ROI.",
            "  3. Download - Download a low-cloud scene (async 202 background job).",
            "  4. Render   - Confirm the scene layer renders (single-band or RGB composite).",
            "  5. Ask      - Ask the Agent Rail a question about the parcel and imagery.",
            "  6. Cite     - Inspect cited sources in the answer and submit feedback.",
            "  7. Train    - Open Training Lab and train the model from your feedback.",
        ]
    )
    return "\n".join(lines)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Seed a GeoMind demo workspace via Gateway HTTP /api/v1."
    )
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="Gateway base URL (http/https; default: http://127.0.0.1:8000).",
    )
    parser.add_argument(
        "--name",
        default="GeoMind Demo",
        help="Workspace name to open or create (default: 'GeoMind Demo').",
    )
    parser.add_argument(
        "--path",
        default=None,
        help="Optional server-side workspace path (confined to GEOMIND_WORKSPACE).",
    )
    parser.add_argument(
        "--sample-dir",
        default="sample",
        help="Directory containing sample files to ingest (default: sample).",
    )
    parser.add_argument(
        "--token-env",
        default="GEOMIND_API_TOKEN",
        help="Environment variable holding the Bearer token (default: GEOMIND_API_TOKEN).",
    )
    parser.add_argument(
        "--skip-index",
        action="store_true",
        help="Skip POST /api/v1/index/build after ingestion.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="Per-request and job-polling timeout in seconds (default: 30).",
    )
    return parser.parse_args(argv)


def seed_workspace(
    client: GatewayClient,
    *,
    name: str,
    path: str | None,
    sample_dir: Path,
    skip_index: bool,
) -> SeedSummary:
    if not sample_dir.is_dir():
        raise SeedError(f"Sample directory not found: {sample_dir}")
    if not name.strip():
        raise SeedError("Workspace --name must not be empty.")

    health_resp = client.request("GET", "/api/v1/health")
    health = health_resp.json_obj("/api/v1/health")
    if health.get("status") != "ok":
        raise SeedError(f"Gateway health check returned unexpected status: {health.get('status')!r}")

    ws_path, ws_action = ensure_workspace(client, name=name.strip(), path=path)
    col_id, col_name = ensure_collection(client)
    ingested, skipped = ingest_sample_files(client, sample_dir, col_id)
    created_rois, skipped_rois = import_geojson_rois(client, sample_dir)
    index_status = "skipped" if skip_index else build_index(client)

    return SeedSummary(
        workspace_name=name.strip(),
        workspace_path=ws_path,
        workspace_action=ws_action,
        collection_name=col_name,
        collection_id=col_id,
        ingested_files=ingested,
        skipped_files=skipped,
        created_rois=created_rois,
        skipped_rois=skipped_rois,
        index_status=index_status,
    )


def main(argv: Sequence[str] | None = None, *, transport: TransportFn | None = None) -> int:
    args = parse_args(argv)
    if args.timeout <= 0:
        print("Error: --timeout must be positive.", file=sys.stderr)
        return 1
    token_env = args.token_env.strip()
    if not token_env:
        print("Error: --token-env must not be empty.", file=sys.stderr)
        return 1
    token = os.environ.get(token_env, "").strip()
    try:
        client = GatewayClient(
            args.base_url,
            token=token,
            token_env=token_env,
            timeout=args.timeout,
            transport=transport,
        )
        summary = seed_workspace(
            client,
            name=args.name,
            path=args.path,
            sample_dir=Path(args.sample_dir),
            skip_index=args.skip_index,
        )
    except SeedError as exc:
        print(f"Error: {_scrub(str(exc), token)}", file=sys.stderr)
        return 1
    print(format_demo_script(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
