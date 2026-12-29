"""CLI runner: turn config-declared external CLIs into registry tools.

Declared in agent.yaml::

    cli_tools:
      run_stress_analysis:
        description: Run the stress-analysis library for a window
        params:
          start_date: {type: string}
          end_date: {type: string}
          bbox: {type: string}
        argv: ["python", "-m", "stresslib", "--start", "{start_date}",
               "--end", "{end_date}", "--bbox", "{bbox}"]
        outputs: {artifacts_glob: "runs/stress/**/*", parse: json}

Values substitute into argv as literal list items — no shell interpretation.
"""

from __future__ import annotations

import contextlib
import glob
import hashlib
import json
import os
import re
import signal
import subprocess
from pathlib import Path
from typing import Any

from geoagent.config import AgentSettings, CliToolConfig
from geoagent.registry import (
    ArtifactRef,
    Registry,
    RunContext,
    ToolDefinition,
    ToolResult,
    validate_path_args,
)

STDOUT_TAIL = 2000
_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_]+)\}")
_BASE_ENV_KEYS = ("PATH", "LANG", "LC_ALL", "SYSTEMROOT", "COMSPEC")


def _resolve_cwd(ctx: RunContext, raw: str | None) -> Path:
    """Resolve a CLI working directory strictly within sandbox roots."""
    roots = [r.resolve() for r in (ctx.sandbox_roots or [ctx.workspace_dir])]
    ws_root = ctx.workspace_dir.resolve()
    if raw is None:
        return ws_root
    if not raw or "\x00" in raw or raw.startswith("~"):
        raise ValueError(f"cwd '{raw}' escapes sandbox roots")
    candidate = Path(raw)
    if ".." in candidate.parts:
        raise ValueError(f"cwd '{raw}' escapes sandbox roots")
    joined = candidate if candidate.is_absolute() else ctx.workspace_dir / candidate
    try:
        resolved = joined.resolve(strict=False)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(f"cwd '{raw}' cannot be resolved: {exc}") from exc
    if not any(resolved.is_relative_to(root) for root in roots):
        raise ValueError(f"cwd '{raw}' escapes sandbox roots")
    # Reject any symlink component inside a sandbox root that targets outside.
    for root in roots:
        for base in (ctx.workspace_dir, root):
            try:
                rel_parts = joined.relative_to(base).parts
            except ValueError:
                continue
            cur = root if base == root else ctx.workspace_dir.resolve()
            for part in rel_parts:
                if part in ("", "."):
                    continue
                cur = cur / part
                if cur.is_symlink():
                    target = cur.resolve(strict=False)
                    if not any(target.is_relative_to(r) for r in roots):
                        raise ValueError(f"cwd '{raw}' escapes sandbox roots via symlink")
            break
    return resolved


def _substitute_placeholders(part: str, args: dict[str, Any]) -> str:
    # Single-pass replacement prevents an arg value like "{other}" from being
    # expanded by a later iteration.
    return _PLACEHOLDER_RE.sub(
        lambda m: str(args[m.group(1)]) if m.group(1) in args else m.group(0),
        part,
    )


def _build_env(cfg: CliToolConfig, cwd: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    for key in (*_BASE_ENV_KEYS, *cfg.env_allowlist):
        val = os.environ.get(key)
        if val is not None:
            env[key] = val
    tmp_dir = str(cwd)
    env["HOME"] = tmp_dir
    env["TMPDIR"] = tmp_dir
    return env


def _object_schema(params: dict[str, Any]) -> dict[str, Any]:
    props = {
        name: ({"type": spec} if isinstance(spec, str) else dict(spec))
        for name, spec in params.items()
    }
    required = [n for n, s in props.items() if s.get("required", True)]
    for s in props.values():
        s.pop("required", None)
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


def register_from_config(registry: Registry, settings: AgentSettings) -> None:
    for tool_name, cfg in settings.cli_tools.items():
        _register_one(registry, settings, tool_name, cfg)


def _register_one(
    registry: Registry, settings: AgentSettings, tool_name: str, cfg: CliToolConfig
) -> None:
    schema = _object_schema(cfg.params)
    schema["properties"]["dry_run"] = {
        "type": "boolean",
        "description": "return expanded argv without executing",
    }

    @registry.register(
        ToolDefinition(
            name=tool_name,
            description=cfg.description,
            params=schema,
            returns="exit_code, parsed output, artifact paths",
            timeout_s=cfg.timeout_s,
            cacheable=True,
        )
    )
    def run_cli(args: dict[str, Any], ctx: RunContext) -> ToolResult:
        dry_run = bool(args.pop("dry_run", False))
        if cfg.path_params or cfg.output_params:
            err = validate_path_args(
                args,
                ctx.sandbox_roots,
                ctx.workspace_dir,
                path_params=cfg.path_params,
                output_params=cfg.output_params,
            )
            if err:
                return ToolResult(status="validation_error", error=err)
        argv = [_substitute_placeholders(part, args) for part in cfg.argv]
        if not argv or not argv[0]:
            return ToolResult(status="validation_error", error=f"{tool_name}: argv must be non-empty")
        if dry_run:
            return ToolResult(status="ok", value={"dry_run": True, "argv": argv})

        # AGT-01: fail closed when no OS-level isolation backend is available.
        # A subprocess with changed cwd is not a security sandbox.
        if not cfg.allow_unsandboxed:
            return ToolResult(
                status="failed",
                error=(
                    f"refusing to execute CLI tool '{tool_name}': OS-level isolation "
                    "is unavailable (AGT-01 fail-closed). Set allow_unsandboxed=true "
                    "only for trusted, operator-configured tools."
                ),
            )

        if cfg.outputs.artifacts_glob:
            pattern = cfg.outputs.artifacts_glob
            if (
                pattern.startswith("~")
                or Path(pattern).is_absolute()
                or ".." in Path(pattern).parts
            ):
                return ToolResult(
                    status="validation_error",
                    error=f"artifacts_glob '{pattern}' escapes workspace root",
                )

        try:
            cwd = _resolve_cwd(ctx, cfg.cwd)
        except ValueError as exc:
            return ToolResult(status="validation_error", error=str(exc))
        cwd.mkdir(parents=True, exist_ok=True)
        cwd_root = cwd.resolve()

        proc = subprocess.Popen(
            argv,
            cwd=str(cwd_root),
            env=_build_env(cfg, cwd_root),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        try:
            stdout, stderr = proc.communicate(timeout=cfg.timeout_s)
        except subprocess.TimeoutExpired:
            if os.name == "posix":
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
            proc.communicate()
            return ToolResult(status="timeout", error=f"{tool_name} exceeded {cfg.timeout_s:.0f}s")

        artifacts: list[ArtifactRef] = []
        if cfg.outputs.artifacts_glob:
            pattern = cfg.outputs.artifacts_glob
            matches = sorted(glob.glob(str(cwd_root / pattern), recursive=True))
            for m in matches[:50]:
                p = Path(m)
                try:
                    resolved = p.resolve(strict=True)
                except (OSError, RuntimeError, ValueError):
                    continue
                if not resolved.is_relative_to(cwd_root) or not resolved.is_file():
                    continue
                digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
                artifacts.append(ArtifactRef(path=str(resolved), sha256=digest))

        value: dict[str, Any] = {
            "exit_code": proc.returncode,
            "stdout_tail": stdout[-STDOUT_TAIL:],
            "stderr_tail": stderr[-STDOUT_TAIL:],
            "artifacts": [a.path for a in artifacts],
        }
        if proc.returncode != 0:
            return ToolResult(
                status="failed",
                error=f"exit {proc.returncode}: {stderr[-500:] or stdout[-500:]}",
                value=value,
                artifacts=artifacts,
            )
        parse = cfg.outputs.parse
        if parse == "json":
            try:
                value["parsed"] = json.loads(stdout)
            except json.JSONDecodeError as exc:
                return ToolResult(
                    status="failed",
                    error=f"stdout is not valid JSON ({exc})",
                    value=value,
                    artifacts=artifacts,
                )
        elif parse == "text":
            value["parsed"] = stdout.strip()
        return ToolResult(status="ok", value=value, artifacts=artifacts)
