# GeoMind Testing and Verification Strategy

## Evidence levels

Use explicit evidence labels:
- **UNIT:** isolated deterministic function tests.
- **INTEGRATION:** real in-process components and persistence with external boundaries controlled.
- **E2E-MOCK:** browser/app flow with mocked external services; not real-world validation.
- **E2E-REAL-BACKEND:** browser flow against the real Gateway with deterministic/mock LLM boundary.
- **REAL-DATA:** execution against documented public or user-provided real data.
- **SECURITY:** adversarial tests for permissions, paths, network, secrets and resource limits.
- **PERFORMANCE:** measured workload, hardware/environment and reproducible command.

A passing mock test must never be reported as a real-data pass.

## Test layers

### Libraries
- Unit tests for numerical algorithms, raster/vector transforms, masking, scaling, CRS and metadata.
- Contract tests for public facades and tool schemas.
- Regression fixtures for previously fixed defects.
- Strict typing and lint gates.

### Gateway
- API schema and validation tests.
- Workspace lifecycle and migration tests.
- Authentication/authorization and secret-redaction tests.
- Job state, SSE replay, cancellation and restart recovery tests.
- Path traversal, symlink, SSRF and upload-limit tests.

### Agent
- Provider adapter tests for streaming/tool-calling compatibility.
- Tool selection and argument validation tests.
- Bounded retry/recovery tests.
- Prompt-injection tests for retrieved content and tool output.
- Approval lifecycle and idempotency tests.
- Generated-code sandbox security suite.

### Frontend
- TypeScript/check, component tests and production build.
- Playwright flows for Lite and Studio.
- Responsive/mobile and accessibility checks.
- SSE disconnect/reconnect and refresh/replay.
- Error, empty, loading, degraded and approval states.

### Remote sensing
- Deterministic synthetic rasters with known numeric answers.
- Stable public scene fixtures for integration tests.
- Sentinel-1 and optical-specific metadata/mask/scaling tests.
- Temporal alignment and change-detection reference arrays.
- COG and GeoPackage interoperability checks.

## Required release scenarios

1. Configure a supported LLM provider/model and complete a streamed conversation.
2. Ask for a supported optical scene search, approve download and create an output layer.
3. Run a deterministic index/analysis and inspect GeoTIFF/COG output.
4. Run a SAR operation with correct polarization metadata and no optical cloud-mask misuse.
5. Create a time series with missing observations and explicit grid alignment.
6. Produce change detection with documented inputs and parameters.
7. Ingest a research PDF/manual, retrieve it and resolve citations to exact source locators.
8. Restart during a durable job and recover or honestly mark it interrupted.
9. Attempt path traversal, unauthorized workspace access and sandbox network exfiltration; all must fail.
10. Use the same project/conversation through Studio and Lite and observe identical artifact/run state.
11. Export/backup and restore a workspace with checksum verification.
12. Install and run both local and server deployment profiles.

## CI policy

- Unit, contract, type, lint, frontend build and deterministic integration tests run in CI.
- External catalog and real-data tests are separate, explicitly labelled smoke jobs; they must not make deterministic CI flaky.
- Security tests for sandbox and auth are required gates before enabling server-facing code execution.
- Performance claims require a benchmark protocol and measured baseline, not subjective statements.
