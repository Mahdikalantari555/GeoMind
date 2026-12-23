# AGENTS.md — GeoMemory

> Guidance for AI coding agents working inside `libs/geomemory/`. For repository-wide rules, environment setup, and ADR 0005 product context, see root [AGENTS.md](../../AGENTS.md).

## Role in Monorepo

`geomemory` is a **local-first, in-process Python library** turning heterogeneous research assets (documents, code, GeoTIFF scenes, GeoJSON layers) into a searchable, spatiotemporal, citation-grounded memory.

- **Consumers:** `server/` (`geofront_api`), `libs/geoagent/`, and the optional `geomemory` CLI / Streamlit dashboard.
- **Tech stack:** Python ≥3.10, Pydantic v2 (`GeoMemoryModel`), SQLite (WAL, FTS5, RTree) + content-addressed object store, optional lazy-imported extras (`llama-cpp-python`, `rasterio`, `pymupdf`, `txtai`).
- **OpenSpec home:** Single-lib changes live in `libs/geomemory/openspec/changes/`.

## Layout

```text
src/geomemory/
  core/        facade (GeoMemory), models, config, events, hashing, registries
  ingest/      loaders, chunkers, pipeline, DB-backed job queue
  embeddings/  text/vision embedder protocols + GGUF/hashing impls
  index/       RetrievalBackend impls, ImageIndex, manifests
  retrieval/   query parser, RRF fusion, spatial/temporal/sensor filters
  qa/          ChatService, prompts, citation mapping, abstention, LLM backends
  rs/          raster/vector readers, tiler, preview, spectral
  storage/     SQLite connect/migrate, ObjectStore, repositories, schema.sql
  feedback/    events, dedup, review queue, dataset exporters
  eval/        retrieval/QA metrics, benchmark runner, reporter
  services/    thin orchestration wrappers + doctor
  cli/         Click command group (lazy imports)
```

## Key Invariants (Do Not Break)

1. **Embedding spaces are isolated per modality.** Never mix text and vision vectors (`text.*` vs vision IDs).
2. **Content identity = SHA-256 of raw bytes.** Revisions are immutable; duplicate ingest must short-circuit.
3. **Provenance chain:** `answer -> citation -> segment(locator) -> asset_revision(hash) -> objects/<sha256>`.
4. **Public API contract** lives in `src/geomemory/__init__.py` (facade `GeoMemory`, Pydantic models, exceptions). Consumers must not import internals.
5. **Protocol-based extensibility:** `TextEmbedder`, `VisionEmbedder`, `RetrievalBackend`, `LLMBackend`. Extend via implementations, do not fork callers.
6. **Single SQLite writer (WAL).** Group multi-write operations with `_write_tx()` and defer commits in repository helpers. Keep heavy/network deps behind lazy imports.
7. **Canonical search path:** Reuse `retrieval/fusion.rrf_fuse` + `retrieval/search_service.apply_hit_filters` + `hit_sensor` — do not reintroduce private copies.

## Commands

Use the host `geo` env (see root `AGENTS.md` for `micromamba` path and CI `geospatial` env):

```bash
PY=/home/mahdi/micromamba/envs/geo/bin
(cd libs/geomemory && PYTHONPATH=src $PY/pytest tests/ -q)
$PY/ruff check libs/geomemory/src libs/geomemory/tests
(cd libs/geomemory && $PY/mypy --strict src/geomemory)
```

Known pre-existing failure in `geomemorytest`:
`test_workspace_lifecycle.py::TestAskAbstention::test_ask_no_model_abstains_when_context_exists`.
