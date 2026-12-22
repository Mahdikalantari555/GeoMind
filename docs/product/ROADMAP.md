# GeoMind Product Consolidation Roadmap

## Prioritization

The sequence prioritizes correctness and usability of existing functionality. A phase is complete only when its exit criteria are met and evidence is recorded. Calendar estimates are intentionally omitted until the deep audit establishes scope and effort.

| Phase | Priority | Scope | Exit condition |
|---|---|---|---|
| P0 — Deep audit | P0 | source, specs, tests, CI, dependencies, Lite PR #2 | evidence-backed capability matrix and defect register |
| P1 — Core reliability | P0 | Agent, gateway, projects, jobs, SSE, provider handling | regression and integration gates pass |
| P2 — Security and sandbox | P0 | auth, permissions, secrets, path policy, OS isolation, network policy | security acceptance suite passes; fail closed |
| P3 — RS engine hardening | P0 | optical, SAR, time series, change detection, GIS contracts | deterministic and documented real-data scenarios pass |
| P4 — Memory and knowledge | P1 | memory layers, user controls, RAG, citations, injection defense | scope/isolation/citation tests pass |
| P5 — Lite experience | P1 | chat-first mode, map, output layers, progress and approvals | Lite/Studio share state and E2E contracts |
| P6 — Deployment and migration | P1 | local/server install, backup/restore, import/export | clean install, restore and auth tests pass |
| P7 — Lite retirement | P2 | final parity, repository archive and migration docs | no required capability/data remains stranded |

## Work deliberately not scheduled

- graphical workflow/DAG designer;
- multi-agent orchestration;
- plugin marketplace and arbitrary third-party tools;
- public SDK/API commitments;
- multi-tenant SaaS;
- native desktop packaging;
- hyperspectral and broad biophysical retrieval suite.

These are not implied future commitments; they require a separate product decision.

## Definition of ready for a phase

- Dependencies and current-state source evidence are known.
- Existing OpenSpec specs have been read and conflicts resolved.
- Acceptance criteria are testable.
- Security and data migration implications are recorded.
- No unrelated feature work is bundled into the phase.

## Definition of done

- Implementation is complete and reviewed.
- Relevant tests pass and are reported with evidence level.
- Docs/specs reflect actual behavior.
- User data and compatibility are preserved.
- Risks and deferred items are recorded.
- Commit and PR status are verified.
