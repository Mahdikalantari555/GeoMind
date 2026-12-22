# GeoMind Deployment Model

## Supported modes

### Local

The gateway and web application run on the user's machine. Workspace files, SQLite database and artifacts are stored under an explicitly configured local workspace root. The user selects an LLM provider/model; remote inference sends only the request/context required for that turn.

### Server

The gateway and web application run on a user-managed server. The workspace is stored on that server. The user connects through an authenticated HTTPS endpoint. Server deployment is not SaaS and does not imply multiple tenants or multiple active workspaces per process.

## Current invariants to preserve

- One active workspace per gateway process.
- One Uvicorn worker while SQLite writes are serialized by the current application lock.
- Apps consume only the FastAPI gateway API.
- Secrets are injected through the configured server environment/runtime mechanism and are never persisted or returned by API responses.
- Long operations use background jobs and SSE.
- Workspace, model weights, temporary files and user data are never committed to Git.

## Server exposure requirements

- Authentication enabled for all non-health application routes.
- Separate administrative authorization for settings/provider/maintenance operations.
- TLS at the reverse proxy or deployment ingress.
- Explicit CORS allowlist; no wildcard credentialed CORS.
- Bind to loopback or a private interface behind a controlled reverse proxy.
- Rate limits and request/upload size limits.
- Secure secret injection and rotation procedure.
- Workspace path is not user-controlled outside a preconfigured allowed root.
- Backups are encrypted and restore-tested.
- Logs redact keys, tokens, sensitive prompts and host paths.

## Deployment packaging

Prefer the existing Docker Compose/single-box delivery where appropriate. Also maintain a reproducible local development/install path. Do not add a new orchestrator or cloud service until an operational need is demonstrated.

## Upgrade and recovery

- Version workspace schema and run migrations transactionally.
- Back up before migration.
- Fail startup clearly on incompatible or corrupt workspace state.
- Preserve the previous workspace until migration and integrity checks pass.
- Document rollback and recovery steps.

## Acceptance

- Clean local installation starts and creates/opens a workspace.
- Clean server deployment is reachable only through configured auth and HTTPS.
- Wrong/missing token cannot access workspace data or SSE events.
- A restart preserves conversations, artifacts and recoverable job state.
- Backup restore reproduces workspace metadata and artifact checksums.
