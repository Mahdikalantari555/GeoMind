# Design: GeoMind product consolidation

## Current constraints

GeoMind's root instructions establish:
- apps consume only the FastAPI Gateway;
- the gateway composes public library facades;
- one active workspace and one SQLite writer per process;
- one Uvicorn worker;
- long operations are background jobs and clients receive SSE events;
- secrets are read through server/runtime configuration and never returned;
- OpenSpec is the required feature-change process.

GeoMind's primary app is `apps/studio`; `apps/web` is frozen. GeoMindLite main and its open draft PR #2 have a separate Python/FastAPI and React stack. PR #2 is not merged and must be inspected as an independent source.

## Target design

### Frontend
Use `apps/studio` as the single web application. Introduce a Lite presentation mode/route that reuses the existing map, Agent chat, project state, API client and layer components. Studio-only admin screens remain available in Studio mode. Avoid a second frontend build unless the audit proves a deployment constraint that cannot be met by route-level composition.

### Backend
Do not port GeoMindLite's Agent Core, database, job registry or gateway as parallel services. Map each user-visible behavior to existing GeoMind public APIs and fill only verified gaps through OpenSpec changes.

### Runtime
Use the GeoMind Agent loop and Tool Registry. Tools remain official and typed. Generated code runs in a separate OS-isolated sandbox. Policy checks and approval requirements are evaluated by server code, never delegated to the LLM.

### Persistence
Retain GeoMind workspace and GeoMemory storage as the system of record. Define a migration adapter for Lite projects only after schemas are compared. Import is non-destructive, checksum-verified and writes to a new or explicitly selected destination.

### Memory
Keep conversation history, user/project memory, document knowledge and execution experience separate. Reuse GeoMemory for document retrieval/citations and adapt Lite's reviewable memory UX where necessary. Server-side scope filters are mandatory.

### Remote sensing
Use `libs/data_engine` and `libs/geospatial_core` as the canonical processing stack. Audit optical/SAR/time-series/change-detection behavior before adding tools. Outputs are registered as artifacts and layers.

### Deployment
Support local and user-managed server profiles. Preserve one active workspace per gateway instance and single-writer SQLite behavior. Server exposure requires authentication, TLS/reverse proxy, CORS allowlist and secret management.

## Migration sequencing

1. Audit current GeoMind and Lite main/PR separately.
2. Establish capability matrix and shared contracts.
3. Close runtime/security gaps.
4. Harden RS processing and artifacts.
5. consolidate memory and knowledge.
6. Add Lite web mode in Studio.
7. implement import/export and verify local/server deployments.
8. Archive Lite only after owner-approved parity gate.

## Failure handling

- If OS-level sandboxing is unavailable, generated-code execution fails closed.
- If a job cannot be resumed safely after restart, mark it interrupted; never mark it complete.
- If source data is incomplete, return explicit missing-data status and do not create a successful artifact.
- If scientific reference data is unavailable, report technical validation only.
- If Lite data cannot be migrated losslessly, preserve source repository/workspace and provide an explicit export path.

## Risks

The highest risks are security boundary changes, persistence/schema migration, job lifecycle changes and duplicated frontend state. These are separate implementation changes and require targeted regression tests.
