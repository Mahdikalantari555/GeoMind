# AGENTS.md — GeoMind

> **GeoMind is the sole maintained product and repository** (ADR 0005). GeoMindLite is a migration source transitioning into a reduced chat-first Lite UI mode inside `apps/studio`, sharing the same Gateway API, Agent runtime, workspace, jobs, memory, and artifacts.
>
> Authoritative current specs: `docs/` (`CHARTER`, `ARCHITECTURE`, `STRUCTURE`, `SPEC_SERVER`, `SPEC_WEB`) and `openspec/`. Target consolidation blueprint: `docs/product/`. Feature work goes through OpenSpec changes.

## What this is

GeoMind is a **data-sovereign AI platform for remote sensing research**.
Knowledge (workspaces, documents, rasters, feedback) stays local; LLM compute is hybrid — remote OpenAI-compatible API **by default**, local GGUF fallback.

| Path | Role |
|---|---|
| `libs/geomemory/` | Memory engine (SQLite WAL/FTS5/RTree, hybrid search, citations, feedback) |
| `libs/geoagent/` | Agent SDK (tool registry, playbooks, LLM loop) |
| `libs/data_engine/` | Landsat/Sentinel-2 processing (METRIC ETa, NDVI pipelines) |
| `libs/geolearn/` | Online/frozen-adaptation ML layer |
| `libs/geodomain/` | Shared geospatial domain types |
| `libs/geospatial_core/` | Shared geospatial core utilities |
| `server/` | FastAPI gateway `geofront_api` — `/api/v1`, the **only** surface apps consume |
| `apps/studio/` | React 19 MapLibre SPA (primary application) — `@geomind/studio` |
| `apps/web/` | `[FROZEN]` legacy React Vite SPA — kept as reference only; do not add features |
| `docs/` | Authoritative current specs (`docs/product/` holds target consolidation blueprint) |
| `openspec/` | Root cross-lib/server/studio specs and change proposals |

## Environment & Commands

Local Linux host uses **`micromamba`** (`geo` env at `/home/mahdi/micromamba/envs/geo/bin/`, Python 3.11), **`bun`**, and **`openspec`** (`/home/mahdi/.local/bin/openspec`). CI (GitHub Actions) uses the `geospatial` conda env from `environment.yml`.

```bash
# Python env prefix
PY=/home/mahdi/micromamba/envs/geo/bin

# Editable install (recommended once per env)
$PY/pip install -e libs/geodomain -e libs/geospatial_core -e libs/geomemory -e libs/geoagent -e libs/geolearn -e libs/data_engine -e server

# When libs are NOT editable-installed in the env, run via PYTHONPATH:
PYTHONPATH=libs/geodomain/src:libs/geospatial_core/src:libs/geomemory/src:libs/geoagent/src:libs/geolearn/src:libs/data_engine/src:server/src \
  $PY/pytest server/tests -q

# Lint & typecheck (ruff line-length 100, mypy --strict per project)
$PY/ruff check libs/data_engine/src libs/geoagent/src libs/geomemory/src libs/geolearn/src libs/geodomain/src libs/geospatial_core/src server/src
(cd server && $PY/mypy --strict src/)
(cd libs/geomemory && $PY/mypy --strict src/)
(cd libs/geoagent && $PY/mypy --strict src/)

# Primary UI (apps/studio) — bun
cd apps/studio && bun install
bun run check && bun run build        # tsc --noEmit + vite build
bun run test                          # vitest
bun run dev                           # :5174 proxies /api -> :8000

# Dev gateway
$PY/uvicorn geofront_api.main:app --port 8000
```

## Non-Negotiable Invariants

1. **Apps consume only Gateway HTTP `/api/v1`.** `apps/studio` and `apps/web` never import Python libs and never fetch third-party basemaps/tiles directly (ADR 0001).
2. **Downward dependencies & public facades.** `apps -> server -> libs -> storage`. The gateway consumes public facades only (avoid adding new private imports like the known debt in `server/src/geofront_api/services/agent.py:128`).
3. **Single active workspace, single SQLite writer, one uvicorn worker.** Writes serialize behind the asyncio lock in `server/src/geofront_api/state.py`.
4. **Blocking sync calls run in `anyio.to_thread`.** Never call sync lib facades directly on the event loop.
5. **Auth & secrets.** `GEOMIND_API_TOKEN`, `GEOMIND_ADMIN_TOKEN`, and `GEOMIND_AUTH` control auth (`server/src/geofront_api/auth.py`). LLM API keys are read from the env var named by `llm_api_key_env` (default `GEOMEMORY_LLM_API_KEY`). Runtime `PUT /api/v1/workspace/settings` field `llm_api_key` sets `os.environ` in-process only — never persist to DB, never log, never return, never echo `input` on 422. Warn on non-loopback `GEOMIND_BIND` without auth.
6. **Security boundaries.** Policy, approval, and scope checks live in server code (outside the LLM). Generated-code execution fails closed without OS-level isolation. Tool outputs and retrieved documents are untrusted data. Validate outbound URLs against SSRF and file paths against canonical workspace roots.
7. **Content identity = SHA-256; provenance stays traceable.** Chain: `answer -> citation -> segment -> asset_revision -> objects/<sha256>`.
8. **Embedding spaces are isolated per modality** (`text.*` vs vision IDs). Missing data, CRS, or LLM yields an explicit error or abstention — never a crash or fake success.
9. **Jobs, SSE, and error envelope.** Long ops return `202 {job_id}` -> `GET /api/v1/jobs/{id}`; realtime invalidation uses SSE `GET /api/v1/events`; errors use `{error: {code, message, detail?}}`.
10. **Never commit runtime state or secrets.** `workspace/`, `Workspaces/`, `.env`, models, `node_modules/`, venvs, and `.zvec-grep/` stay untracked.

## Stack Conventions

- **Python:** >=3.10 floor (CI/local env may run 3.11–3.12), Pydantic v2, ruff line-length 100, mypy `--strict` (baselined via `scripts/check_baseline.py`).
- **`apps/studio` (primary):** React 19, Vite 7 (`vite-plugin-singlefile`, ADR 0002), MapLibre, Tailwind v4 **logical properties** (`ps/pe/ms/me`, never `pl/pr`) for RTL safety, custom `src/lib/i18n.ts` (`en`/`fa`), hand-written `src/lib/api.ts` (update alongside server route changes).
- **`apps/web` (frozen):** Do not add features. Historical stack: `i18next`, `TanStack Query`, `zustand`, `oxlint`, `pnpm gen:api`.
- **Evidence labels:** Report verification with explicit tags (`UNIT | INTEGRATION | E2E-MOCK | E2E-REAL-BACKEND | REAL-DATA | SECURITY | PERFORMANCE`). Never report a mock pass as real-data verification.

## Where Things Live & OpenSpec Workflow

- **Gateway (`server/src/geofront_api/`):** `main.py`, `state.py`, `auth.py`, `errors.py`, `events.py`, `jobs.py`, `services/`, `routers/` (agent subpackage under `routers/agent/`).
- **OpenSpec homes:** Single-lib changes live in `libs/{data_engine,geoagent,geolearn,geomemory}/openspec/changes/`. Cross-lib, server, and studio changes live in root `openspec/changes/`. Archived changes stay alongside their origin.
- **Workflow:** Propose -> `openspec validate <name> --strict` -> implement against the change's `tasks.md` -> verify with evidence labels -> archive.
- **Edits & commits:** One concern per commit. Don't edit `libs/*` unless the task explicitly asks; never mix `libs/` changes with `server/`/`apps/`. Per-lib tags: `libs/<name>/vX.Y.Z`. Don't invent requirements beyond specs and user instruction.

## Optional Search Tools

If installed and indexed (neither is required or present on every host), `codebase-memory` and `zg` may be used for structural/semantic queries; otherwise use standard file search and read tools.
