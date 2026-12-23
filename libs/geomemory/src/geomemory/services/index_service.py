"""IndexService — builds and maintains persisted retrieval indexes.

The service embeds workspace segments via the configured :class:`EmbeddingProvider`
(canonical ONNX quantized ``Xenova/all-MiniLM-L6-v2``, 384-d), persists
``EmbeddingRecord`` rows in SQLite, and writes vectors into the configured
``VectorBackend`` (default ``sqlite-vec`` virtual table, optional LanceDB /
Qdrant, fallback numpy). Dense search then loads the persisted backend plus
FTS5.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import sqlite3
import warnings
from pathlib import Path
from typing import Any

import numpy as np

from geomemory.core.models import (
    EmbeddingRecord,
    IndexRecord,
    SearchHit,
    SearchRequest,
    WorkspaceSettings,
)
from geomemory.embeddings.hashing_text import HashingTextEmbedder
from geomemory.embeddings.llama_cpp_text import LlamaCppTextEmbedder
from geomemory.index.manifest import create_manifest, load_manifest, write_manifest
from geomemory.index.storage_backend import StorageBackend
from geomemory.index.vector_backend import VectorBackend
from geomemory.storage.repositories.embedding_repo import EmbeddingRepository

logger = logging.getLogger(__name__)


_NON_TEXT_SPACE_PREFIXES = ("image.", "vision.", "image_", "multimodal.")
_SAFE_SPACE_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")


def _validate_space_id(space_id: str) -> str:
    if not _SAFE_SPACE_ID_RE.fullmatch(space_id) or ".." in space_id:
        raise ValueError(f"invalid space_id: {space_id!r}")
    return space_id


def _is_non_text_space(space_id: str) -> bool:
    """Recognise a different-modality space without rejecting arbitrary
    (possibly missing) text-space ids used by callers and tests."""
    return space_id.startswith(_NON_TEXT_SPACE_PREFIXES)


class IndexService:
    """Build, rebuild, and query persisted dense indexes over segments."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        index_dir: str | Path,
        *,
        settings: WorkspaceSettings | None = None,
        batch_size: int = 64,
    ) -> None:
        self.conn = conn
        self.index_dir = Path(index_dir)
        self._settings = settings
        self.batch_size = batch_size

    # ── Build / rebuild ──────────────────────────────────────────────────────

    def build(
        self,
        space_id: str,
        *,
        model_path: str | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """Embed all segments and persist a dense index for ``space_id``.

        Segments already embedded in the space are skipped unless ``force`` is
        set. Returns a summary dict with counts.
        """
        _validate_space_id(space_id)
        if _is_non_text_space(space_id):
            # Modality isolation: this service embeds text segments only.
            # Writing an image space here would make later text queries able
            # to select it (M-057).
            raise ValueError(
                f"refusing to build a text index with non-text space '{space_id}'"
            )
        embedder = self._embedder(model_path)
        repo = EmbeddingRepository(self.conn)
        index_root = self.index_dir.resolve()
        backend_dir = (index_root / space_id).resolve()
        if not backend_dir.is_relative_to(index_root):
            raise ValueError(f"index path escapes index_dir for space '{space_id}'")

        if force:
            repo.delete_by_space(space_id)
            if backend_dir.exists():
                if not backend_dir.resolve().is_relative_to(index_root):
                    raise ValueError(f"refusing to delete path outside index_dir: {backend_dir}")
                shutil.rmtree(backend_dir)
            # For sqlite-vec, also rebuild the virtual table
            try:
                backend = self._storage_backend(space_id)
                from geomemory.index.sqlite_vec_backend import SqliteVecBackend

                if isinstance(backend, SqliteVecBackend):
                    backend.rebuild(
                        create_manifest(
                            space_id=space_id,
                            model_id=embedder.model_id,
                            dimension=getattr(embedder, "dimension", 384),
                            doc_count=0,
                        )
                    )
            except Exception:
                logger.info("sqlite-vec rebuild skipped (non-critical); index will be auto-built on next query")

        segments = self._load_segments()
        existing = {r.target_id for r in repo.get_by_space(space_id)}
        pending = [s for s in segments if s["id"] not in existing]

        records: list[IndexRecord] = []
        vectors: list[np.ndarray] = []
        for i in range(0, len(pending), self.batch_size):
            batch = pending[i : i + self.batch_size]
            texts = [s["text"] for s in batch]
            embedded = embedder.embed(texts)
            for j, seg in enumerate(batch):
                vec = embedded[j]
                record = EmbeddingRecord.from_vector(
                    target_id=seg["id"],
                    target_type="segment",
                    space_id=space_id,
                    model_id=embedder.model_id,
                    vector=vec,
                )
                repo.insert(record)
                records.append(
                    IndexRecord(
                        id=seg["id"],
                        text=seg["text"],
                        space_id=space_id,
                        metadata={
                            "locator": seg["locator"],
                            "revision_id": seg["revision_id"],
                            "segment_type": seg["segment_type"],
                            **seg["metadata"],
                        },
                    )
                )
                vectors.append(vec)

        backend = self._storage_backend(space_id)
        if records:
            # sqlite-vec expects vec0 table; lancedb/vector expect matrix
            try:
                backend.upsert(records, embeddings=np.stack(vectors))
            except TypeError:
                # Some backends declare upsert(records) without embeddings kw
                backend.upsert(records)
        # Persist filesystem side (manifest + fallback files for non-sqlite backends)
        try:
            backend.save(backend_dir)
        except Exception as exc:
            logger.warning("backend.save failed; index dir may be incomplete: %s", exc)
            backend_dir.mkdir(parents=True, exist_ok=True)

        # Detect legacy ST space_ids: warn ReindexRequired
        if space_id.startswith("text.st.") or space_id.startswith("text.txtai"):
            warnings.warn(
                f"legacy space_id '{space_id}' detected — rebuild with ONNX provider "
                f"(Xenova/all-MiniLM-L6-v2) via `geomemory reindex` for sqlite-vec parity.",
                UserWarning,
                stacklevel=2,
            )

        dim = getattr(embedder, "dimension", None)
        if dim is None:
            try:
                dim = int(embedder.embed(["x"]).shape[1])
            except Exception as exc:
                logger.info("failed to infer embedding dimension; using default 384: %s", exc)
                dim = 384
        manifest = create_manifest(
            space_id=space_id,
            model_id=embedder.model_id,
            dimension=int(dim),
            doc_count=backend.count(),
        )
        write_manifest(backend_dir, manifest)

        return {
            "space_id": space_id,
            "model_id": embedder.model_id,
            "embedded": len(pending),
            "total": len(segments),
            "indexed": backend.count(),
        }

    def rebuild(self, space_id: str, *, model_path: str | None = None) -> dict[str, Any]:
        """Rebuild the index for a space from scratch."""
        return self.build(space_id, model_path=model_path, force=True)

    # ── Search ───────────────────────────────────────────────────────────────

    def search(
        self,
        query: str,
        *,
        space_id: str,
        top_k: int = 20,
        model_path: str | None = None,
    ) -> list[SearchHit]:
        """Dense search over a persisted or server-side index.

        Returns an empty list when no index exists for the space.
        Dispatches via StorageBackend factory.
        """
        _validate_space_id(space_id)
        if _is_non_text_space(space_id):
            raise ValueError(f"refusing to run a text query against non-text space '{space_id}'")
        settings = self._settings
        use_qdrant = (
            settings is not None
            and settings.vector_backend == "qdrant"
            and settings.qdrant_url
        )

        if use_qdrant:
            assert settings is not None
            backend = self._qdrant_backend(space_id)
            # Qdrant uses the canonical ONNX provider for the query
            embedder = self._embedder(model_path)
            try:
                qv = embedder.embed_query([query])[0]
            except AttributeError:
                qv = embedder.embed([query])[0]
            request = SearchRequest(
                query=query,
                query_embedding=qv,
                mode="dense",
                top_k=top_k,
                top_n=top_k,
            )
            return self._without_deleted(backend.search(request))

        backend = self._storage_backend(space_id)
        # sqlite-vec keeps data in DB — no filesystem existence gate
        from geomemory.index.sqlite_vec_backend import SqliteVecBackend

        if isinstance(backend, SqliteVecBackend):
            if backend.count() == 0:
                return []
            embedder = self._embedder(model_path)
            try:
                manifest = load_manifest(self.index_dir / space_id)
                if manifest.model_id != embedder.model_id:
                    warnings.warn(
                        f"embedding model mismatch: index built with '{manifest.model_id}' "
                        f"but querying with '{embedder.model_id}'. Rebuild required for reliable results.",
                        stacklevel=2,
                    )
                embedder_space = getattr(embedder, "space_id", None)
                if embedder_space and manifest.space_id != embedder_space:
                    if manifest.space_id.startswith("text.st."):
                        warnings.warn(
                            f"legacy space_id '{manifest.space_id}' vs provider '{embedder_space}' — "
                            f"run `geomemory reindex` to migrate to ONNX sqlite-vec.",
                            UserWarning,
                            stacklevel=2,
                        )
                    else:
                        # A mismatched space means vectors from a different
                        # model/modality; searching them would return garbage
                        # (M-057). Fail closed instead of warning.
                        raise ValueError(
                            f"embedding space mismatch: index '{manifest.space_id}' vs "
                            f"provider '{embedder_space}' — rebuild with `geomemory reindex`"
                        )
            except ValueError:
                raise
            except Exception:
                logger.info("manifest mismatch logged as warnings above; falling through to search anyway")
            try:
                qv = embedder.embed_query([query])[0]
            except AttributeError:
                qv = embedder.embed([query])[0]
            request = SearchRequest(
                query=query,
                query_embedding=qv,
                mode="dense",
                top_k=top_k,
                top_n=top_k,
            )
            return self._without_deleted(backend.search(request))

        # Legacy file-based backends (lancedb / vector)
        backend_dir = self.index_dir / space_id
        if not backend.exists(backend_dir):
            return []
        try:
            loaded = type(backend).load(backend_dir, space_id=space_id)
            backend = loaded
        except Exception:
            return []
        embedder = self._embedder(model_path)
        try:
            manifest = load_manifest(backend_dir)
            if manifest.model_id != embedder.model_id:
                warnings.warn(
                    f"embedding model mismatch: index built with '{manifest.model_id}' "
                    f"but querying with '{embedder.model_id}'. Rebuild required for reliable results.",
                    stacklevel=2,
                )
        except Exception as exc:
            logger.warning("failed to load sqlite-vec manifest; falling back to default behavior: %s", exc)
        try:
            qv = embedder.embed_query([query])[0]
        except AttributeError:
            qv = embedder.embed([query])[0]
        request = SearchRequest(
            query=query,
            query_embedding=qv,
            mode="dense",
            top_k=top_k,
            top_n=top_k,
        )
        return self._without_deleted(backend.search(request))

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _without_deleted(self, hits: list[SearchHit]) -> list[SearchHit]:
        """Drop hits whose segment belongs to a soft-deleted asset (M-051).

        Persisted vector indexes still hold the old vectors; filtering at
        retrieval time avoids a rewrite of every backend on soft delete.
        """
        rows = self.conn.execute(
            "SELECT s.id FROM segment s "
            "JOIN asset_revision r ON r.id = s.revision_id "
            "JOIN asset a ON a.id = r.asset_id "
            "WHERE a.deleted_at IS NOT NULL"
        ).fetchall()
        deleted = {str(row["id"]) for row in rows}
        return [hit for hit in hits if hit.id not in deleted]

    def _embedder(self, model_path: str | None) -> Any:
        """Return the configured embedder/provider based on workspace settings."""
        settings = self._settings
        if settings is not None:
            # Model-path override for llama-cpp (legacy path used by tests)
            if getattr(settings, "embedding_backend", None) == "llama-cpp" and model_path:
                return LlamaCppTextEmbedder(model_path)
            if getattr(settings, "embedding_provider", None) == "llama-cpp" and model_path:
                return LlamaCppTextEmbedder(model_path)
            # Prefer the new factory which handles provider + deprecation
            try:
                from geomemory.embeddings.factory import build_text_embedder

                return build_text_embedder(settings)
            except Exception as exc:
                logger.info("embedder factory unavailable; falling back to legacy inline resolver: %s", exc)
            # Fallback inline
            provider = getattr(settings, "embedding_provider", None)
            if provider is None:
                # Map legacy backend
                if settings.embedding_backend == "onnx":
                    from geomemory.embeddings.provider import ONNXEmbeddingProvider

                    return ONNXEmbeddingProvider(settings.onnx_model_name, offline=settings.offline)
                if settings.embedding_backend == "llama-cpp":
                    if model_path:
                        return LlamaCppTextEmbedder(model_path)
                    return HashingTextEmbedder()
                return HashingTextEmbedder()
            if provider == "onnx":
                from geomemory.embeddings.provider import ONNXEmbeddingProvider

                return ONNXEmbeddingProvider(settings.onnx_model_name, offline=settings.offline)
            return HashingTextEmbedder()
        if model_path:
            return LlamaCppTextEmbedder(model_path)
        return HashingTextEmbedder()

    def _qdrant_backend(self, space_id: str):  # type: ignore[no-untyped-def]
        """Lazily import and construct the Qdrant backend for a space."""
        try:
            from geomemory.index.qdrant_backend import QdrantBackend
        except ImportError as exc:
            raise ImportError(
                "The qdrant vector backend requires the optional `qdrant-client` "
                "package. Install it with `pip install geomemory[vector]`."
            ) from exc
        settings = self._settings
        return QdrantBackend(
            space_id,
            url=settings.qdrant_url if settings else None,
            api_key=settings.qdrant_api_key if settings else None,
        )

    def _storage_backend(self, space_id: str) -> StorageBackend:
        """Factory dispatch based on settings.vector_backend."""
        settings = self._settings
        backend_name = getattr(settings, "vector_backend", "sqlite-vec") if settings else "sqlite-vec"
        if backend_name == "qdrant":
            return self._qdrant_backend(space_id)
        if backend_name == "sqlite-vec":
            try:
                from geomemory.index.sqlite_vec_backend import SqliteVecBackend

                # Dimension inferred on first upsert (hashing 256 vs onnx 384)
                return SqliteVecBackend(conn=self.conn, space_id=space_id)
            except Exception as exc:
                logger.info("sqlite-vec unavailable; falling back to in-memory VectorBackend: %s", exc)
                return VectorBackend(space_id=space_id)
        if backend_name in ("local", "numpy"):
            return VectorBackend(space_id=space_id)
        # lancedb explicit
        if backend_name == "lancedb":
            try:
                from geomemory.index.lance_backend import LanceBackend

                return LanceBackend(space_id=space_id)
            except ImportError:
                return VectorBackend(space_id=space_id)
        # default: sqlite-vec with fallback
        try:
            from geomemory.index.sqlite_vec_backend import SqliteVecBackend

            return SqliteVecBackend(conn=self.conn, space_id=space_id)
        except Exception as exc:
            logger.info("sqlite-vec unavailable on default path; falling back to in-memory backend: %s", exc)
            return VectorBackend(space_id=space_id)

    def _load_segments(self) -> list[dict[str, Any]]:
        """Load all segments from SQLite with parsed JSON fields."""
        rows = self.conn.execute(
            "SELECT s.id, s.text, s.locator, s.revision_id, s.segment_type, s.metadata "
            "FROM segment s "
            "JOIN asset_revision ar ON ar.id = s.revision_id "
            "JOIN asset a ON a.id = ar.asset_id "
            "WHERE a.deleted_at IS NULL ORDER BY s.created_at"
        ).fetchall()
        result: list[dict[str, Any]] = []
        for r in rows:
            try:
                locator = json.loads(r["locator"]) if r["locator"] else {}
            except (json.JSONDecodeError, TypeError):
                locator = {}
            try:
                meta = json.loads(r["metadata"]) if r["metadata"] else {}
            except (json.JSONDecodeError, TypeError):
                meta = {}
            result.append(
                {
                    "id": r["id"],
                    "text": r["text"],
                    "locator": locator,
                    "revision_id": r["revision_id"],
                    "segment_type": r["segment_type"],
                    "metadata": meta,
                }
            )
        return result
