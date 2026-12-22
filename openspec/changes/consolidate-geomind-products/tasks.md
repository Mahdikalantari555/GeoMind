# Tasks

## Planning baseline
- [x] Record product decisions and non-goals from the approved product questionnaire.
- [x] Inspect GeoMind default branch, root engineering instructions, current architecture/specs and active OpenSpec changes.
- [x] Inspect GeoMindLite main branch and identify open draft PR #2 as a separate migration source.
- [x] Record repository refs and distinguish documented capability from verified implementation.
- [x] Create target architecture, migration sequence and acceptance strategy.
- [ ] Run strict OpenSpec validation in a local environment.
- [ ] Obtain owner review of this planning change before implementation begins.

## P0 — Deep audit
- [ ] Build source-level capability matrix for GeoMind and Lite main/PR #2.
- [ ] Audit provider adapters, tool registry, Agent loop, conversation persistence and context loading.
- [ ] Audit jobs, SSE replay, cancellation, restart recovery and idempotency.
- [ ] Audit authentication, authorization, secrets, CORS, file paths and connector SSRF.
- [ ] Audit generated-code execution and prove OS-level isolation; fail closed otherwise.
- [ ] Audit GeoMemory scopes, user/project memory, document ingestion and citation integrity.
- [ ] Audit optical/SAR acquisition, scaling, masking, time series and change detection.
- [ ] Audit output artifact registration, COG/GeoPackage validity and provenance.
- [ ] Run and record baseline CI, unit, integration and frontend checks.

## P1 — Runtime and security hardening
- [ ] Implement approved gaps through separate OpenSpec changes.
- [ ] Add regression tests before changing persistent or execution contracts.
- [ ] Verify user approval lifecycle and policy enforcement outside the LLM.
- [ ] Verify durable run/job recovery and safe cancellation.

## P2 — Remote-sensing hardening
- [ ] Complete optical/SAR technical validation.
- [ ] Add deterministic time-series and change-detection references.
- [ ] Validate COG and GeoPackage interoperability.
- [ ] Execute separately labelled real-data smoke scenarios.

## P3 — Memory and knowledge
- [ ] Finalize memory scope contracts and user controls.
- [ ] Add reviewable durable-memory promotion where missing.
- [ ] Validate document RAG citations and prompt-injection isolation.

## P4 — Lite experience
- [ ] Implement Lite mode inside apps/studio using the shared API.
- [ ] Add chat, map, output layers, progress and approvals.
- [ ] Verify Studio/Lite state parity and responsive behavior.

## P5 — Deployment and retirement
- [ ] Verify local and server installation, auth, backup and restore.
- [ ] Implement and test Lite workspace export/import if required.
- [ ] Complete owner-visible parity checklist.
- [ ] Archive GeoMindLite only after explicit retirement gate approval.
