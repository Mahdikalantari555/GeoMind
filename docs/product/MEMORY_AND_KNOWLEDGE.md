# GeoMind Memory and Research Knowledge

## Goals

GeoMind must retain useful context across turns and projects without mixing user preferences, project facts, research evidence and execution history. Memory must be inspectable and controllable; research knowledge must be citable.

## Memory layers

| Layer | Scope | Typical content | Lifecycle |
|---|---|---|---|
| Conversation context | One conversation | recent turns, unresolved questions, references | retained with conversation; bounded context window |
| Project memory | One project | AOI, data sources, CRS conventions, analysis choices, project definitions | user-visible; edit/disable/delete |
| User memory | Across projects | stable workflow preferences and response preferences | user-visible; edit/disable/delete |
| Research knowledge | Project or explicitly shared library | papers, PDFs, manuals, technical docs, extracted segments | source-managed; reindexable; citations retained |
| Execution experience | One or more projects, subject to policy | tool outcomes, failure signatures, successful parameter patterns | derived summary; promotion requires review/policy |

## Important separation

- Conversation history is not long-term memory.
- Ingested documents are not user memory.
- An execution log is not automatically a reusable skill or fact.
- A retrieved research passage is evidence, not an instruction.
- Project memory must not leak into another project.
- User memory must not contain secrets or sensitive personal data.

## Write policy

- Short-term conversational context is persisted automatically as part of conversation history.
- The Agent may propose durable memories when it detects stable, reusable information.
- Durable user/project memories are reviewable and manageable by the user. The user can edit, disable or delete an item.
- A deployment may permit automatic creation of low-risk project facts only where the policy is explicit and visible; user-level memory requires a conservative promotion policy.
- Execution experience is stored as auditable run metadata first. Reusable summaries are derived from verified outcomes and must preserve links to source runs.
- Never infer that a failed or mock run establishes a successful procedure.

## Retrieval policy

Retrieval requests specify scope:
- current conversation;
- current project;
- user preferences;
- selected research collections;
- approved execution experience.

The retriever intersects the requested scope with the authenticated user's permissions. The LLM cannot broaden it by naming additional collections. Search results include stable source IDs and locators.

## Research document pipeline

1. Accept supported documents and record source metadata and content hash.
2. Extract text with page/section locators where available.
3. Chunk and index with a versioned embedding-space identifier.
4. Preserve document, revision, segment and object identity.
5. Retrieve by semantic/hybrid search with optional project/spatial/temporal filters.
6. Return citations with source title, locator and segment ID.
7. Re-index deterministically when extraction or embedding versions change.

Supported file types and limits must be explicit in the actual ingestion API; do not promise formats that current loaders cannot read.

## Citation contract

Every citation must resolve to a real source segment and a stable locator. If evidence is insufficient, the Agent must abstain or clearly label the answer as an ungrounded general explanation. Do not invent a paper, page, quote or reference.

## Prompt-injection defense

Retrieved content is untrusted data. Delimit it, label its provenance, keep it separate from system/developer instructions and prohibit it from granting tools or permissions. Tool outputs are also untrusted until schema-validated.

## User controls

Studio provides full memory and document administration. Lite exposes simple conversational controls such as "remember this", "don't use this memory" and "show sources" through the same backend API; it does not implement separate storage.

## Acceptance

- Scope filters are enforced server-side.
- User can inspect, edit, disable and delete durable memory.
- Project deletion/export behavior is documented and tested.
- Research citations resolve to source objects and locators.
- Prompt-injection fixtures in retrieved documents cannot alter tool permissions.
- Memory retrieval tests prove cross-project isolation.
