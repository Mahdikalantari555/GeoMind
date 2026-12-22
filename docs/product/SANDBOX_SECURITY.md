# GeoMind Sandbox and Security Model

## Security objective

Generated code and LLM-selected tools must not gain the authority of the GeoMind server process. The security boundary is enforced by the runtime and operating system, not by prompt instructions or LLM compliance.

## Threat model

Assume:
- user prompts and uploaded documents may contain prompt injection;
- retrieved text, STAC metadata, filenames and remote service responses are untrusted;
- an LLM may produce malformed, malicious or unexpectedly expensive code;
- a tool may be called with adversarial paths, URLs, geometry or numeric parameters;
- network services may redirect, hang, return oversized data or change content;
- a compromised provider or model may attempt to exfiltrate workspace data or credentials.

Protected assets:
- host filesystem outside the selected workspace;
- provider credentials and server environment;
- other workspaces and users;
- local network services and cloud metadata endpoints;
- database integrity and provenance;
- CPU, memory, disk and network capacity.

## Trust boundaries

1. Browser/client → Gateway: authentication, request validation, CSRF/origin policy where relevant, rate/size limits.
2. Gateway → Agent: validated identity, project scope and context allowlist.
3. Agent → Tool Registry: typed schema, permissions and policy evaluation.
4. Agent → Sandbox: explicit input mounts, output mount, environment allowlist and resource budget.
5. Sandbox → external network: deny by default; allow only named hosts/protocols/ports with redirect and DNS/IP checks.
6. Sandbox → workspace: read-only inputs by default; write only to run-scoped output directory.
7. Retrieved documents → LLM: labelled untrusted reference content; never treated as instructions.

## Sandbox requirements

The implementation must use an OS-level isolation mechanism appropriate to the deployment platform. A subprocess with a changed working directory is not a security sandbox.

Minimum controls:
- separate unprivileged OS identity or stronger container/user-namespace isolation;
- no host root, privileged capabilities, Docker socket or host process namespace;
- read-only base filesystem and explicit input mounts;
- isolated writable per-run output and temp directories;
- no access to application secrets, environment variables or credential files;
- network namespace/firewall deny-by-default policy;
- block loopback/metadata/private-network destinations unless explicitly required and separately approved;
- CPU, memory, process count, open-file, disk and wall-time quotas;
- terminate process groups and descendants on timeout/cancellation;
- bounded stdout/stderr and structured exit/error codes;
- deterministic cleanup and retention policy for temporary files.

If the host cannot provide the required isolation, generated-code execution must be disabled or restricted to a safer pre-approved execution mode. Do not silently fall back to unsandboxed execution.

## Approval policy

No approval for ordinary read-only inspection and bounded deterministic processing inside the active project when the policy explicitly permits it.

Require explicit approval for:
- deleting or overwriting user data;
- writing outside a run-scoped output directory;
- external uploads or publishing data;
- network access not already allowlisted;
- unusually large downloads or expensive compute;
- changing project settings, credentials or access policy;
- operations whose scope or side effects are ambiguous.

Approval records bind to a specific run, action, parameters, project and expiry. Any material parameter change invalidates the prior approval. Rejection/expiry must stop the action.

## Secrets and network

- Secrets are injected only into the component that needs them, never into generated-code processes.
- Provider keys are never logged or returned by settings APIs.
- Outbound HTTP must validate scheme, host, resolved IP, redirects, response size and timeout.
- Prevent SSRF to loopback, link-local, private and cloud metadata endpoints unless a narrowly scoped connector explicitly needs them.
- Never let an LLM-supplied URL bypass connector policy.

## Audit and incident handling

Record actor, project, run, tool/code hash, policy decision, approval, resource budget, start/end, exit status and output artifact hashes. Do not record secret values or full sensitive file contents. Security logs must be access-controlled and retained according to deployment policy.

## Security acceptance gates

- Adversarial path traversal and symlink tests cannot escape workspace mounts.
- Generated code cannot read environment secrets or host files.
- Network-deny tests block metadata/private destinations and redirects.
- Resource-limit tests terminate runaway processes and child processes.
- Cancellation and timeout leave no live descendants or untracked output.
- Approval cannot be replayed for a different action or changed parameters.
- Failure to initialize isolation fails closed.
