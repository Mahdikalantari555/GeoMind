# GeoMind Capability Audit — Baseline and Verification Register

## Audit status

**This is a repository-level baseline, not a completed deep implementation audit.** The inventory below uses the current GeoMind and GeoMindLite default-branch documents, source files previously identified, recent commit metadata and GeoMindLite PR #2 metadata/diff. A capability marked "present" means evidence of an implementation exists; it does not certify correctness, completeness, security or real-data behavior.

The next engineering phase must inspect source paths, run tests and record evidence before changing any status to verified.

## Repository state

| Repository | Ref | State observed |
|---|---|---|
| GeoMind | `main` `80957f2` | one branch, no open PRs; monorepo and primary Studio app |
| GeoMindLite | `main` `87bd6fc` | web/backend delivered; desktop runtime explicitly deferred |
| GeoMindLite PR #2 | `feat/workspace-shell-panels` `0c8de9a` | draft/open/unmerged, 51 changed files; additional UX/runtime work |

GeoMind's root `AGENTS.md` identifies `apps/studio` as primary and `apps/web` as frozen reference. It also specifies one FastAPI API surface, one active workspace, one SQLite writer and one Uvicorn worker. These constraints are part of the baseline, not optional implementation details.

## Capability inventory

| Capability | GeoMind evidence | Lite evidence | Initial disposition | Verification still required |
|---|---|---|---|---|
| Map-first web application | `apps/studio`, MapLibre, live AgentRail | `web/`, MapLibre | Reuse Studio; add Lite mode | Browser and accessibility tests |
| Agent chat | `libs/geoagent`, `/agent/chat` SSE | independent Agent Core and stream adapter | GeoMind runtime is canonical | tool loop, abort, retries, persistence |
| Multiple LLM providers | ProviderPicker and provider registry commits | provider adapter | Keep GeoMind provider abstraction | credential lifecycle, model discovery and switching |
| Typed official tools | GeoMind Tool Registry and GIS tools | separate built-ins and plugins | Keep official GeoMind tools; no user plugins | schema validation, permission and sandbox tests |
| Generated code sandbox | Existing tool/path guard evidence is not proof of OS isolation | constrained skills and execution paths | Harden GeoMind; do not copy Lite runtime | process isolation, filesystem/network limits, resource limits |
| Project/workspace | GeoMind workspace and active workspace API | Default Project in PR #2; workspace storage in main | Preserve GeoMind workspace contract; port useful first-run UX | backup/restore, path policy, multi-project constraints |
| Durable Agent runs/jobs | GeoMind job registry and SSE exist | PR #2 adds durable runs, replay and cancellation | Reuse GeoMind job system; port missing lifecycle guarantees | restart/replay/cancel race tests |
| Approval flow | GeoMind has authorization/security concepts; exact Agent approval parity not yet verified | PR #2 adds explicit operation approvals | Port/adapt missing approval behavior | authorization boundary and expiry tests |
| Activity timeline | ToolRun audit and live AgentRail exist | PR #2 has per-message timeline | Adapt to GeoMind event and ToolRun contracts | replay/order and UI recovery |
| Memory | GeoMemory hybrid retrieval, citations, feedback | PR #2 has approved/editable memory UX | Keep GeoMemory; adapt reviewable memory | scopes, consent, update/delete and retrieval correctness |
| Research documents/RAG | GeoMemory ingestion/search/ask and citations | ingest and memory features | Reuse GeoMemory | format coverage, citation resolution, prompt injection |
| Optical acquisition | Data Engine and gateway scene routes | Lite catalog/acquisition | GeoMind canonical | STAC metadata, scaling, coverage, masks and real data |
| SAR acquisition | Sentinel-1 fetchers in recent GeoMind commit history | source repository also has SAR paths | GeoMind canonical | GRD/RTC correctness, orbit metadata, calibration and masks |
| Time series/change detection | Some data and analysis paths exist; exact feature coverage not established | time-series extraction and raster analysis in Lite | Inventory and harden before port | temporal alignment, missing observations, test references |
| GIS raster/vector analysis | geospatial_core and geoagent GIS tools | analysis service primarily raster | Reuse GeoMind primitives | CRS, geometry validity, nodata, output format |
| Workflow save/rerun | GeoMind playbooks exist | constrained Skills and run history | Keep existing playbooks; adapt UX only | persistence/versioning and reproducibility |
| Lite chat + map + outputs | no separate Lite mode established in Studio baseline | current web UI and PR #2 | Implement as Studio presentation mode | E2E parity |
| Local deployment | documented dev and Docker workflows | browser app + local gateway | Reuse GeoMind | clean install and upgrade |
| Server deployment | Docker single-box and auth config documented | gateway deployment path | Reuse GeoMind single-workspace deployment | external TLS/auth/CORS hardening |
| GeoTIFF/COG | raster processing and tile routes | raster output paths | standardize and verify | COG layout, metadata and checksum |
| GeoPackage | not confirmed as an end-to-end first-class output | not confirmed as first-class | add only through existing data contracts | interoperability test |

## PR #2 — migration-source register

PR #2 is not merged into GeoMindLite main. It adds or changes:
- automatic persistent Default Project and legacy path compatibility;
- optional project switching and protection against overwriting active project;
- durable SQLite-backed Agent runs, ordered events, replay and cancellation;
- operation approval lifecycle and sanitized approval summaries;
- per-message Activity Timeline and backend-derived progress;
- approved/editable/disablable/deletable Memory and proposal review;
- responsive Project/Map/Agent layout and persisted panel sizing;
- Layer Manager improvements and acquisition query preview;
- real FastAPI + deterministic mock-LLM Playwright coverage and a base-branch regression job.

Port these behaviors selectively. The PR itself reports that vector symbology remains unsupported and that real MPC archive/user-local-data validation remains user-owned. Desktop sidecar/native GUI runtime verification is explicitly outside the active web scope.

## Required deep-audit record

For each capability, the implementation audit must add:
- exact source files and public entry points;
- relevant OpenSpec spec and any drift;
- tests and exact commands/results;
- known defects, edge cases and security risks;
- real-data evidence versus synthetic/mock evidence;
- target owner module and migration action;
- acceptance criterion and owner.

Use the status vocabulary: `UNASSESSED`, `CODE PRESENT`, `TESTED SYNTHETIC`, `TESTED INTEGRATION`, `REAL-DATA VERIFIED`, `BLOCKED`, `DEFERRED`. Do not use a single "done" label for these distinct evidence levels.
