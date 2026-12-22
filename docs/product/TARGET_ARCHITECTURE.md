# GeoMind — Target Architecture

## 1. Architectural decision

Consolidate the product into the existing GeoMind monorepo. GeoMind is the only maintained product repository. GeoMindLite becomes a migration source and is archived only after its selected functionality has been ported, verified and documented.

Do not create a third repository or duplicate the Lite backend inside GeoMind.

## 2. Target topology

```text
                 GeoMind Web Application
          ┌──────────────────┴──────────────────┐
          │                                     │
   Studio experience                     Lite experience
   full administration                   chat + map + outputs
          │                                     │
          └──────────────────┬──────────────────┘
                             │
                    FastAPI Gateway
                      /api/v1 only
                             │
                     Agent Runtime
           ┌─────────────────┼─────────────────┐
           │                 │                 │
      Planner/LLM       Tool Registry     Code Sandbox
           │                 │                 │
           └─────────────────┼─────────────────┘
                             │
                  Project & Job Services
            ┌────────────────┼─────────────────┐
            │                │                 │
       GeoMemory       Remote Sensing      GIS execution
       + RAG            Data Engine        + validation
            │                │                 │
            └────────────────┼─────────────────┘
                             │
                  Workspace persistence
              SQLite + SHA-256 object store
                  files / runs / artifacts
```

The diagram is a responsibility model, not a mandate to create new packages. Reuse current modules and public facades unless a measured boundary problem justifies a change.

## 3. Repository mapping

| Current component | Target responsibility |
|---|---|
| `apps/studio` | Shared React/MapLibre application hosting Studio and Lite experiences |
| `apps/web` | Frozen reference only; no new product features |
| `server/` | Sole HTTP gateway and composition root |
| `libs/geoagent` | Agent loop, typed tools, playbooks and provider integration |
| `libs/geomemory` | Workspace knowledge, retrieval, citations, feedback and memory persistence |
| `libs/data_engine` | Optical/SAR scene acquisition and remote-sensing processing |
| `libs/geospatial_core` | Reusable raster/vector/spatial primitives |
| `libs/geodomain` | Domain contracts and shared types |
| `libs/geolearn` | Existing learning/feedback capabilities; retain only where current product contracts require them |

The actual dependency graph must be checked before moving responsibilities. Apps consume only the Gateway API. The Gateway consumes public library facades. Libraries do not import upward.

## 4. Application modes

Studio and Lite are presentation modes, not independent clients with separate business logic.

- Both use the same authenticated API, project identity, conversation model, job records, tool manifest, artifacts and memory.
- Lite hides advanced administration and exposes the minimum controls needed to chat, see execution progress and inspect map outputs.
- Studio exposes full project, provider, knowledge, diagnostics and advanced analysis surfaces.
- No API endpoint or tool is duplicated solely for Lite.

## 5. Execution architecture

The Agent chooses between:
1. A registered tool with a typed schema and declared permissions.
2. A generated-code task executed in a separate sandbox with explicit filesystem, network, resource and time policy.

The planner may choose the method, but the policy engine—not the LLM—decides whether an operation is permitted or requires approval.

Long tasks use the existing durable job model and SSE event stream. A job has an owner workspace, status, progress, timestamps, bounded result metadata, sanitized error code and artifact references. The UI must recover state from the server after refresh/reconnect.

## 6. Memory architecture

Memory is separated by scope and purpose:
- Turn/session context: immediate conversation state.
- Project memory: project-specific facts, choices, AOI and workflow context.
- User memory: explicitly useful preferences that apply across projects.
- Research knowledge: ingested documents and their retrievable, citable segments.
- Execution experience: summaries of prior tool/workflow outcomes, errors and successful parameters.

These are not interchangeable collections. Retrieval must apply scope filters and permissions. Experience is not promoted into durable user/project memory without an explicit, reviewable policy.

## 7. Data architecture

The workspace remains the system of record:
- SQLite for metadata, conversation/run/job state and references.
- Content-addressed objects for immutable file content.
- Workspace-scoped run directories for temporary and generated outputs.
- Registered artifacts with SHA-256, type, CRS/spatial metadata where applicable, provenance and validation summary.

Do not introduce a data lake, remote database or new storage engine as part of this plan.

## 8. Deployment architecture

One codebase supports:
- Local deployment: gateway and web app run on the user's machine, workspace stored locally.
- Server deployment: gateway and web app run on a user-managed server, workspace stored on that server.

The existing single-active-workspace and SQLite single-writer invariant remains. A server instance is not a multi-tenant SaaS service. Public exposure requires explicit authentication, TLS/reverse proxy, configured CORS and workspace isolation.

## 9. Architectural constraints

- No second Agent loop in Lite.
- No direct frontend-to-library imports.
- No unrestricted subprocess or shell access from the LLM.
- No implicit access to arbitrary host paths.
- No network egress from sandbox unless an allowlisted policy grants it.
- No silent fallback to mock/demo data in a production user flow.
- No claim of scientific validity based only on successful execution.
