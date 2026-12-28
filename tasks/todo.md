# GeoMind — Phase 2 TODO (user-defined GeoAI features)

> Phase 1 (real acquisition loop + training routes + studio wiring) is done
> and tested — see `openspec/changes/add-scene-data-gateway` and
> `openspec/changes/add-studio-training-lab`.
>
> **This list is intentionally app-level:** before each item is built, the
> owner decides the exact application/domain (which crops, which regions,
> which report formats). Nothing here is spec'd yet — each item becomes an
> openspec change when picked up.
>
> **Spine locked 2026-11-21: the data-sovereign agent** — answers cite or
> abstain, data never leaves the machine, feedback becomes training. The
> end criterion is published numbers: see
> `openspec/changes/publish-agent-baseline`. The GeoAI features below serve
> this spine; the METRIC ETa pilot is its demo case study.

## 🔎 GeoAI differentiators (the "real GeoAI" layer)

- [ ] **Vision search on the map** — use the sleeping OlmoEarth/ONNX
      embeddings in `geomemory` (`vision` ingest path + `search_images`) as
      a Studio feature: pick a parcel/tile → "find scenes/tiles similar to
      this". Needs: tiles-to-embedding bridge + a Studio view.
      → headless bridge spike DONE (tile granularity, `scripts/vision_search_spike.py`,
      ADR 0003); Studio view deliberately deferred — see ADR for prerequisites.
      → owner decision: which embedding granularity (scene vs tile)? → tile, per spike.
- [ ] **Change detection & time series per parcel** — NDVI/EVI seasonal
      series from ingested scenes (`geospatial_core` zonal stats exist);
      anomaly alerts when a parcel drops below its seasonal median.
      → owner decision: which index thresholds + alert routing (UI badge?
      agent mention? report?)
- [ ] **Parcel report generator** — one-click PDF per farm/ROI: layer
      snapshots, cited QA answers, ETa/NDVI trend, learned-model prediction
      with confidence. Builds on provenance chain.
      → owner decision: report language (fa/en), branding, delivery channel
- [x] **True-color composite tiles** — stack downloaded bands (red/green/
      blue) into an RGB tile render (extend `_render_tile` or pre-compute a
      composite at download time) so map layers look like imagery, not
      single-band previews. (Composite tile route + Studio RGB editor in
      `studio-product-completion`.)
- [x] **Live agent chat in Studio** — stream the real gateway
      `/agent/chat` (SSE) with tool cards, like `apps/web` already does;
      replace the scripted AgentRail playbook responses. (`ship-and-measure-agent`.)
- [x] **COG optimization post-download** — convert fetched bands to COG
      with overviews so tile serving is fast on large scenes. (`sentinel1-and-scene-fetch`.)

## 🚢 Deliverable/startup hardening

- [ ] **Studio e2e (Playwright)** — the 60-second demo as a test: draw ROI →
      search → download (fake fetcher) → layer renders → ask → cite → train.
      (Manual live `E2E-REAL-BACKEND` smoke script passed on `25253a0` with 0
      errors/CSP/409s; CI-automated 60s demo test still pending.)
- [ ] **Multi-workspace sessions** — implement per
      `openspec/changes/design-multi-workspace-gateway` when the first pilot
      needs two concurrent projects on one gateway.
- [ ] **Packaging & release story** — Docker Hub image for gateway+studio,
      PyPI publishes for the six libs, docs site (CHARTER/VISION as landing).
      (Slim non-root `geomind-gateway:slim` `1.06 GB` + `geomind-studio:slim`
      `51.8 MB` + loopback `docker-compose.yml` landed in `f3c190b` and passed
      live Podman smoke tests; registry publish + PyPI + docs site remain.)
- [ ] **Demo workspace seeding** — one command that opens a workspace,
      ingests `sample/` data, and prints the demo script.
- [ ] **LLM onboarding flow** — local-GGUF download path & richer wizard in
      Studio Settings. (`ProviderPicker`, `SettingsView` overhaul, live
      `/doctor/llm?test=true` probe, and clearing fake `"kilo-auto/free"`
      default landed in `637d4e1`/`a8a67e8`/`4079d4a`.)

## 🧹 Known smaller debts (from the debt paydown session)

- [ ] geomemory: 3 pre-existing Windows test failures (CLI dashboard check,
      lance backend, olmoearth multichannel) — environment-specific.
- [ ] data_engine: `test_init_custom` asserts `/tmp/cache` literal —
      Windows path (pre-existing).
- [ ] geomemory mypy --strict: ~46 pre-existing errors in untouched files
      (CI currently gates on changed-files only) — worth a cleanup change.
- [x] `qa-manual.html` removed from root (legacy GeoFoundation QA manual;
      superseded by `docs/qa/` per-pass reports + `scripts/qa/`; recoverable
      from git history).
- [x] `sample/sasmple.qmd` renamed to `sample/sample.qmd`. NOTE: delivered
      spec `sample-pipeline` still references `sample/sasmple.geojson`, which
      no longer exists — spec drift, fix in a separate change.
- [ ] openspec spec-sync debt: Studio capability deltas were archived
      unsynced (no `studio-*` main specs exist: studio-agent-rail,
      studio-map-layers, studio-frontend, and the superseded svelte app's
      shell/acquire/roi/onboarding) + `app-presentation` delta unsynced
      (frozen web app). Sync in a dedicated change only if Studio contracts
      need spec coverage.

## 🔜 Future work — Alpha → Beta / Release Roadmap (added 2026-12-28)

> Single-user alpha hardening (`bun`, `apps/studio` UX/Settings/RTL/a11y,
> `MapCanvas` ROI fix, slim non-root Docker/Podman images, `gis_tools`
> `_resolve()`/`nodata_share` fixes, and live `E2E-REAL-BACKEND` verification)
> landed in `bded3ec..f598a0d`. Items below are deferred follow-ups.

### Security & physics (remaining Wave 1 P0/P1 findings)

- [ ] **`RS-02/03/05` (`libs/data_engine`)** — METRIC calibration, LST,
      Monin-Obukhov stability, and NoData scaling fixes.
- [ ] **`ML-01` (`libs/geolearn`)** — remove `pickle` model persistence and
      replace with safe serialization.
- [ ] **`AGT-01` (`libs/geoagent`)** — OS-level isolation / fail-closed
      `cli_runner` for generated code execution.
- [ ] **`UI-02` (`apps/studio`)** — Bearer-token auth UI for remote/LAN
      deployments using `fetch()`+`ReadableStream` SSE (no query-string tokens)
      and MapLibre `transformRequest`.
- [ ] **`UI-05` (`apps/studio`)** — single SSE multiplexer for gateway event
      streams.

### Performance & technical debt

- [ ] **Lift `scikit-learn<1.10` cap (`libs/geolearn`)** — migrate off
      `PassiveAggressiveClassifier` (removed in `scikit-learn 1.10.0`), then
      remove the cap in `libs/geolearn/pyproject.toml` (`57341d2`) and the
      duplicate pin in `server/Dockerfile`.
- [ ] **Windowed single-pass `geo_zonal_stats` (`libs/geoagent`)** — replace
      the per-polygon mask loop in `gis_tools.py` with windowed
      `rasterio.features.rasterize` + NumPy (~2.9–3.0× speedup, zero new deps;
      pad window bounds with `floor`/`ceil`, not `round_offsets()`).
- [ ] **Async `/index/build` & `/rebuild` (`server/`)** — convert inline
      `build_index`/`rebuild_index` into `202 {job_id}` background jobs
      (HF downloads already run outside `write_lock`, `216186c`).
- [ ] **Live asset deletion in `ResourcesView.tsx`** — wire delete action for
      live gateway assets once supported (currently gated on `!a.live`).
- [ ] **`libs/geodomain/pyproject.toml`** — add explicit
      `[tool.setuptools.packages.find] where = ["src"]` to match the other 5
      libs (auto-discovery works today).
- [ ] **Typing & test baselines** — clean up 51 pre-existing `server mypy
      --strict src/` errors, `libs/geomemory/tests/unit/test_lance_backend.py`
      (`:110`), `fitz` deprecation warning (`use pymupdf`), and install
      `rio-tiler` + `sqlite-vec` in the local `geo` micromamba env (both are
      already included in `geomind-gateway:slim`).
- [ ] **Capillary re-evaluation (currently NO-GO)** — revisit
      `/home/mahdi/Dev/blood/Projects/capillary` only after upstream adds fast
      windowed GeoTIFF decoding (current `geotiff.read_band` is 8–10× slower
      than `rasterio`/`libtiff` and unwindowed, 47× slower on small AOIs),
      raises `workspace.blood` from `0.0.23` to `>=0.0.24`, implements Welford
      `ddof=0` + `p05`/`p95` + hole subtraction + UTF-8 JSON parser + `zonal`
      CLI (stderr + nonzero exit), and beats single-pass Python `rasterize`
      by `>=2×`.

### Product UX & packaging follow-ups

- [ ] **Dark mode in `apps/studio`** — semantic `.dark` palette
      (`@custom-variant dark`), toggle in `SettingsView`, plus EN/FA/mobile
      visual QA pass (deferred per Decision 3B).
- [ ] **Lite chat-first route (`apps/studio`)** — implement per ADR 0005
      (`consolidate-geomind-products` Phase P5).
- [ ] **Optional `full` Docker target (`server/Dockerfile`)** — add
      `geomemory[docs,vision,opendataloader]` (CPU-only PyTorch) and
      `data_engine[sar]`/GDAL if full RS/vision/PDF workflows are needed in
      containers; also explore trimming `slim` (`1.06 GB`, `931 MB` Python
      wheels).
- [ ] **Studio micro-polish** — shorten placeholder truncation inside
      `FirstRunDialog` `max-w-md` input and tighten BiDi order on mixed
      English/Persian suggestion pills in `AgentRail`.
