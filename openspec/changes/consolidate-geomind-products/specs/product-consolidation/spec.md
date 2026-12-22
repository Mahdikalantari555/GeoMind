# Product consolidation requirements

## ADDED Requirements

### Requirement: Single product and shared execution plane

GeoMind SHALL be the sole maintained product repository and source of truth for project, conversation, Agent, memory, job and artifact behavior. The Studio and Lite experiences SHALL use the same Gateway and Agent execution plane.

#### Scenario: Same task from both experiences
- **WHEN** a user submits an equivalent remote-sensing request from Studio and Lite within the same project
- **THEN** both requests use the same Agent API, tool policy, project scope and artifact registration contracts
- **AND** the resulting jobs and artifacts are visible from either experience subject to project permissions.

### Requirement: Reduced Lite web experience

The GeoMind web application SHALL provide a reduced chat-first experience with map and output-layer visibility. It SHALL omit advanced Studio administration controls while preserving the same project and conversation identity.

#### Scenario: Inspect a generated raster
- **WHEN** the Agent completes a supported raster operation in Lite
- **THEN** the result is registered through the shared artifact/layer contract
- **AND** the Lite map can display the result without a separate backend or storage record.

### Requirement: Shared Agent and provider semantics

Studio and Lite SHALL use the same Agent runtime and configured LLM provider/model settings. The LLM SHALL NOT be the authority for tool permissions, filesystem access, network access or approval decisions.

#### Scenario: Provider selected in Studio
- **WHEN** a user changes the provider/model configuration in Studio
- **THEN** subsequent Lite requests use the same effective project/server configuration
- **AND** secret values are never returned to either client.

### Requirement: Secure generated-code execution

Generated code SHALL execute only inside an OS-isolated sandbox with explicit workspace inputs, run-scoped outputs and bounded resources. The sandbox SHALL deny network access by default and SHALL fail closed when required isolation is unavailable.

#### Scenario: Code attempts host access
- **WHEN** generated code attempts to read an unmounted host path, secret environment variable or disallowed network destination
- **THEN** the operation is denied and recorded as a policy failure
- **AND** no successful artifact is registered.

### Requirement: Scoped, user-manageable memory

The system SHALL distinguish conversation context, project memory, user memory, research knowledge and execution experience. Durable memory SHALL be inspectable and manageable by the user, and retrieval SHALL enforce scope server-side.

#### Scenario: Cross-project retrieval
- **WHEN** a request searches project memory or project documents
- **THEN** the retrieval service SHALL restrict results to the active project's authorized scope
- **AND** SHALL NOT widen scope based on LLM-provided collection names.

### Requirement: Durable and observable execution

Long-running Agent work SHALL expose stable run/job identifiers, ordered lifecycle events, progress, approval state and terminal status. Clients SHALL recover state after refresh or reconnect.

#### Scenario: Client reconnects
- **WHEN** a client disconnects during a running job and later reconnects
- **THEN** it can retrieve authoritative current job/run state and replay available events
- **AND** duplicate event delivery does not duplicate tool side effects.

### Requirement: Technical output validation

Geospatial outputs SHALL pass applicable structural and numerical validation before being registered as completed artifacts. Technical validation SHALL be distinguished from scientific validation.

#### Scenario: Missing CRS metadata
- **WHEN** an output requires a CRS but the generated file has missing or invalid CRS metadata
- **THEN** registration as a completed geospatial artifact is rejected or explicitly marked invalid
- **AND** the Agent reports the validation failure.

### Requirement: Safe Lite repository retirement

GeoMindLite SHALL NOT be archived until in-scope capabilities have a verified GeoMind destination and any required workspace/project migration path has passed checksum and restore tests.

#### Scenario: Retirement gate
- **WHEN** the product owner reviews the final retirement checklist
- **THEN** all required feature parity, data migration, documentation and release gates are evidenced
- **AND** the source repository remains available as historical reference after archival.
