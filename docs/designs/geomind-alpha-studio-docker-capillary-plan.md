# GeoMind Alpha Plan (v2 — EGM Reviewed): Studio UX, Lightweight Docker, and Capillary Evaluation

*   **Author:** mahdi
*   **Status:** Draft v2 — Revised after 5-reviewer EGM Goldfish pass (Plan Only — Do Not Implement Until Author Decisions Are Answered)
*   **Date:** 2026-12-28
*   **Supersedes:** `./alpha-studio-hardening.md` and v1 of this document

> **Scope discipline:** Per `AGENTS.md` ("One concern per commit", never mix `libs/` with `server/`/`apps/`) and `docs/product/ROADMAP.md:36` ("No unrelated feature work is bundled"), this document separates work into **four independent plans** executed in separate PRs/commits rather than one mixed change.

--------------------------------------------------------------------------------

## Glossary (Self-Contained Context)

*   **GeoMind:** Local-first remote sensing research workbench combining document/imagery memory, satellite acquisition, online ML, and an AI tool-calling agent.
*   **`gateway` / `server/` / `geofront_api`:** One FastAPI HTTP service (`/api/v1/*`), running with `uvicorn --workers 1` behind a single SQLite write lock.
*   **`apps/studio`:** Primary React 19 + MapLibre + Tailwind v4 web UI (`7` views: `Map`, `Acquire`, `Resources`, `Knowledge`, `Training`, `Ops`, `Settings`).
*   **`apps/web`:** Frozen legacy React reference UI (`apps/web/src/features/...`). Not receiving new features.
*   **Libraries (`libs/`):** `geodomain` (shared domain types), `geospatial_core` (raster/vector math), `geomemory` (SQLite/FTS5/vector RAG, citations, settings), `geoagent` (tool registry, playbooks, LLM loop), `geolearn` (online CPU classifier), `data_engine` (Landsat/Sentinel STAC fetching and METRIC evapotranspiration pipelines). Dependencies flow downward: `apps -> server -> libs`.
*   **`AgentRail`:** Collapsible chat sidebar in `apps/studio` connected to `POST /api/v1/agent/chat` Server-Sent Events (SSE).
*   **`ROI`:** Region of Interest (bounding box or polygon drawn on the map).
*   **`ADMIN_DEPS`:** FastAPI dependency requiring `GEOMIND_ADMIN_TOKEN` (separate from `GEOMIND_API_TOKEN`) when auth is enabled.
*   **`R1`:** Prior verification/blocker-fix pass that left 19 modified files uncommitted (fixing `SRV-03` sandbox fixture errors, Python 3.10 `datetime.UTC` regressions in `geolearn`, a `data_engine` QA test alignment, and a `subscribeJob` abort race in `apps/studio`).
*   **`unslop-anything`:** Local UI/UX review and detector toolkit (`detect.js` static rules + `record.js` wiring check + 6-dimension `/24` score rubric; `12/24 Admitted` is the Studio baseline from 45 hits: 13 noticeable, 32 minor).
*   **Parity buckets:** `Bucket 1` = controls required for serious alpha use inside existing Studio views; `Bucket 2` = advanced controls folded into collapsible sections/drawers; `Bucket 3` = legacy `apps/web` pages kept out of Studio navigation (`Overview`, `SetupModal`, `Eval`, `Farms`, `Entities`).
*   **Evidence tags:** `UNIT`, `INTEGRATION`, `E2E-REAL-BACKEND` (browser against live FastAPI gateway), `SECURITY`, `PERFORMANCE`.
*   **Blood / Capillary:** Blood is a pre-alpha systems language (host version `0.0.25`). Capillary (`/home/mahdi/Dev/blood/Projects/capillary`, `main` at `7dd53f4`, tag `v0.1.0`) is the author's dependency-free geospatial library/CLI written in Blood.
*   **Terms:** STAC (SpatioTemporal Asset Catalog), EO/RS (Earth Observation / Remote Sensing), SAR (Synthetic Aperture Radar), METRIC (satellite evapotranspiration model), GCP (Ground Control Point), ZWNJ (Persian zero-width non-joiner), RFC 7946 (GeoJSON standard where omitted CRS means WGS 84 / EPSG:4326), `ddof=0` (population standard deviation matching `np.std`).

--------------------------------------------------------------------------------

## Overview & Problem Statement

GeoMind's gateway (`server/`) already supports creating/archiving collections, building/rebuilding search indexes, downloading embedding/vision models, configuring workspace settings, overriding cache environment variables, closing workspaces, and probing LLM reachability. However, four independent problem areas block a reliable single-user alpha release (local or Docker):

1.  **Plan 0 — Uncommitted `R1` baseline and package-manager conflict:** 19 verified files remain uncommitted alongside untracked `apps/studio/bun.lock`. Repo rules (`AGENTS.md`, `.agents/rules/wsl-openspec.md`) prefer `bun` (and only `bun` is installed locally), while `apps/studio/package.json:5`, `apps/studio/pnpm-lock.yaml`, and `apps/studio/Dockerfile:6` pin `pnpm@10.34.9`. Three `server/tests/test_data_routes.py::TestTiles` tests fail locally because `rio_tiler` is absent from the local `geo` env (even though `server/pyproject.toml:16` requires `rio-tiler>=6.0`). In `libs/geomemory`, 27 tests fail locally due to missing base/optional packages (`sqlite-vec`, `tokenizers`, `olmoearth-pretrain-minimal`, `qdrant-client`, `streamlit`) plus `libs/geomemory/tests/unit/test_lance_backend.py:110` (`assert LanceBackend.exists(tmp_path / "indexes")`).
2.  **Plan 1 — `apps/studio` UX, `SettingsView`, accessibility, and targeted backend bugs:**
    *   `Topbar.tsx` clips `EN|فا` and the `AgentRail` toggle at `1440x900` EN and traps `AgentRail` open on `390x844` mobile Persian RTL.
    *   `ResourcesView.tsx` has no UI to create or archive collections (blocking uploads in fresh workspaces), has no index Build/Rebuild controls, uses a raw `<div>` delete modal instead of `Modal.tsx` (and hardcodes `(demo)` on line 282), and `store.tsx:457` shows `"Layer registered in map tree"` even for `.txt`/`.pdf`/`.csv` uploads.
    *   `SettingsView.tsx` (68 lines) lacks workspace `name`/`language`/`offline`, canonical `embedding_provider` (note: `embedding_backend`/`st_model_name` are marked `# deprecated alias` at `libs/geomemory/src/geomemory/core/models.py:179-186`), model scan/download, and an `Advanced` section (`vision_path`, `vector_backend`, `pdf_parser`, `llm_context_window`, `batch_size`, `thread_count`, and `/environment/overrides`: `HF_ENDPOINT`, `HF_HOME`, `GEOMEMORY_EMBEDDING_ROOT`). Note that exposing unshipped optional backends without capability gating creates dead controls in slim Docker.
    *   **Verified backend root causes discovered during EGM review:**
        *   `"kilo-auto/free"` originates in `libs/geomemory/src/geomemory/core/models.py:175` (NOT `store.tsx`, where `defaultSettings.llmModel` is already `""`; `store.tsx:246` only falls back to `"Kilo API"` for `llmUrl`).
        *   The red dot beside `"Not instrumented"` in `OpsView` originates in `apps/studio/src/lib/api.ts:768` (`checks.llm = r.diagnostics.llm.ok ?? false`) because `_normalize_llm_probe()` (`server/src/geofront_api/routers/doctor.py:61-82`) and `doctor_llm_provider()` (`libs/geomemory/src/geomemory/services/doctor.py:132-141`) never emit `ok` (`OpsView.tsx:167` already uses `bg-muted` for `null`).
        *   `GET /api/v1/doctor/llm?test=true` fails for `"custom"` (sent by `ProviderPicker.tsx:96`) and `"llamacpp"` because `libs/geomemory/src/geomemory/services/doctor.py:172,217,228` only handles `"api"` and `"llama-cpp"` (hyphenated).
        *   `doctor.py:181-185` omits `"hashing"` and `"llama-cpp"` from `model_available` checks.
        *   `POST /api/v1/index/build` and `/rebuild` (`server/src/geofront_api/routers/index.py:66-92`) hold `state.write_lock` across synchronous HuggingFace downloads (blocking all gateway writes; violates `AGENTS.md` invariant 9).
        *   `server/src/geofront_api/routers/workspace.py:349-355` calls `ws.update_settings(**changes)` **before** checking `if raw.get("persist_secrets") is True: raise GeoFrontError(400)`.
    *   **Other Studio defects:** `refreshLive()` (`store.tsx:271-289`) fires **6** `require_workspace()` calls on boot while workspace is closed (`collections`, `index/manifest`, `assets`, `feedback/candidates`, `models/versions`, `rois`), producing `6` `409 Conflict` responses (not `3`). `hitToPassage()` (`api.ts:446`) displays `"segment"` instead of filenames and `ProvenanceDrawer` (`KnowledgeView.tsx:101`) clips long segment IDs. `FirstRunDialog.tsx:51-57,80,86` lacks `onClose` when opened manually and hardcodes `D:\RS\Data` and `D:\RS\Data\karkheh-2026`. `index.html:11` puts `frame-ancestors 'none'` in `<meta>` (ignored by browsers) and `index.css:1` imports Google Fonts (blocked by CSP). `unslop-anything` flagged `focus-removed`, `placeholder-label`, `clickable-div`, `<label>` wrapping multiple buttons in `<Field>`, `uppercase tracking-wide` on Persian script (breaking joins), `Toggle` missing `role="switch"`/`aria-checked`, `AgentRail` showing `"Save as playbook"` on error bubbles (even non-degraded ones), `TrainingView.tsx:46` hardcoding `CPU · 4 threads`, and missing `prefers-reduced-motion`.
3.  **Plan 2 — Docker packaging & Compose startup:**
    *   Zero `.dockerignore` files exist in root, `server/`, or `apps/studio/`.
    *   `docker-compose.yml:15,19,37` sets `GEOMIND_BIND: 0.0.0.0` with empty `GEOMIND_API_TOKEN` and no `GEOMIND_ALLOW_INSECURE_BIND`, crashing `validate_bind_auth()` (`server/src/geofront_api/auth.py:33-51`) on default startup; `studio` publishes `0.0.0.0:5174:80`.
    *   `server/Dockerfile` is single-stage, runs as `root`, retains `build-essential` and `libs/geoagent/tests` (`:32`) + `libs/geomemory/geomemorytest` (`:30`), uses editable installs + duplicate manual `matplotlib`/`pystac-client`/`planetary-computer` installs (`:36`, already in `libs/data_engine/pyproject.toml:25-27`), and keeps stale `PYTHONPATH` (`:50`). Note: `ENV GEOFOND_WORKSPACE=/workspace` (`:49`) is cleanup only, not a boot blocker (`state.py:21-24` keeps it as fallback and `docker-compose.yml:13` sets `GEOMIND_WORKSPACE`). Note: `server/pyproject.toml` declares zero `libs/*` deps, `libs/geospatial_core/pyproject.toml` lacks `[tool.setuptools.packages.find] where = ["src"]`, `geomemory` **base** deps already include `onnxruntime`, `tokenizers`, `huggingface-hub`, and `sqlite-vec` (`[docs]` is `pymupdf`+`python-docx`; `opendataloader-pdf` is `[opendataloader]`; `[vision]` is `olmoearth-pretrain-minimal`), and `data_engine` base deps already pull `scipy`, `pandas`, `xarray`, `rasterio`, `rioxarray`, `stackstac`, `geopandas`, and `matplotlib`.
    *   `apps/studio/Dockerfile` lacks BuildKit cache mount, `gzip` (excluding `text/event-stream`), HTTP security headers / HTTP `Content-Security-Policy`, and static caching (while respecting nginx's `add_header` inheritance rule!).
    *   Host has `podman version 6.2.1` and **no `docker` binary**.
4.  **Plan 3 — Capillary evaluation & optional `geo_zonal_stats` accelerator:**
    *   Path is `/home/mahdi/Dev/blood/Projects/capillary` (not `/home/mahdi/Dev/blood/capillary`).
    *   **Live blocker verified today:** `workspace.blood:3` pins Blood `0.0.23`, which host `blood 0.0.25` refuses to load (minimum allowed checkout pin is `0.0.24`, unless `BLOOD_TOOLCHAIN` is overridden).
    *   Published benchmarks (`docs/BENCHMARK-2026-12-26.md`, Blood `0.0.23`, ~595 KB `--opt s` binary) show pre-scanline Python `902 ms` vs Capillary `41 ms` (`37 ms` post-scanline vs Rust `32/29 ms`) on `2000x2000` + 500 polygons, and full `ndvi-zonal` `186 ms` vs `1065 ms`; Capillary **loses** to warm in-process NumPy on dense array math (post-opt temporal mean `207 ms` vs `9 ms` NumPy; CLI NDVI `118 ms` vs `74 ms` in-process NumPy).
    *   **Mandatory blockers in Capillary source before GeoMind can trust its output:**
        1.  No per-feature `zonal` CLI command (`pkg/cli/main.blood` has only `ndvi-zonal` returning aggregate `{zones, checksum}`; `docs/API.md:102-109` describes an unimplemented flag syntax).
        2.  `read_grid()` (`pkg/cli/main.blood:9-24`) swallows GeoTIFF read errors as a `0x0` grid; errors print to stdout and exit `0`; invalid UTF-8 GeoJSON becomes `""` (`zones: 0`, exit `0`); `bench-zonal-heavy` (`:140`) hardcodes `"polygons":500`.
        3.  `pkg/geojson/geojson.blood:16-18` slices `text[i+1..i+12]` using byte offset `i` (UTF-8 boundary panic on Persian names), matches `"coordinates"` inside properties, discards `properties[id_field]`, and flattens polygon **holes** into positive rings. Also `std.json` availability in Blood `0.0.25` is not yet verified (`blood` rejected `0.0.23` pin). `write_rings` uses raw JSON interpolation.
        4.  `pkg/geotiff/geotiff.blood`: `BigTiffUnsupported` (`:14`) vs `magic == 43` (`:164`) vs `README.md` drift; `ModelTransformation` (`:195-204`) drops rotation terms `m[1]`, `m[2]`, `m[4]` and `:505-512` hardcodes `row_rotation: 0.0, col_rotation: 0.0`; `:492` checks `values[i] == nd` (fails for `NaN` nodata and never masks non-finite pixels); `:253` uses `-999999.0` as an in-band parse-failure sentinel; GeoKey loop (`:230-241`) ignores `TIFFTagLocation`/`Count` and lets last tag overwrite `epsg` and ignores `GTRasterTypeGeoKey=1025`; `sample_at()` (`:352`) shifts `1u64 << 64` for 64-bit signed ints; `read_band()` lacks `offsets.len()` bounds check, sparse COG tile (`count == 0`) handling, complex `sample_format` rejection, and dimension/IFD caps (OOM DoS on single-worker gateway).
        5.  `pkg/rastervector/rastervector.blood:11-71`: assumes north-up unrotated affine (`pixel_height < 0`, `pixel_width > 0`), lacks negative/upper-bound/zero-divisor guards, lacks hole subtraction, and has zero CRS check (and RFC 7946 GeoJSON omits `crs`, meaning implicit EPSG:4326!).
        6.  **Schema/math parity mismatches vs `geo_zonal_stats`:** `gis_tools.py:319` calls `spectral.band_statistics()` (`spectral.py:118-134`), emitting `count, min, max, mean, std, p05, p95, nodata_share`. `pkg/array/array.blood:14-20` has only `{mean, min, max, valid, total}`. Naive `sum`/`sum_sq` suffers catastrophic cancellation — **true Welford online recurrence (`mean`, `m2`, `count`, population `ddof=0`)** is required. `gis_tools.py:331,343-345` divides `nodata_share` by the **entire cropped bounding box**, whereas `rastervector.blood:59` divides by **interior polygon pixels**. `gis_tools.py:332` emits `{"error": ...}` for disjoint polygons vs `band_statistics()` emitting `0.0`s for empty zones (while unused `geospatial_core.gis.zonal_statistics()` at `gis.py:303-336` emits `None`!).
        7.  **GeoMind security gap:** `libs/geoagent/src/geoagent/tools/gis_tools.py:85-87` (`_resolve`) does `p if p.is_absolute() else ctx.workspace_dir / p` with zero `.resolve()`, `is_relative_to()`, or symlink rejection!
        8.  Blood does not support Windows; Capillary must always remain optional with Python fallback.

--------------------------------------------------------------------------------

## Goals & Non-Goals

### Goals
*   Execute Plans 0, 1, 2, and (if chosen) 3 in separate, reviewable commits obeying `AGENTS.md` (never mixing `libs/` with `server/`/`apps/`).
*   Make `apps/studio` usable on day one on a fresh workspace (create/archive collections, build/rebuild index, complete `SettingsView`, live diagnostics, zero `409` boot errors, zero fake `kilo-auto/free`, mobile RTL & desktop EN fit, keyboard/a11y compliance).
*   Make Compose startup succeed cleanly on `127.0.0.1` via `podman compose`, cut Docker context and gateway image size measurably, drop compiler/tests/`root` from the runtime gateway image, and add nginx compression + security/CSP headers.
*   Evaluate Capillary fairly against both current `geo_zonal_stats` **and** a clean single-pass Python `rasterize` baseline before adding a native subprocess dependency.

### Non-Goals
*   Multi-tenant SaaS, billing, SSO, or scaling past `uvicorn --workers 1`.
*   OS-level sandbox for generated LLM code (`AGT-01`), METRIC physics overhaul (`RS-02/03/05`), `geolearn` pickle removal (`ML-01`), or Lite chat-first route (`ADR 0005` Phase P5).
*   Replacing NumPy vectorized math, `rio-tiler`, or STAC fetching with Capillary.
*   Porting `Bucket 3` `apps/web` routes (`OverviewPage`, `SetupModal`, `EvalPage`, `FarmsPage`, `EntitiesPage`) into Studio's main navigation.

--------------------------------------------------------------------------------

## Author Decisions Required (Unranked Options)

No option is ranked or marked as default. Answer all six before implementation begins.

### Decision 1 — Canonical JS Package Manager for `apps/studio`
*   **Option 1A — Standardize on `pnpm` (`pnpm@10.34.9`):** Install `pnpm` locally (or via `corepack`), delete untracked `apps/studio/bun.lock`, keep `pnpm-lock.yaml` and `apps/studio/Dockerfile:6`, and update `AGENTS.md` + `.agents/rules/wsl-openspec.md` to say `pnpm` for `apps/studio`.
    *   *Trade-offs:* Matches existing `package.json`, `pnpm-lock.yaml`, `Dockerfile`, and CI.
    *   *Failure condition:* Requires installing `pnpm` on hosts that currently only have `bun`.
*   **Option 1B — Standardize on `bun`:** Commit `apps/studio/bun.lock`, remove `pnpm-lock.yaml`, switch `apps/studio/Dockerfile:6` and CI to `oven/bun`, and keep `AGENTS.md` + `.agents/rules/wsl-openspec.md` as-is.
    *   *Trade-offs:* Works directly with the host's installed `bun` and speeds up installs.
    *   *Failure condition:* Requires updating CI and Dockerfile and verifying `oven/bun` compatibility with `vite-plugin-singlefile` and `vitest` jsdom.

### Decision 2 — Docker Compose Bind & Auth Mode (`UI-02`)
*   **Option 2A — Loopback-only single-user alpha (no hardcoded `GEOMIND_AUTH=off`):** Keep `GEOMIND_BIND=0.0.0.0` **inside** the `gateway` container (required for `nginx proxy_pass http://gateway:8000`), publish **host ports** only as `127.0.0.1:5174:80` and `127.0.0.1:8000:8000` (or omit publishing `8000` externally), set `GEOMIND_ALLOW_INSECURE_BIND: ${GEOMIND_ALLOW_INSECURE_BIND:-1}` and `GEOMIND_AUTH: ${GEOMIND_AUTH:-}` (so setting `GEOMIND_API_TOKEN` actually enables auth instead of being overridden!), and document LAN/server token setup.
    *   *Trade-offs:* Minimal change, fixes Compose crash and internal networking safely.
    *   *Failure condition:* Unsafe if a user changes host `ports:` to `0.0.0.0` without removing `GEOMIND_ALLOW_INSECURE_BIND` and setting tokens.
*   **Option 2B — Token-gated Docker default + Studio auth UI (using `fetch` SSE, no query tokens):** Require both `GEOMIND_API_TOKEN` and `GEOMIND_ADMIN_TOKEN` in Compose, add session-only Bearer token prompt/storage in `apps/studio/src/lib/api.ts` (including `store.tsx` direct fetches, `streamAgentChat` fetch-SSE, `transformRequest` for MapLibre tiles, and `403` UX for non-admin tokens), and replace `EventSource` with a `fetch()`+`ReadableStream` SSE client (never query-string tokens, which leak into logs/history).
    *   *Trade-offs:* Closes `UI-02` for remote/shared deployments.
    *   *Failure condition:* Expands Plan 1/2 scope into auth/SSE/tile/image preview plumbing and adds first-run friction for local single users.

### Decision 3 — Dark Mode Palette in `apps/studio`
*   **Option 3A — Add semantic dark palette (`.dark` + `@custom-variant dark`) + toggle in `SettingsView`.**
    *   *Trade-offs:* Restores `apps/web` `ThemeToggle.tsx` parity for low-light desk work.
    *   *Failure condition:* Doubles EN/FA/mobile visual QA screenshot surface while P0 functional bugs are being fixed.
*   **Option 3B — Defer dark mode to a follow-up `unslop-anything` pass.**
    *   *Trade-offs:* Smaller diff, faster alpha verification.
    *   *Failure condition:* Studio remains light-only in alpha.

### Decision 4 — `server/Dockerfile` Build Targets
*   **Option 4A — Single `slim` runtime image (default deps only, incl. `rio-tiler`, `sqlite-vec`, `onnxruntime`, `data_engine` base deps).**
    *   *Trade-offs:* One Dockerfile target to build and test; drops `build-essential`, `curl`, `geomemorytest`, `geoagent/tests`, and `root`.
    *   *Failure condition:* Optional heavy extras (`geomemory[docs,vision,opendataloader]`, `data_engine[sar]` GDAL) require a custom image.
*   **Option 4B — Dual targets (`slim` default + `full` optional adding `docs`, CPU-only `torch` `vision`, `opendataloader`, and `sar`/GDAL).**
    *   *Trade-offs:* Reproducible opt-in path for full RS/vision workflows without bloating `slim`.
    *   *Failure condition:* Two build targets to maintain and verify (`podman build --target slim` and `--target full`).

### Decision 5 — Capillary Scope (`Plan 3`)
*   **Option 5A — Python-first baseline benchmark only (no Capillary edits or integration yet):** Benchmark current `geo_zonal_stats` (`rio_mask` loop) vs single-pass Python `rasterize` + `geospatial_core.gis.zonal_statistics()` vs Capillary `ndvi-zonal` as-is (using `BLOOD_TOOLCHAIN=0.0.23` or `local`).
    *   *Trade-offs:* Zero cross-repo risk; tests whether a 20-line Python fix captures most of the speedup first.
    *   *Failure condition:* Cannot measure per-feature `zonal` CSV parity on Capillary until Plan 3 adds the `zonal` command.
*   **Option 5B — Upstream Capillary fixes + benchmark + optional GeoMind integration via `CAPILLARY_BIN` (no binary baked into Docker yet):** Fix all listed Capillary blockers (commit & push in `/home/mahdi/Dev/blood/Projects/capillary`), run head-to-head benchmarks against both Python baselines, and integrate into `geo_zonal_stats` only if the Go gate passes.
    *   *Trade-offs:* Validates Capillary on real GeoMind workloads without baking a pre-alpha local binary into Docker.
    *   *Failure condition:* Docker users must install/mount `capillary` separately to get acceleration.
*   **Option 5C — Same as 5B, plus SHA-256-verified per-arch Capillary binary bundled into `server/Dockerfile`.**
    *   *Trade-offs:* Out-of-the-box Linux Docker acceleration (~600 KB).
    *   *Failure condition:* Requires a pinned CI release artifact per `TARGETARCH` (cannot `COPY` from outside build context `.`) and ties GeoMind releases to pre-alpha Blood `0.0.25`.

### Decision 6 — `R1` Landing Order
*   **Option 6A — Execute Plan 0 first (4 separate per-package commits matching `AGENTS.md`) before Plans 1–3.**
    *   *Trade-offs:* Clean diffs, satisfies `AGENTS.md`, easy rollback per library.
    *   *Failure condition:* Local commits recorded immediately (unpushed until requested).
*   **Option 6B — Defer committing until author reviews Plans 0–2 diffs together** *(requires explicit exception to `AGENTS.md`'s single-concern staging workflow).*

--------------------------------------------------------------------------------

## Detailed Plans (Independent Sequenced Scopes)

### Plan 0 — Land Verified `R1` Fixes (4 Commits)
Exact verified paths (no other files staged):
1.  **Commit 1 (`libs/geolearn`):** `libs/geolearn/pyproject.toml`, `libs/geolearn/src/geolearn/{cache,edge,persistence,training_pipeline,user_settings,versioning}.py` (7 files).
2.  **Commit 2 (`libs/data_engine`):** `libs/data_engine/tests/test_physics_inputs.py` (1 file).
3.  **Commit 3 (`server` + `tests`):** `server/tests/{conftest,test_eval,test_farms,test_fourth_pass_gateway,test_ops,test_secrets_env_allowlist,test_workspace}.py`, `tests/integration/conftest.py` (8 files).
4.  **Commit 4 (`apps/studio`):** `apps/studio/src/lib/{api,api.test}.ts`, `apps/studio/src/test/agent-rail.test.tsx` (3 files).
5.  Lockfile action per Decision 1 (`bun.lock` deleted under 1A, or committed with `pnpm-lock.yaml` removed under 1B).

### Plan 1 — `apps/studio` Alpha UX, `SettingsView`, `unslop-anything`, & Minimal Backend Prerequisite Fixes
*(Sub-split commits: `libs/geomemory`, `server`, `apps/studio`. Add an OpenSpec delta under `openspec/changes/` if changing persistent contracts such as async `/index/build`.)*

**Backend prerequisites (separate `libs/geomemory` and `server` commits):**
1.  `libs/geomemory/src/geomemory/core/models.py:175`: Change default `llm_model_id` from `"kilo-auto/free"` to `""` (empty until configured).
2.  `libs/geomemory/src/geomemory/services/doctor.py:132-141,172,217,228`: Support `"custom"` (same OpenAI-compatible HTTP check as `"api"`), fix `"llamacpp"` (vs `"llama-cpp"`), handle `"hashing"`/`"llama-cpp"` in `model_available`, and ensure `probe_llm_reachability()` respects `ws.settings.offline` (no outbound probe when offline).
3.  `server/src/geofront_api/routers/workspace.py:349-355`: Move `if raw.get("persist_secrets") is True: raise GeoFrontError(400)` **before** `ws.update_settings(**changes)`.
4.  `server/src/geofront_api/routers/index.py:66-92`: Move `_auto_download_fallback` + `build_index`/`rebuild_index` out of synchronous `write_lock` into a background `JobManager` job returning `202 {job_id}` (respects `AGENTS.md` invariant 9), OR explicitly reject inline HF download on `/index/build` and require `/models/download` first.
5.  `server/src/geofront_api/routers/doctor.py:61-82`: Emit explicit `ok: bool | None` (never missing/`false` when unconfigured) and expose optional capability flags (`has_vision`, `has_opendataloader`, `has_qdrant`, `has_lancedb`) so `SettingsView` gates unshipped backends honestly.

**Studio UI (`apps/studio` — record baseline first with `node /home/mahdi/.agents/skills/unslop-anything/scripts/record.js apps/studio/src`):**
*   `apps/studio/index.html:11`: Remove ignored `frame-ancestors 'none'` from `<meta>` CSP (moved to nginx header); keep `connect-src 'self' ws: wss:`.
*   `apps/studio/src/index.css`: Remove CSP-blocked Google Fonts `@import`; add `@media (prefers-reduced-motion: reduce)` for `.pulse-dot`; reset `letter-spacing: 0` under `[dir="rtl"]`; add `.dark` + `@custom-variant dark` semantic palette only if Decision 3A.
*   `apps/studio/src/components/ui.tsx`: Add `as="group"` prop on `<Field>` (`<div role="group">` + `<span>` for multi-button/multi-input fields); drop `uppercase tracking-wide` on `Field` labels; change `Progress` `transition-all` to `transition-[width]`; add `role="switch"`, `aria-checked`, `focus-visible` ring, and `transition-transform` on `Toggle` (`:112-119`); add `:focus-visible` support to `inputCls` (`:99`); use `<bdi dir="ltr">` inside `Mono` (`:95-97`).
*   `apps/studio/src/lib/i18n.ts`: Add matched `en`/`fa` keys (strict parity, proper Persian ZWNJ) for Collections create/archive, Index build/rebuild, full `SettingsView` + `Advanced`, `Close workspace`, `Test LLM`, `Rerun diagnostics`, `ADMIN_DEPS` `403` messages, and Theme (if 3A). Clean hardcoded middle-dot JSX subtitles in `ResourcesView.tsx:69`, `TrainingView.tsx:41,45`, `KnowledgeView.tsx:167`, `SettingsView.tsx:13,30,45`.
*   `apps/studio/src/lib/types.ts` & `apps/studio/src/lib/api.ts`:
    *   Add typed `WorkspaceSettingsDto`, `ModelHubEntry`, `LlmDoctorProbe`, and `EnvOverrides` (separate from `WorkspaceSettings`: `HF_ENDPOINT`, `HF_HOME`, `GEOMEMORY_EMBEDDING_ROOT`).
    *   Reuse existing `closeWorkspace()` (`api.ts:857-859`) — do NOT duplicate.
    *   Add `del()` helper using `readJson` (also migrate `deleteRoiRemote` at `:714`).
    *   Add `createCollection`, `archiveCollection`, `buildIndex`, `rebuildIndex`, `listModels`, `downloadModel` (handle both `200 already_downloaded` and `202 {job_id}` union!), `downloadVisionModel`, `getEnvOverrides`, `setEnvOverrides`, `probeLlmDoctor`.
    *   Fix `getDoctor()` (`api.ts:768`) to preserve `null` instead of coercing missing `ok` to `false`.
    *   Fix `hitToPassage()` (`api.ts:446`): confirm whether gateway populates `locator.file` / `path` / `filename`, split basename with `/[\\/]/`, fallback `"segment"`.
    *   (Only if Decision 2B): Add Bearer token header helper, `fetch()`-based SSE client, MapLibre `transformRequest`, and `403` handling across `api.ts` and `store.tsx`.
*   `apps/studio/src/lib/store.tsx`:
    *   Type `GET /workspace` `settings` with `WorkspaceSettingsDto` (fixes `Record<string, string>` mismatch at `:241`).
    *   Replace `llmUrl` `"Kilo API"` fallback (`:246`) with `w.llm_api_base_url ?? ""`.
    *   Gate the 6 `require_workspace()` calls in `refreshLive()` (`collections`, `index/manifest`, `assets`, `feedback/candidates`, `models/versions`, `rois`) on `workspaceStatus === "open"` while keeping `getHealth()` outside the gate; add `workspaceStatus` to `useEffect` deps; clear workspace-scoped state on close.
    *   Scope `"Layer registered in map tree"` toast (`:457`) strictly to `.tif`/`.tiff`/`.geojson` (case-insensitive); emit a plain `"Ingested: <name>"` toast for `.txt`/`.pdf`/`.csv`.
    *   Add `closeWorkspaceAction`, reuse `openWorkspace()` in `setWorkspace` (`:567`), and reconcile `workspace.settings.language` with `localStorage.getItem("gm.lang")`.
*   `apps/studio/src/components/Topbar.tsx`: Make flex items shrink-safe (`min-w-0`, `whitespace-nowrap`), collapse search/secondary pills cleanly at narrow widths so `1440px` EN and `390px` mobile FA RTL never clip `EN|فا` or `AgentRail` toggle, restore `:focus-visible` ring on workspace button, place `Close workspace` inside `FirstRunDialog` when opened from an open workspace.
*   `apps/studio/src/components/FirstRunDialog.tsx`: Pass `onClose` to `Modal` when `workspaceStatus === "open"`, replace `D:\RS\Data` (`:80`) and `D:\RS\Data\karkheh-2026` (`:86`) with cross-platform hints noting paths must stay inside `GEOMIND_WORKSPACE`, and add `Close workspace` button when open.
*   `apps/studio/src/components/AgentRail.tsx`: Add mobile close button (`md:hidden`), show `"—"` when `llmModel` is empty (`:194`), add `aria-label` + focus ring on `<textarea>`, hide `"Save as playbook"` whenever `m.degraded` OR error caveats exist, drop `uppercase tracking-wide` (`:210,293,344,363`).
*   `apps/studio/src/components/CommandPalette.tsx`: Add `aria-label` + `:focus-visible` ring, drop `uppercase tracking-wide` (`:108`).
*   `apps/studio/src/components/ProviderPicker.tsx`: Store/abort click `AbortController` on unmount (`:243`), call `refreshWorkspace()` alongside `refreshLive()` in `applyModel()` (`:104`), clarify `POST /providers` (register named) vs `POST /providers/connect` (quick URL connect), show active model banner, format API errors, keep session-only key notice.
*   `apps/studio/src/views/SettingsView.tsx`: Group into *Workspace* (`name`, `language`, `offline`, path, `Close workspace`), *LLM & Providers* (`ProviderPicker` + `grounding_threshold`), *Embeddings & Index* (canonical `embedding_provider` + `onnx_model_name`/`st_model_name`, server-reported `space_id`, scan + HF download with offline guard and re-index warning), *Appearance* (language, density, optional theme), collapsible *Advanced* (`batch_size` `1..1024`, `thread_count` `1..128`, `llm_context_window` `1024..2000000`, plus capability-gated `vision_path`, `vector_backend`, `pdf_parser`, and `HF_ENDPOINT`/`HF_HOME`/`GEOMEMORY_EMBEDDING_ROOT` clearly labeled as process-local overrides), and *Gateway* status. Explicit form Submit with validation bounds and `403` admin feedback; keep `persist_secrets` disabled and documented.
*   `apps/studio/src/views/ResourcesView.tsx`: Add inline Create Collection form (`name` `1..200`, optional `description`, auto-select + refresh both lists) and Archive action (with confirmation + selected-collection reset); add Build/Rebuild Index actions (handling `202` job or sync result per Plan 1 backend step 4); replace raw delete modal (`:274-295`) with shared `Modal.tsx` and drop hardcoded `(demo)` (`:282`); fix `em-dash` (`:135`), `placeholder-label`, and `uppercase tracking-wide` table header.
*   `apps/studio/src/views/KnowledgeView.tsx`: Add `break-all` on `<Mono>{passage.id}</Mono>` (`:101`), add `aria-label` + `:focus-visible` on search input, replace `<Sparkles />` with `Search`, remove `uppercase tracking-wide` in `Gauge` (`:24`) and `caveats` (`:276`), use `<Field as="group">` on date range (`:204`).
*   `apps/studio/src/views/OpsView.tsx`: Add `Rerun diagnostics` + `Test LLM connection` (`/doctor/llm?test=true`, displaying `reachable`/`latency_ms`/`status_code`/`error` and `403` admin errors), keyboard-accessible job rows (`tabIndex={0}` + `Enter`/`Space`), synthesize fallback stage/status lines from `selected.steps`/`status`/`progress` when `logs` is empty, drop `uppercase tracking-wide` (`:86`).
*   `apps/studio/src/views/TrainingView.tsx` & `AcquireView.tsx`: Add `aria-label` on `TrainingView.tsx:53,78,118,124,126` and `AcquireView.tsx:249`; use `<Field as="group">` on `AcquireView.tsx:222`; replace hardcoded `CPU · 4 threads` badge (`TrainingView.tsx:46`) with server `thread_count` or remove it.
*   `apps/studio/src/components/MapCanvas.tsx` & `MapView.tsx`: Run a focused reproduction spike on `MapCanvas.tsx:246-320` for why newly saved ROI polygons did not paint immediately (check `isStyleLoaded()` + `"roi"` GeoJSON source update + `"Noto Sans Regular"` glyph 404s at `:317`); drop `uppercase tracking-wide` (`MapView.tsx:61,159`).
*   **Tests (with `// @vitest-environment jsdom` per `vite.config.ts:27-30`):** `apps/studio/src/lib/store.test.ts` (refreshLive gating, toast scoping), `apps/studio/src/test/topbar.test.tsx`, `resources-view.test.tsx`, `settings-view.test.tsx`, `ops-view.test.tsx`, `knowledge-view.test.tsx` (filename fallback + `break-all`), `agent-rail.test.tsx` (mobile close + hide playbook on error bubbles).

### Plan 2 — Lightweight, Fast Docker & Compose Hardening
1.  **`.dockerignore` (root)** (Create): Exclude `.git`, `node_modules`, `dist`, `workspace*`, `Workspaces`, `.env*`, `*.db`, `*.sqlite*`, `*.gguf`, `*.onnx`, `*.pt`, `*.pth`, `models/`, `venv/`, `.venv/`, `__pycache__`, `*.pyc`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.gstack`, `.zvec-grep`, `docs`, `plans`, `tests`, `*.egg-info`, `.DS_Store`. *(Do NOT exclude `apps/web` in root ignore — `docker-compose.yml` uses `context: apps/web` for the reference profile.)*
2.  **`apps/studio/.dockerignore`** (Create): Exclude `node_modules`, `dist`, `bun.lock` (if Decision 1A), `src/test`, `*.test.*`, `.env*`.
3.  **`libs/geospatial_core/pyproject.toml`** (Modify): Add `[tool.setuptools.packages.find] where = ["src"]` so non-editable wheel builds include the package (verify wheel contents).
4.  **`server/Dockerfile`** (Modify):
    *   `builder` stage (`python:3.12-slim`): install all 6 local `libs/*` + `server` in one multi-path `pip install --prefix=/install` (or wheelhouse `--find-links`), removing duplicate manual `matplotlib`/`pystac-client`/`planetary-computer` lines (`:36`); add `build-essential` only if wheel check proves a dependency compiles from source. (Verify `podman build` BuildKit `--mount=type=cache` support on `podman 6.2.1`.)
    *   `slim` runtime stage (`python:3.12-slim`): copy `/install` -> `/usr/local` (or `/opt/venv` added to `PATH`), **remove** stale `ENV PYTHONPATH=...` (`:50`), install only minimal runtime libs if `ldd` requires them (`libgomp1`, `libstdc++6`), drop `curl`, `build-essential`, `libs/geomemory/geomemorytest`, and `libs/geoagent/tests`. Create non-root `useradd -m -u 10001 geomind` with writable `HOME=/home/geomind`, `HF_HOME=/workspace/.cache/hf`, `MPLCONFIGDIR=/tmp/mpl`, `ENV GEOMIND_WORKSPACE=/workspace`, `USER geomind`. Verify imports of `rio_tiler`, `rasterio`, `onnxruntime`, `sqlite_vec`, `matplotlib` in-image.
    *   Optional `full` stage (only if Decision 4B): extend `slim` with `geomemory[docs,vision,opendataloader]` using CPU-only PyTorch index URL and `data_engine[sar]` (GDAL).
    *   Optional `capillary` copy (only if Decision 5C): fetch SHA-256-verified per-`TARGETARCH` release binary inside `builder` (never out-of-context `COPY` from `/home/mahdi/...`).
5.  **`apps/studio/Dockerfile`** (Modify): Switch package manager only if Decision 1B; add BuildKit cache mount (verify under `podman 6.2.1`); in `nginx:1.27-alpine`, enable `gzip` with `gzip_types` **excluding `text/event-stream`**; place shared security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and exact HTTP `Content-Security-Policy`: `default-src 'self'; script-src 'self' 'unsafe-inline' blob:; worker-src blob:; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' ws: wss:; media-src 'self' blob:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'`) in an `/etc/nginx/snippets/security-headers.conf` **included in every `location` block that sets `add_header`** (avoids nginx's `add_header` drop rule); keep `proxy_buffering off`, `X-Accel-Buffering: no`, `proxy_read_timeout 3600s`, `client_max_body_size 500m` for `/api/`.
6.  **`docker-compose.yml`** (Modify): Align ports/env with Decision 2 (`gateway` keeps `GEOMIND_BIND=0.0.0.0` internally; host `ports:` bind `127.0.0.1`; pass-through `${GEOMIND_AUTH:-}` never hardcoded `off`), replace `curl` healthcheck with Python stdlib `urllib.request.urlopen(f"http://127.0.0.1:{os.environ.get('GEOMIND_PORT','8000')}/health")`, add container limits (`mem_limit`, `pids_limit`, `cap_drop: [ALL]`, `no-new-privileges:true`), and document named-volume `uid 10001` migration in `docs/product/DEPLOYMENT.md`.
7.  **`docs/product/DEPLOYMENT.md`** (Modify): Document `podman compose` / `docker compose`, `uid 10001` volume ownership fix for upgrades, LAN/token setup, and (only if Plan 3 Go gate passes) `GEOMIND_USE_CAPILLARY`.

### Plan 3 — Capillary Evaluation & Optional `geo_zonal_stats` Accelerator (Separate Track)
**Step 0 — Fix GeoMind's own Python baseline & security seam FIRST (independent of Capillary):**
1.  Fix `libs/geoagent/src/geoagent/tools/gis_tools.py:85-87` (`_resolve()`): enforce `.resolve()`, `is_relative_to(workspace_dir.resolve())`, and symlink rejection.
2.  Fix `geo_zonal_stats` `nodata_share` denominator (`gis_tools.py:331,343-345`: currently cropped bounding box, not interior polygon pixels), reconcile empty vs disjoint polygon row format against `lowest_mean_first`, and reuse `geospatial_core.gis.zonal_statistics()` (`gis.py:303-336`) if appropriate.
3.  Benchmark **single-pass Python `rasterio.features.rasterize` + NumPy** against current `rio_mask` per-polygon loop on `512x512` (10 polys), `2000x2000` (500 polys), `4000x4000` (2000 polys), plus a `20–100` polygon band and a small-area-on-large-raster case.

**Step 1 — Capillary Upstream Fixes in `/home/mahdi/Dev/blood/Projects/capillary` (only if Decision 5B/5C):**
1.  `workspace.blood:3`: Raise toolchain pin from `0.0.23` to `0.0.25` (required by host `blood 0.0.25` minimum pin `0.0.24`). Verify `std.json` availability in `0.0.25` before coding the parser.
2.  `pkg/geotiff/geotiff.blood`: Resolve `BigTiffUnsupported` (`:14`) vs `magic == 43` (`:164`) vs `README.md`; propagate `ModelTransformation` `m[1]`/`m[2]`/`m[4]` into `grid.Affine` (or reject non-zero rotation/shear at parse time); fix `NaN` nodata and non-finite pixel masking (`:492`); replace `-999999.0` sentinel (`:253`) with `Option<f64>` error return; check `TIFFTagLocation == 0` / `Count` and `3072` vs `2048` precedence + `GTRasterTypeGeoKey=1025`; fix `1u64 << 64` (`:352`); bounds-check `offsets[]`, sparse COG tiles (`count == 0`), and unknown `sample_format`; enforce max image dimensions and IFD tag count caps (OOM DoS guard).
3.  `pkg/geojson/geojson.blood`: Replace byte-indexed substring scan (`:16-18`) with proper UTF-8-safe JSON feature parser keeping `properties[id_field]` (default `poly_{idx}` when missing/non-string), exterior ring + **holes**, `Polygon` and `MultiPolygon`, and strict UTF-8 validation; escape strings in `write_rings`.
4.  `pkg/array/array.blood` & `pkg/rastervector/rastervector.blood`: Add `std` (true **Welford online recurrence** `mean`/`m2`/`count`, Chan's merge if parallel, population **`ddof=0`**) plus linear-interpolated `p05`/`p95` (requires retaining per-zone valid values, or explicitly document dropping `p05`/`p95` as a breaking CSV change); add hole subtraction; guard negative/out-of-bounds indices and zero pixel sizes; reject non-zero rotation/shear or south-up (`pixel_height > 0`); match GDAL `all_touched=False` boundary tie-breaking.
5.  `pkg/cli/main.blood`: Report all errors to **stderr** with nonzero exit code (including `read_grid` failures, invalid UTF-8, unsupported TIFF/rotation/CRS); fix `bench-zonal-heavy` (`:140` `"polygons":500` -> `5000`); add `--version` JSON output; add `capillary zonal [--band 1] [--id-field NAME] [--nodata VAL] [--expected-epsg CODE] -- <raster.tif> <polygons.geojson>` (reconcile `docs/API.md:102-109`), emitting valid JSON (escaped strings, `null` for non-finite) matching GeoMind's row schema: `{"schema_version": 1, "rows": [{"id": ..., "count": ..., "min": ..., "max": ..., "mean": ..., "std": ..., "p05": ..., "p95": ..., "nodata_share": ...}]}` (or `{"id": ..., "error": ...}` for disjoint polygons; `count: 0, nodata_share: 1.0, mean: null` for all-nodata — matching Step 0 contract).
6.  Update `/home/mahdi/Dev/blood/Projects/capillary/python/capillary/__init__.py` (`zonal()`), `docs/API.md`, `docs/BENCHMARK-2026-12-26.md`, and oracle tests against Rasterio/NumPy.

**Step 2 — Head-to-Head Benchmark & Go/No-Go Gate:**
*   Reproducible script measuring **end-to-end warm Python** (including `rasterio.open` pre-flight CRS/rotation/BigTIFF checks, GeoJSON CRS check, subprocess spawn, stdout JSON parse, CSV write, `lowest_mean_first` sort, **peak RSS**) vs both Python `rio_mask` loop and single-pass Python `rasterize`, median of 7 runs across: `512x512` (10 polys), `2000x2000` (20, 50, 100, 500 polys), `4000x4000` (2000 polys), small-area-on-large-raster, plus edge cases (nodata `-9999`/`NaN`, holes, MultiPolygon, all-nodata, Persian UTF-8/quoted `farm_id`, RFC 7946 CRS mismatch, rotated TIFF).
*   **Go gate:** Integrate into `geo_zonal_stats` only if Capillary is `>= 2x` faster than the **best Python baseline** (including single-pass `rasterize`) at the measured `(polygon_count, raster_pixels, covered_area_fraction)` envelope **and** matches Rasterio/NumPy within `1e-6` (`mean`/`min`/`max`/`std`/`p05`/`p95`), exact `count`, and exact `nodata_share`.

**Step 3 — GeoMind Seam (only if Go gate passes):**
*   Create `libs/geospatial_core/src/geospatial_core/capillary_accel.py` and export from `libs/geospatial_core/src/geospatial_core/__init__.py` (`AGENTS.md` invariant 2).
*   Exact signature: `run_zonal_stats(raster_path: Path, polygons_path: Path, *, allowed_roots: Sequence[Path], id_field: str = "farm_id", expected_epsg: int | None = None, nodata: float | None = None, timeout_s: float = 60.0, max_stdout_bytes: int = 32 * 1024 * 1024) -> list[dict[str, Any]] | None`.
*   Guards: `sys.platform == "win32"` returns `None`; canonical `allowed_roots` containment on both paths; `--` before positional args; `shell=False`; minimal env allowlist (`PATH`, `LC_ALL=C.UTF-8` — verify Blood UTF-8 handling); `start_new_session=True` + process-group kill on timeout; `RLIMIT_AS` memory cap; strict JSON schema validation + `schema_version == 1`.
*   `GEOMIND_USE_CAPILLARY`: `off` = always Python; `auto` (default if Go gate passes) = use Capillary when inside measured win envelope, fall back to Python on `None`; `on` = attempt Capillary regardless of crossover threshold, still failing closed/falling back on missing binary, unsupported raster/CRS, or nonzero exit with explicit warning log (never silent wrong stats).

--------------------------------------------------------------------------------

## Verification Plan

*   **Plan 0 & Backend (`UNIT | INTEGRATION`):**
    *   `PYTHONPATH=libs/geodomain/src:libs/geospatial_core/src:libs/geomemory/src:libs/geoagent/src:libs/geolearn/src:libs/data_engine/src:server/src /home/mahdi/micromamba/envs/geo/bin/pytest server/tests tests/integration libs/geolearn/tests libs/data_engine/tests libs/geospatial_core/tests libs/geoagent/tests -q` (document expected 3 `rio_tiler` baseline failures until `rio-tiler` is installed in `geo` env).
    *   `ruff check` across touched packages and `mypy --strict` on changed `libs/` and `server/` files.
    *   `openspec validate consolidate-geomind-products --strict` (plus any new delta spec added for async `/index/build`).
*   **Plan 1 (`apps/studio`, `UNIT | E2E-REAL-BACKEND`):**
    *   Using the Decision 1 runner (`pnpm` or `bun`): `check && test && build`.
    *   `node /home/mahdi/.agents/skills/unslop-anything/scripts/detect.js apps/studio/src --platform web --json` (compare vs baseline `45` hits) and `node /home/mahdi/.agents/skills/unslop-anything/scripts/record.js --check apps/studio/src`.
    *   Fresh Playwright/Chromium `E2E-REAL-BACKEND` screenshots (`1440x900` EN, `1440x900` FA RTL, `390x844` mobile FA RTL, plus dark mode if Decision 3A) verifying `0` `pageerror`, `0` pre-workspace `409`s, `0` CSP console errors, visible ROI polygon after save, working collection create/archive, index build, full `SettingsView`, live LLM probe, and mobile `AgentRail` close button.
*   **Plan 2 (Docker / `podman 6.2.1`):**
    *   `podman compose config`, `podman build --target slim -t geomind-gateway:slim -f server/Dockerfile .` (and `--target full` if 4B), `podman build -t geomind-studio:slim -f apps/studio/Dockerfile apps/studio`.
    *   Record build context size, wall time, `podman images`, `podman history`; verify `whoami` == `geomind`, verify `libs/geoagent/tests`, `libs/geomemory/geomemorytest`, `gcc`, and `curl` are absent from runtime image; run end-to-end `podman compose up` smoke test on a fresh volume (workspace create -> upload -> SSE `/api/v1/events` through nginx -> `rio-tiler` tile -> HTTP `Content-Security-Policy` and `gzip` check excluding `text/event-stream`).
*   **Plan 3 (Capillary, conditional on Decision 5):**
    *   In `/home/mahdi/Dev/blood/Projects/capillary`: `blood check && blood test && blood lint && blood build cli.main --release --opt s -o capillary`.
    *   Run mock-subprocess unit tests (`test_capillary_accel.py`: timeout/PG kill, malformed/`NaN` JSON, env secret exclusion, `allowed_roots` escape, `win32`, `off`/`auto`/`on`) + `pytest.mark.skipif` live oracle parity tests + 7-run median benchmark report (with peak RSS, checksums, and binary size).

--------------------------------------------------------------------------------

*Drafted and Goldfish-reviewed with EGM*
