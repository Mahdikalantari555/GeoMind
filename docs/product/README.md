# GeoMind Product Consolidation Blueprint

**Status:** Approved product direction; implementation not started.  
**Decision date:** 2026-12-23  
**Baseline:** GeoMind `main` at `80957f2535e0cecae58b4b6df3b0a187152e82c3`; GeoMindLite `main` at `87bd6fcc2570f9b3d2aedc7ab32cb533e3e85ee2`, plus draft PR #2 at `0c8de9ab969b97f1182f76cf039f1c8046a7edcc`.

This directory records the approved product direction and the plan to consolidate GeoMindLite into GeoMind. It is a target-state blueprint, not a claim that the target has already been implemented or that every existing capability has passed a deep code audit.

## Reading order

1. [Product vision](PRODUCT_VISION.md)
2. [Target architecture](TARGET_ARCHITECTURE.md)
3. [Capability audit baseline](CAPABILITY_AUDIT.md)
4. [Consolidation plan](CONSOLIDATION_PLAN.md)
5. [Agent runtime](AGENT_RUNTIME.md)
6. [Sandbox and security](SANDBOX_SECURITY.md)
7. [Memory and research knowledge](MEMORY_AND_KNOWLEDGE.md)
8. [Remote-sensing engine](REMOTE_SENSING_ENGINE.md)
9. [Data and artifacts](DATA_AND_ARTIFACTS.md)
10. [Product UX](PRODUCT_UX.md)
11. [Deployment](DEPLOYMENT.md)
12. [Testing strategy](TESTING_STRATEGY.md)
13. [Roadmap and acceptance gates](ROADMAP.md)

The architectural decision is recorded in [ADR 0005](../adr/0005-geomind-product-consolidation.md). The implementation-facing OpenSpec change is in `openspec/changes/consolidate-geomind-products/`.

## Authority and drift policy

- Existing code, tests, current OpenSpec specifications and ADRs describe the **current state**.
- This blueprint describes the **approved target direction**.
- Where target and current state differ, do not silently treat the target as implemented. Create or update a scoped OpenSpec change, implement it, verify it, then update the current-state docs.
- The root `docs/ARCHITECTURE.md`, `docs/CHARTER.md`, `docs/SPEC_SERVER.md` and library specs remain authoritative for current contracts until their relevant changes are implemented and archived.
- No GeoMindLite code is to be deleted or its repository archived until migration and parity gates in this blueprint pass.

## Scope discipline

The immediate objective is reliability and completion of existing features. Graphical workflow designers, plugin marketplaces, public SDK/API commitments, multi-agent orchestration, SaaS multi-tenancy and unrelated new product surfaces are explicitly deferred.
