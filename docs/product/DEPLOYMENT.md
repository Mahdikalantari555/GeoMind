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

### Container startup (`docker compose` / `podman compose`)

```bash
# Build and start Studio (127.0.0.1:5174) and Gateway (127.0.0.1:8000)
docker compose up --build
# or, when podman-compose / Compose plugin is installed:
podman compose up --build
```

- **Loopback single-user alpha:** `gateway` binds `GEOMIND_BIND=0.0.0.0` *inside* the Compose bridge network so nginx can proxy `http://gateway:8000`. Host `ports:` remain bound strictly to `127.0.0.1` (`5174` for Studio, `8000` for Gateway, and `5173` for the opt-in `reference` profile).
- **Auth opt-in behavior:** `docker-compose.yml` passes `GEOMIND_AUTH` through empty (`${GEOMIND_AUTH:-}`) and never hardcodes `GEOMIND_AUTH=off`, because `auth=off` disables authentication even when `GEOMIND_API_TOKEN` is set. For loopback-only alpha without tokens, `GEOMIND_ALLOW_INSECURE_BIND` defaults to `1`.
- **Podman without a compose plugin:** Build images individually with `podman build --target slim -t geomind-gateway:slim -f server/Dockerfile .` and `podman build -t geomind-studio:slim -f apps/studio/Dockerfile apps/studio`, then run both on a shared user-defined network (`podman network create geomind`) with `--name gateway` and `--name studio`.
- **Gateway healthcheck & runtime user:** The `slim` image runs as non-root `geomind` (`uid/gid 10001`), excludes build toolchains and test suites, and checks `/health` with Python's stdlib `urllib.request` (no `curl` in the runtime image).

### Migrating existing named volumes to `uid 10001`

Older gateway images ran as `root`. Before upgrading an existing `workspace_data` volume to the non-root `uid 10001` image, change ownership once:

```bash
# Docker
docker run --rm -v geomind_workspace_data:/workspace alpine chown -R 10001:10001 /workspace

# Rootless Podman (replace volume name if project prefix differs)
podman unshare chown -R 10001:10001 "$(podman volume inspect geomind_workspace_data --format '{{.Mountpoint}}')"
```

Fresh empty volumes are initialized with `10001:10001` ownership automatically from the image's `/workspace` directory.

### LAN / server deployment with tokens

Before exposing GeoMind beyond `127.0.0.1`:

1. Generate strong distinct secrets for `GEOMIND_API_TOKEN` and `GEOMIND_ADMIN_TOKEN`, and inject them via the host environment or secrets file (never commit `.env`).
2. Leave `GEOMIND_AUTH` unset (never `off`) so token checks stay enforced.
3. Set `GEOMIND_ALLOW_INSECURE_BIND=0` (or remove the variable) so startup fails closed if auth is accidentally disabled on a non-loopback bind.
4. Keep `gateway` bound to loopback or an internal container network only; terminate TLS at a reverse proxy (Caddy/nginx/Traefik) and forward traffic to the proxy or authenticated ingress.
5. Set `GEOMIND_CORS_ORIGINS` to the exact HTTPS origin(s) serving the UI (no wildcard credentialed CORS).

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
