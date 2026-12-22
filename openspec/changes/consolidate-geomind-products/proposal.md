# Consolidate GeoMindLite into the GeoMind product

## Why

GeoMind and GeoMindLite have overlapping Agent, project/workspace, data, processing and map capabilities. Maintaining parallel backends and execution paths creates avoidable maintenance and security drift. GeoMind already owns the core libraries, Gateway and primary Studio application.

The product owner has decided that GeoMind is the sole product and repository. The useful Lite experience should become a reduced chat-first web mode inside GeoMind, sharing the same Agent, memory, projects, jobs, tools and artifacts.

## What changes

- Establish Studio and Lite as two presentation modes over the existing GeoMind Gateway and Agent runtime.
- Consolidate project/conversation/job/artifact contracts on GeoMind's existing persistence and public library boundaries.
- Selectively port useful Lite behavior, including first-run simplicity, durable run visibility/replay, cancellation and approval UX where GeoMind lacks equivalent behavior.
- Preserve configurable multi-provider LLM selection.
- Harden official tools and generated-code sandboxing.
- Strengthen project/user memory and research-document retrieval controls.
- Prioritize Optical, SAR, time series and change detection correctness.
- Define local and user-managed server deployment without adding SaaS multi-tenancy.
- Retire GeoMindLite only after feature parity and data migration gates pass.

## Non-goals

- No new third repository or duplicated backend.
- No graphical workflow designer, multi-agent orchestration, plugin marketplace or public SDK/API.
- No multi-tenant SaaS or native desktop delivery.
- No broad new RS modality beyond the approved initial scope.
- No repository archival or destructive data migration in this planning change.

## Compatibility

Existing GeoMind API and workspace contracts remain authoritative until a separately reviewed implementation change updates them. Lite data migration must be backward-readable or provide a documented export/import path. The current single-workspace, single-writer gateway invariant remains.

## Success criteria

- Both experiences use one Gateway and Agent runtime.
- Lite can chat, observe progress and inspect map outputs without Studio administration complexity.
- Project, conversation, job, memory and artifact state is shared.
- Tool and code execution obey one server-enforced security policy.
- RS acceptance scenarios are deterministic and reproducible.
- GeoMindLite is not archived until all required data and behavior have a verified destination.
