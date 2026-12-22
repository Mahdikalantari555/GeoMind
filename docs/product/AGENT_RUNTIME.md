# GeoMind Agent Runtime

## Purpose

Provide one reliable conversational Agent for both Studio and Lite. The Agent interprets the user's request, inspects project context, chooses a registered tool or a generated-code task, obtains required approvals, executes work, validates technical outputs and returns concise results with artifact references.

## Turn lifecycle

1. **Receive:** validate request, identity, project/workspace, conversation and client mode.
2. **Context:** load only permitted conversation history, project state, selected layers/AOI, memory and retrieved research sources.
3. **Plan:** produce a bounded structured plan. Plans describe intended actions, inputs, outputs, dependencies and approval needs; they do not expose private chain-of-thought.
4. **Select execution:** prefer a typed official tool. Use generated code only where no suitable tool exists and the request can be safely isolated.
5. **Policy check:** validate tool schema, project scope, filesystem/network permissions, resource budget and approval policy outside the LLM.
6. **Execute:** run synchronously only for short bounded work; submit long work to durable jobs.
7. **Observe:** emit lifecycle, tool, approval, progress, warning and terminal events.
8. **Validate:** check output existence, schema, CRS, grid, dimensions, nodata, ranges, checksums and provenance as applicable.
9. **Persist:** save conversation turn, ToolRun, job state and artifact metadata transactionally where possible.
10. **Respond:** summarize what ran, data and parameters used, output paths/layers, validation status, warnings and next actionable step.

## Execution choice

### Registered tools

- Are the default execution route.
- Must have stable names, typed JSON schemas, validation and bounded inputs.
- Declare required permissions, side effects, estimated resource class and output types.
- Return structured results and registered artifacts rather than arbitrary host paths.
- Are versioned and covered by unit/integration tests.

### Generated code

- Is permitted only through the sandbox service.
- Receives an explicit task input contract and selected workspace inputs.
- Must not receive provider credentials, gateway secrets, arbitrary host environment or unrestricted filesystem access.
- Uses approved libraries and APIs; no shell interpolation or dynamic plugin loading.
- Network access is disabled by default and granted only to named, allowlisted destinations for a justified operation.
- Runs under CPU, memory, process-count, disk and wall-clock limits.
- Produces outputs only inside a per-run output directory.
- Has stdout/stderr size limits and sanitized error reporting.

## LLM provider behavior

- Provider and model are user-configurable in Studio; Lite exposes a simple provider/model selector backed by the same settings contract.
- API keys are secret values: never stored in conversation, prompts, logs, artifacts or frontend persistence.
- Provider capability discovery is best-effort and must show a useful failure state.
- Provider switching must not silently change the selected model or discard unsaved configuration.
- Tool calling, streaming and cancellation differences are handled by provider adapters; the runtime owns consistent semantics.

## Recovery and budgets

- Bound maximum iterations, tool calls, token/context usage, wall time and per-tool resource use.
- Retry only transient/recoverable failures. Validation errors require corrected inputs; permission failures require approval or refusal; deterministic processing failures may use one bounded repair attempt.
- Every retry is a new auditable attempt linked to the original run.
- Cancellation is idempotent and cooperative for child jobs; terminal states cannot be resurrected.
- On process restart, recover durable queued/running jobs according to their actual resumability. Never mark an interrupted operation successful.
- If no safe recovery exists, report the incomplete state and preserve partial artifacts with explicit status.

## Event contract

The event stream must expose stable identifiers and ordered events for:
- run accepted and lifecycle transitions;
- assistant text deltas;
- plan summary (not private reasoning);
- tool start/end and bounded structured results;
- approval required/approved/rejected/expired;
- child-job progress;
- warnings and validation summaries;
- cancellation and terminal completion/failure.

Clients must tolerate duplicate delivery, reconnect, replay and out-of-order network arrival using run/event IDs and sequence numbers.

## Conversation and project continuity

Conversations belong to a project/workspace and can be resumed. Context from previous conversations is retrieved only when relevant and within the project's access scope. The user can start a fresh conversation without losing project files or durable memory.

## Acceptance

- Both interfaces use the same API and produce the same run/artifact records.
- A streamed turn can be interrupted, refreshed and recovered without duplicate tool side effects.
- Tool and generated-code routes obey the same policy boundary.
- A failed execution cannot be reported as a successful artifact.
- The user can inspect the run timeline and understand what happened without seeing private chain-of-thought.
