# ADR 0005: Consolidate GeoMindLite into GeoMind

- **Status:** Accepted
- **Date:** 2026-12-23
- **Decision owners:** Product owner
- **Related:** `docs/product/`, `openspec/changes/consolidate-geomind-products/`

## Context

GeoMind and GeoMindLite evolved as separate repositories with overlapping Agent, gateway, workspace, data acquisition, raster analysis, map and conversation capabilities. Maintaining both creates duplicate execution paths and increases the chance of behavioral and security drift.

GeoMind already provides the monorepo structure, public library facades, FastAPI gateway, GeoMemory, GeoAgent, data engine and primary Studio application. GeoMindLite contains a simpler chat/map experience and additional UX/runtime work, including an open draft PR #2 that is not merged into its main branch.

The product owner selected one product/repository with a full Studio experience and a reduced chat-first web experience.

## Decision

1. GeoMind is the sole maintained product repository and system of record.
2. GeoMindLite is a migration source; its repository will be archived only after parity, data migration and acceptance gates pass.
3. Studio remains the full analysis and Agent administration environment.
4. Lite becomes a reduced web experience inside GeoMind, focused on chat, map and output layers.
5. Both experiences share the same frontend application foundation where practical, Gateway API, Agent runtime, project model, job system, tools, memory and artifact contracts.
6. GeoMind's existing libraries and public facades are preferred over copying Lite's parallel backend.
7. Only official GeoMind tools are in scope. No public API/SDK or third-party plugin marketplace is introduced.
8. Local and user-managed server deployment are supported, preserving the current single-workspace/SQLite single-writer model. Multi-tenant SaaS is out of scope.
9. Existing supported workflow/playbook save and rerun is retained; graphical workflow authoring is deferred.
10. Immediate work hardens current capabilities rather than expanding the feature catalogue.

## Consequences

### Positive

- One implementation of Agent semantics, security policy, memory and job execution.
- Less duplicated maintenance and more consistent user experience.
- A clear product boundary between simple chat/map use and advanced Studio controls.
- A migration path that can preserve useful Lite UX without importing its entire stack.

### Negative / costs

- A migration project is required; Lite features are not automatically available in GeoMind.
- Some PR #2 changes require careful adaptation to GeoMind's current persistence and job model.
- Workspace and conversation migration must be designed and verified before repository retirement.
- The Studio frontend may need a new Lite mode and responsive layout.

## Alternatives considered

- **Keep two independent products:** rejected because it preserves duplicate Agent/backend responsibilities.
- **Create a third shared-core repository:** rejected because GeoMind already contains the appropriate libraries and gateway.
- **Copy Lite backend into GeoMind:** rejected because it creates parallel implementations of existing services.
- **Merge PR #2 wholesale into GeoMind:** rejected; it targets a different backend and persistence contract and is still a draft PR.

## Risks and safeguards

- Data loss: backup/import/export and checksum gates before retirement.
- Security regression: port behavior, not assumptions; verify OS-level sandbox and authorization.
- Feature loss: evidence-backed capability matrix and parity acceptance.
- Architecture drift: single API/runtime invariant and contract tests.
- Premature retirement: archive only after owner-visible final checklist.

## Revisit when

Reconsider only if one of the following changes materially: multi-tenant hosting becomes a requirement, a separate client needs independent release cadence, or the monorepo can no longer enforce the shared API/runtime contracts.
