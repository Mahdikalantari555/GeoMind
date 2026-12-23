---
trigger: always_on
---
# Package Manager & OpenSpec Workflow Rules

1. **Environment & Commands:** Follow the root [AGENTS.md](../../AGENTS.md) for the active host environment (`micromamba` `geo` env, `PYTHONPATH` fallback, and CI `geospatial` env notes).
2. **JS/TS Package Manager Precedence:** Prefer `bun` first, `pnpm` second (only if a repo requires pnpm), and `npm` last.
3. **Specification-Driven Workflow:** Follow OpenSpec (`openspec/`) for proposals, validation (`openspec validate <name> --strict`), task tracking (each change's `tasks.md`), and archiving. Single-lib changes live under `libs/<name>/openspec/changes/`; cross-lib, server, and studio changes live under root `openspec/changes/`.
