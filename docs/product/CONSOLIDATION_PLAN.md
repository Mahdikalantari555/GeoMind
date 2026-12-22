# GeoMind + GeoMindLite — Consolidation Plan

## Objective

Move the selected, useful GeoMindLite user experience and capabilities into GeoMind without carrying over its duplicate backend, runtime or storage architecture. Preserve useful history and provenance. Retire GeoMindLite only after acceptance gates pass.

## Source baseline

- GeoMind main: `80957f2` (2026-11-24).
- GeoMindLite main: `87bd6fc` (2026-12-12).
- GeoMindLite draft PR #2: head `0c8de9a`, base `87bd6fc`; open and unmerged at audit time, 51 files, 5,989 additions and 563 deletions.

PR #2 is a migration source, not part of Lite main. It contains material additions: automatic Default Project, durable Agent runs/event replay, cancellation, approval lifecycle, Activity Timeline, memory review, Skills UI, and responsive/resizable Project/Map/Agent layout. Each must be inspected and selectively ported; do not merge the PR into GeoMind wholesale.

## Migration rules

1. GeoMind remains the destination and source of truth.
2. Port behavior and user value, not duplicate framework or implementation layers.
3. Keep one FastAPI gateway, one Agent runtime, one GeoMemory, one job system and one workspace contract.
4. Preserve data and migration compatibility where a user has existing Lite workspaces; document an export/import path before changing or retiring storage.
5. Do not delete or archive GeoMindLite until all required capabilities have parity and a recoverable migration path.
6. Port only the approved Lite interface: chat, map, project/layer outputs and basic execution progress. Keep advanced administration in Studio.
7. The Lite web mode should be built inside `apps/studio` unless the audit demonstrates a strong reason for a separately built bundle sharing the same UI packages and API. No independent backend.
8. No desktop/Tauri packaging migration is required.

## Phases

### C0 — Baseline and capability inventory
- Record commit SHAs, branches, PRs, workflows, OpenSpec changes and dependency trees.
- Build a capability matrix mapping every Lite capability to GeoMind's implementation.
- Inspect PR #2 separately from Lite main.
- Classify each capability: reuse, port, adapt, replace, defer, reject.
- Verify current behavior in code and tests; do not infer implementation from README claims.

Exit: every in-scope capability has an owner module, source evidence, target module and verification plan.

### C1 — Shared contracts and product boundaries
- Confirm project, conversation, layer, job, artifact and provider contracts.
- Identify schema differences and migration requirements.
- Define Lite/Studio route and state boundaries.
- Define supported server/local deployment profiles.

Exit: architecture decisions and API/data compatibility are documented; no unresolved destructive migration.

### C2 — Runtime reliability and security
- Characterize current GeoMind Agent, Job, SSE, cancellation and retry behavior.
- Audit auth, authorization, path handling, secrets, tool schemas, sandbox isolation and network egress.
- Port only missing reliable behavior from Lite, especially durable run/event lifecycle and user-visible approvals.
- Add regression tests before behavior changes.

Exit: threat model and tests cover critical boundaries; long-running work is observable and recoverable.

### C3 — Remote-sensing capability hardening
- Audit optical and SAR acquisition and processing.
- Verify masking, band mapping, scaling, CRS/grid alignment, NoData and output integrity.
- Test time-series and change detection against deterministic synthetic/reference fixtures.
- Validate real-data paths with documented sample datasets.

Exit: supported workflows meet technical acceptance criteria in REMOTE_SENSING_ENGINE.md.

### C4 — Memory and research knowledge
- Separate conversation context, user memory, project memory, research documents and execution experience.
- Port/adapt approved memory proposal/review UX where missing.
- Verify retrieval scope, deletion/disable semantics, provenance and citations.
- Ensure untrusted retrieved content cannot issue tool instructions.

Exit: memory can be inspected, corrected and scoped; citations resolve to real source material.

### C5 — Lite experience in GeoMind
- Implement chat-first mode in the existing Studio frontend.
- Reuse the live Agent API, map, layer manager, project state and job stream.
- Hide Studio-only controls rather than forking them.
- Add responsive web layouts and accessibility checks.

Exit: same scenarios pass in Studio and Lite with consistent project and artifact state.

### C6 — Deployment, migration and release readiness
- Verify clean local and server deployment.
- Test workspace backup/restore and Lite data import/export if required.
- Run real-data end-to-end acceptance and security regression suite.
- Publish a migration guide and release notes.

Exit: a new user can install GeoMind, configure an LLM, execute a supported RS task and retrieve results without relying on GeoMindLite.

### C7 — GeoMindLite retirement
- Confirm all required capabilities and data migration are complete.
- Mark Lite repository read-only/archive only after explicit final parity review.
- Preserve repository history, final source SHA and migration documentation.
- Do not delete the repository or its history.

## Risk controls

| Risk | Control |
|---|---|
| Two runtimes drift | Single Gateway and Agent API; contract tests |
| Lite PR contains unreviewed behavior | Treat PR #2 as source material; port selectively |
| Workspace data loss | Backup, import/export, checksums and restore tests |
| Sandbox gives generated code host access | OS-level isolation and deny-by-default policy |
| RS output looks plausible but is wrong | Deterministic numeric/reference tests and honest limitations |
| Long jobs vanish on refresh | Durable job/event persistence and replay tests |
| Lite becomes another product fork | One frontend codebase and shared components |
| Scope expands before reliability | Explicit deferred list and phase exit gates |

## Change management

This is a high-impact product/runtime consolidation. Implement through small OpenSpec changes with separate reviews for security, persistent data contracts and product integration. Do not merge risk-bearing changes without review. Documentation in this directory is the planning baseline; implementation must update the current-state specs only when verified.
