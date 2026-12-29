"""Environment diagnostics for GeoMemory.

Implements the P0 ``geomemory doctor`` command: verifies the Python
environment, optional dependency availability, and workspace integrity.
"""

from __future__ import annotations

import importlib
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from geomemory.core.models import WorkspaceSettings

OPTIONAL_DEPS: list[tuple[str, str, str]] = [
    ("llama_cpp_python", "llama_cpp", "local GGUF LLM + embedding inference"),
    ("qdrant_client", "qdrant_client", "Qdrant server-mode vector backend"),
    ("rasterio", "rasterio", "GeoTIFF reading"),
    ("shapely", "shapely", "geometry operations"),
    ("geopandas", "geopandas", "vector data reading"),
    ("PIL", "Pillow", "image previews/thumbnails"),
    ("pymupdf", "PyMuPDF", "PDF parsing (fallback)"),
    ("opendataloader_pdf", "opendataloader-pdf", "high-quality PDF parsing (optional)"),
    ("docx", "python-docx", "DOCX parsing"),
    ("streamlit", "streamlit", "reference dashboard"),
    ("torch", "torch", "OLMoEarth vision embeddings (opt-in [vision])"),
    ("onnxruntime", "onnxruntime", "ONNX dense text embeddings (CPU) — canonical"),
    ("tokenizers", "tokenizers", "ONNX tokenizer backend — canonical"),
    ("huggingface_hub", "huggingface_hub", "embedding model download hub — canonical"),
    ("sqlite_vec", "sqlite_vec", "sqlite-vec dense vector storage — canonical"),
]

CORE_DEPS: list[tuple[str, str]] = [
    ("pydantic", "pydantic"),
    ("numpy", "numpy"),
    ("click", "click"),
    ("yaml", "yaml"),
]


def check_optional_deps() -> dict[str, bool]:
    """Return {display_name: installed} for all optional dependencies.

    Keys are the human-readable package names (e.g. ``Pillow``); values are
    resolved by importing the *module* name (e.g. ``PIL``), so the Doctor
    UI shows the real install state rather than a name that can never be
    imported.
    """
    result: dict[str, bool] = {}
    for module, display, _ in OPTIONAL_DEPS:
        try:
            importlib.import_module(module)
            result[display] = True
        except (ImportError, OSError):
            result[display] = False
    return result


def doctor_environment() -> dict[str, Any]:
    """Run environment checks and return a diagnostics report."""
    core: dict[str, bool] = {}
    for label, module in CORE_DEPS:
        try:
            importlib.import_module(module)
            core[label] = True
        except (ImportError, OSError):
            core[label] = False

    optional = check_optional_deps()

    return {
        "python_version": sys.version,
        "python_ok": sys.version_info >= (3, 10),
        "core_deps": core,
        "core_ok": all(core.values()),
        "optional_deps": optional,
    }


def doctor_workspace(path: str | Path) -> dict[str, Any]:
    """Run integrity checks against a workspace directory."""
    target = Path(path)
    report: dict[str, Any] = {"workspace_path": str(target), "ok": True, "checks": {}}

    marker = target / ".geomemory"
    report["checks"]["marker_exists"] = marker.is_file()
    if not marker.is_file():
        report["ok"] = False
        report["checks"]["error"] = f"missing {marker.name} marker — not a GeoMemory workspace"
        return report

    settings_path = target / "workspace.yaml"
    settings_ok = False
    if settings_path.is_file():
        try:
            from geomemory.core.config import load_settings

            loaded = load_settings(settings_path)
            settings_ok = True
            report["checks"]["llm_provider"] = doctor_llm_provider(loaded)
            report["checks"]["qdrant"] = doctor_qdrant(loaded)
            report["checks"]["pdf_parser"] = doctor_pdf_parser(loaded)
            report["checks"]["vision"] = doctor_vision(loaded)
            report["checks"]["embedding"] = doctor_embedding(loaded)
        except Exception:  # noqa: BLE001 - config parsing error
            settings_ok = False
    report["checks"]["settings_valid"] = settings_ok
    report["ok"] = report["ok"] and settings_ok

    db_path = target / "geomemory.db"
    report["checks"]["db_exists"] = db_path.is_file()
    if db_path.is_file():
        try:
            import sqlite3

            conn = sqlite3.connect(str(db_path))
            conn.execute("PRAGMA schema_version").fetchone()
            conn.close()
            report["checks"]["db_readable"] = True
        except Exception:  # noqa: BLE001
            report["checks"]["db_readable"] = False
            report["ok"] = False
    else:
        report["ok"] = False
        report["checks"]["db_error"] = "geomemory.db not created — run with an ingestion pipeline"

    report["checks"]["objects_dir"] = (target / "objects").is_dir()
    report["checks"]["indexes_dir"] = (target / "indexes").is_dir()
    report["checks"]["java_available"] = shutil.which("java") is not None

    return report


def doctor_llm_provider(settings: WorkspaceSettings) -> dict[str, Any]:
    """Report the resolved LLM provider configuration (no secret values)."""
    key_env = settings.llm_api_key_env
    return {
        "provider": settings.llm_provider,
        "model_id": settings.llm_model_id,
        "api_base_url": settings.llm_api_base_url,
        "key_env": key_env,
        "key_set": bool(os.environ.get(key_env)),
        "context_window": settings.llm_context_window,
    }


def probe_llm_reachability(
    settings: WorkspaceSettings | None = None,
    *,
    provider: str | None = None,
    model_id: str | None = None,
    api_base_url: str | None = None,
    api_key: str | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Actively test LLM connectivity with a minimal probe request."""
    import json
    import time
    import urllib.error
    import urllib.request

    eff_provider = provider or (settings.llm_provider if settings else None)
    if not eff_provider:
        return {
            "reachable": False,
            "latency_ms": None,
            "error": "No LLM provider configured",
            "status_code": None,
        }
    eff_model = model_id or (settings.llm_model_id if settings else "default")
    eff_base_url = (
        api_base_url
        or (settings.llm_api_base_url if settings else None)
        or "https://api.openai.com/v1"
    ).rstrip("/")
    if api_key is None and settings:
        key_env = settings.llm_api_key_env
        api_key = os.environ.get(key_env, "")
    api_key = api_key or ""

    if settings is not None and settings.offline and eff_provider in ("api", "custom"):
        return {
            "reachable": False,
            "latency_ms": None,
            "error": "Workspace is offline; outbound LLM probe skipped",
            "status_code": None,
        }

    if eff_provider in ("api", "custom"):
        if not api_key:
            return {
                "reachable": False,
                "latency_ms": None,
                "error": "API key not configured in environment",
                "status_code": None,
            }
        url = eff_base_url + "/chat/completions"
        payload = {
            "model": eff_model,
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 1,
        }
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
        )
        start = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
                status_code = getattr(resp, "status", 200)
                resp.read()
            latency_ms = int((time.perf_counter() - start) * 1000)
            return {
                "reachable": True,
                "latency_ms": latency_ms,
                "error": None,
                "status_code": status_code,
            }
        except urllib.error.HTTPError as exc:
            latency_ms = int((time.perf_counter() - start) * 1000)
            error_body = exc.read().decode("utf-8", "replace")[:300]
            return {
                "reachable": False,
                "latency_ms": latency_ms,
                "error": f"HTTP {exc.code}: {error_body}",
                "status_code": exc.code,
            }
        except Exception as exc:
            latency_ms = int((time.perf_counter() - start) * 1000)
            return {
                "reachable": False,
                "latency_ms": latency_ms,
                "error": str(exc),
                "status_code": None,
            }

    if eff_provider in ("llamacpp", "llama-cpp"):
        model_path = getattr(settings, "model_path", None) if settings else None
        if model_path and Path(model_path).is_file():
            return {"reachable": True, "latency_ms": 0, "error": None, "status_code": 200}
        return {
            "reachable": False,
            "latency_ms": None,
            "error": f"Model path not found: {model_path}",
            "status_code": None,
        }

    return {
        "reachable": False,
        "latency_ms": None,
        "error": f"Unsupported provider: {eff_provider}",
        "status_code": None,
    }


def doctor_qdrant(settings: WorkspaceSettings) -> dict[str, Any]:
    """Report Qdrant client availability and, when configured, server reachability."""
    client_installed = True
    try:
        importlib.import_module("qdrant_client")
    except (ImportError, OSError):
        client_installed = False

    info: dict[str, Any] = {"client_installed": client_installed, "url": settings.qdrant_url}

    if settings.qdrant_url and client_installed:
        try:
            from qdrant_client import QdrantClient  # type: ignore[import-not-found]

            client = QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key)
            client.get_collections()
            info["reachable"] = True
        except Exception as exc:  # noqa: BLE001
            info["reachable"] = False
            info["error"] = str(exc)
    return info


def doctor_pdf_parser(settings: WorkspaceSettings) -> dict[str, Any]:
    """Report the resolved PDF parser preference."""
    try:
        importlib.import_module("opendataloader_pdf")
        odl_installed = True
    except (ImportError, OSError):
        odl_installed = False
    java = shutil.which("java") is not None
    if settings.pdf_parser == "opendataloader":
        resolved = "opendataloader"
    elif settings.pdf_parser == "pymupdf":
        resolved = "pymupdf"
    else:
        resolved = "opendataloader" if (odl_installed and java) else "pymupdf"
    return {
        "pdf_parser_setting": settings.pdf_parser,
        "resolved": resolved,
        "opendataloader_installed": odl_installed,
        "java_available": java,
    }


def doctor_vision(settings: WorkspaceSettings) -> dict[str, Any]:
    """Report vision model (torch + checkpoint) availability."""
    try:
        importlib.import_module("torch")
        torch_installed = True
    except (ImportError, OSError):
        torch_installed = False

    vision_path = settings.vision_path
    # vision_path may be a directory (config.json + weights.pth) or a direct
    # .pth file (per the vision-embedding spec).
    if vision_path:
        vp = Path(vision_path)
        checkpoint_exists = (
            vp.is_file()
            or (vp.is_dir() and (vp / "weights.pth").is_file())
        )
    else:
        checkpoint_exists = False
    return {
        "torch_installed": torch_installed,
        "vision_path": vision_path,
        "vision_path_configured": vision_path is not None,
        "checkpoint_exists": checkpoint_exists,
    }


def doctor_embedding(settings: WorkspaceSettings) -> dict[str, Any]:
    """Report embedding hub inventory + resolved active model/space and sqlite-vec."""
    provider = getattr(settings, "embedding_provider", None) or settings.embedding_backend
    # Map legacy ST backend to onnx for display
    if provider == "sentence-transformers":
        provider = "onnx"

    if provider == "cloudflare":
        active_model = (
            getattr(settings, "cloudflare_model_id", "@cf/baai/bge-base-en-v1.5")
            or "@cf/baai/bge-base-en-v1.5"
        )
    elif provider in ("onnx", None):
        active_model = settings.onnx_model_name
    else:
        active_model = None

    try:
        from geomemory.embeddings.hub import EmbeddingModelHub

        hub = EmbeddingModelHub(embedding_path=settings.embedding_path)
        base = hub.summary(active_backend=provider, active_model=active_model)
    except Exception as exc:  # noqa: BLE001 - scan is best-effort
        safe_space = None
        if provider == "cloudflare" and active_model:
            slug = active_model.lstrip("@").replace("/", "-").replace(".", "-")
            safe_space = f"text.cloudflare.{slug}.v1"
        base = {
            "hub_count": 0,
            "downloaded": 0,
            "active_backend": provider,
            "active_model": active_model,
            "active_space_id": safe_space,
            "error": str(exc),
        }
    # Add sqlite-vec status
    try:
        import sqlite_vec  # type: ignore[import-untyped]

        vec_installed = True
        vec_version = getattr(sqlite_vec, "__version__", "unknown")
    except (ImportError, OSError):
        vec_installed = False
        vec_version = None
    vec_loadable = False
    if vec_installed:
        try:
            import sqlite3

            c = sqlite3.connect(":memory:")
            c.enable_load_extension(True)
            import sqlite_vec as _sv

            _sv.load(c)
            vec_loadable = True
            c.close()
        except Exception:
            vec_loadable = False
    base["sqlite_vec"] = {
        "installed": vec_installed,
        "loadable": vec_loadable,
        "version": vec_version,
    }
    # Also report provider explicitly
    provider = getattr(settings, "embedding_provider", None) or settings.embedding_backend
    base["active_provider"] = provider
    return base


def doctor_workspace_open(path: str | Path) -> dict[str, Any]:
    """Open the workspace and verify the public API round-trips."""
    from geomemory import GeoMemory

    report: dict[str, Any] = {"ok": True, "checks": {}}
    try:
        ws = GeoMemory.open(path)
        try:
            ws.list_collections()
            report["checks"]["open_list_collections"] = True
            try:
                ws.stats()
                report["checks"]["stats"] = True
            except Exception:  # noqa: BLE001
                report["checks"]["stats"] = False
                report["ok"] = False
        finally:
            ws.close()
    except Exception as exc:  # noqa: BLE001 - report failure
        report["ok"] = False
        report["checks"]["open_error"] = str(exc)
    return report
