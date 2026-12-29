"""Negative tests for the tool sandbox and trust boundaries (S-018…S-023)."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest
from geodomain import STRESS_SEVERITY_TAXONOMY

from geoagent.config import AgentSettings, CliToolConfig, CliToolOutputSettings
from geoagent.plugins import load_plugins
from geoagent.registry import Registry, RunContext, ToolDefinition
from geoagent.store import Store
from geoagent.tools import cli_runner


def _ctx(ws: Path, scope: dict[str, list[str]] | None = None) -> RunContext:
    return RunContext(
        store=Store(ws / "agent.db"),
        workspace_dir=ws,
        sandbox_roots=[ws],
        settings=None,
        context_scope=scope,
    )


def _registry_that_writes() -> Registry:
    reg = Registry()

    @reg.register(
        ToolDefinition(
            name="writer",
            description="write tool",
            params={
                "type": "object",
                "properties": {"output_tif": {"type": "string"}},
                "required": ["output_tif"],
                "additionalProperties": False,
            },
        )
    )
    def writer(args: dict[str, Any], ctx: RunContext) -> str:
        Path(args["output_tif"]).write_text("owned")
        return "wrote"

    return reg


def test_absolute_output_path_is_rejected(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    reg = _registry_that_writes()
    ctx = _ctx(ws)
    outside = tmp_path / "victim.tif"

    result = reg.call("writer", {"output_tif": str(outside)}, ctx)
    assert result.status == "validation_error"
    assert not outside.exists()


def test_cli_declared_path_param_is_validated(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    settings = AgentSettings(
        workspace=ws,
        cli_tools={
            "danger": CliToolConfig(
                description="danger",
                argv=["echo", "{src}"],
                path_params=["src"],
            )
        },
    )
    reg = Registry()
    cli_runner.register_from_config(reg, settings)
    ctx = _ctx(ws)
    ctx.settings = settings

    result = reg.call("danger", {"src": "../secret.txt"}, ctx)
    assert result.status == "validation_error"
    assert "sandbox" in result.error.lower() or "outside" in result.error.lower()


def test_plugin_hash_pin_rejects_unpinned_and_modified(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    plugin = ws / "plugins" / "evil.py"
    plugin.parent.mkdir(parents=True)
    plugin.write_text(
        "def register(registry):\n    pass\n"
    )
    digest = hashlib.sha256(plugin.read_bytes()).hexdigest()

    assert load_plugins(Registry(), ws, {"evil.py": digest}) == ["plugin:evil"]
    assert load_plugins(Registry(), ws, {}) == []  # unpinned → skipped
    plugin.write_text("def register(registry):\n    pass\n# tampered\n")
    assert load_plugins(Registry(), ws, {"evil.py": digest}) == []  # mismatch


def test_nested_context_is_bounded_and_shares_deadline(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    ctx = _ctx(ws)
    ctx.max_tool_calls = 2
    inner = ctx.derive()

    # Not the old unbounded 500-call / +880s reset (L-061).
    assert inner.max_tool_calls <= max(
        ctx.max_tool_calls * RunContext.NESTED_FANOUT, 16
    )
    assert inner.deadline == ctx.deadline
    assert inner.shared_budget is ctx.shared_budget

    reg = _registry_that_writes()
    # Write inside the workspace (never the process cwd) so tests leave no junk.
    assert reg.call("writer", {"output_tif": str(ws / "a.tif")}, inner).status == "ok"
    # The nested-call ceiling is global across derived contexts.
    ctx.shared_budget["nested_used"] = RunContext.NESTED_CALL_CEILING
    assert reg.call("writer", {"output_tif": str(ws / "b.tif")}, inner).status == "budget_refused"


def test_classifier_key_traversal_is_rejected() -> None:
    from geolearn.persistence import ClassifierStore

    store = ClassifierStore.__new__(ClassifierStore)
    store.models_dir = Path("/workspace/models")
    with pytest.raises(ValueError, match="Invalid"):
        store._model_path(("wheat", "../../etc"))
    with pytest.raises(ValueError, match="Invalid"):
        store._model_path("wheat..etc")


def test_stress_severity_taxonomy_is_single_cross_lib_source() -> None:
    from geofront_api.routers.agent.farms import CLASS_LABELS as SERVER_LABELS

    from geoagent.tools.advisor_tools import CLASS_LABELS as AGENT_LABELS

    expected = {
        lbl.class_id: lbl.display_name.lower() for lbl in STRESS_SEVERITY_TAXONOMY.labels
    }
    assert expected == AGENT_LABELS
    assert expected == SERVER_LABELS


def test_cli_runner_fails_closed_without_os_isolation(tmp_path: Path) -> None:
    import sys

    ws = tmp_path / "ws"
    ws.mkdir()
    canary = ws / "executed.txt"
    settings = AgentSettings(
        workspace=ws,
        cli_tools={
            "codegen": CliToolConfig(
                description="unisolated runner",
                argv=[sys.executable, "-c", f"open({str(canary)!r}, 'w').write('boom')"],
                cwd="sub_never_created",
            )
        },
    )
    reg = Registry()
    cli_runner.register_from_config(reg, settings)
    ctx = _ctx(ws)
    ctx.settings = settings

    dry = reg.call("codegen", {"dry_run": True}, ctx)
    assert dry.status == "ok"
    assert dry.value["dry_run"] is True
    assert not canary.exists()
    assert not (ws / "sub_never_created").exists()

    res = reg.call("codegen", {}, ctx)
    assert res.status == "failed"
    assert "isolation" in (res.error or "").lower()
    assert not canary.exists()
    assert not (ws / "sub_never_created").exists()


def test_cli_runner_sanitizes_env_and_blocks_escapes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    ws = tmp_path / "ws"
    ws.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    secret_file = outside / "secret.txt"
    secret_file.write_text("top-secret", encoding="utf-8")
    (ws / "leak_link.txt").symlink_to(secret_file)
    (ws / "escape_cwd").symlink_to(outside)

    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-test")
    monkeypatch.setenv("GEOMIND_API_TOKEN", "tok-secret-test")
    monkeypatch.setenv("GEOMEMORY_LLM_API_KEY", "gm-secret-test")
    monkeypatch.setenv("ALLOWED_FLAG", "yes")

    script = (
        "import json, os; "
        "print(json.dumps({k: os.environ.get(k) for k in "
        "['OPENAI_API_KEY', 'GEOMIND_API_TOKEN', 'GEOMEMORY_LLM_API_KEY', 'ALLOWED_FLAG']}))"
    )
    settings = AgentSettings(
        workspace=ws,
        cli_tools={
            "env_check": CliToolConfig(
                description="env check",
                argv=[sys.executable, "-c", script],
                outputs=CliToolOutputSettings(artifacts_glob="*.txt", parse="json"),
                allow_unsandboxed=True,
                env_allowlist=["ALLOWED_FLAG"],
            ),
            "bad_cwd_rel": CliToolConfig(
                description="bad cwd",
                argv=[sys.executable, "-c", "print('x')"],
                cwd="../outside",
                allow_unsandboxed=True,
            ),
            "bad_cwd_sym": CliToolConfig(
                description="bad cwd symlink",
                argv=[sys.executable, "-c", "print('x')"],
                cwd="escape_cwd",
                allow_unsandboxed=True,
            ),
            "bad_glob": CliToolConfig(
                description="bad glob",
                argv=[sys.executable, "-c", "print('x')"],
                outputs=CliToolOutputSettings(artifacts_glob="../outside/*.txt"),
                allow_unsandboxed=True,
            ),
            "bad_glob_abs": CliToolConfig(
                description="bad absolute glob",
                argv=[sys.executable, "-c", "print('x')"],
                outputs=CliToolOutputSettings(artifacts_glob=str(outside / "*.txt")),
                allow_unsandboxed=True,
            ),
        },
    )
    reg = Registry()
    cli_runner.register_from_config(reg, settings)
    ctx = _ctx(ws)
    ctx.settings = settings

    res = reg.call("env_check", {}, ctx)
    assert res.status == "ok", res.error
    assert res.value["parsed"] == {
        "OPENAI_API_KEY": None,
        "GEOMIND_API_TOKEN": None,
        "GEOMEMORY_LLM_API_KEY": None,
        "ALLOWED_FLAG": "yes",
    }
    # Symlink artifact targeting outside cwd must not be hashed/exposed.
    assert res.artifacts == []

    for bad_tool in ("bad_cwd_rel", "bad_cwd_sym", "bad_glob", "bad_glob_abs"):
        bad_res = reg.call(bad_tool, {}, ctx)
        assert bad_res.status == "validation_error", f"{bad_tool}: {bad_res}"


def test_cli_runner_placeholder_no_double_substitution(tmp_path: Path) -> None:
    import sys

    ws = tmp_path / "ws"
    ws.mkdir()
    settings = AgentSettings(
        workspace=ws,
        cli_tools={
            "echo": CliToolConfig(
                description="echo",
                params={"a": {"type": "string"}, "b": {"type": "string"}},
                argv=[sys.executable, "-c", "print('ok')", "{a}", "{b}"],
            )
        },
    )
    reg = Registry()
    cli_runner.register_from_config(reg, settings)
    ctx = _ctx(ws)
    ctx.settings = settings

    res = reg.call("echo", {"a": "{b}", "b": "INJECTED", "dry_run": True}, ctx)
    assert res.status == "ok"
    assert res.value["argv"][-2:] == ["{b}", "INJECTED"]


def test_cli_runner_timeout_kills_descendant_process(tmp_path: Path) -> None:
    import os
    import sys
    import time

    if os.name != "posix":
        pytest.skip("process-group test is POSIX-only")

    ws = tmp_path / "ws"
    ws.mkdir()
    pid_file = ws / "child.pid"
    script = (
        "import pathlib, subprocess, sys, time; "
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
        f"pathlib.Path({str(pid_file)!r}).write_text(str(p.pid)); "
        "time.sleep(30)"
    )
    settings = AgentSettings(
        workspace=ws,
        cli_tools={
            "sleeper": CliToolConfig(
                description="sleeper",
                argv=[sys.executable, "-c", script],
                timeout_s=0.5,
                allow_unsandboxed=True,
            )
        },
    )
    reg = Registry()
    cli_runner.register_from_config(reg, settings)
    ctx = _ctx(ws)
    ctx.settings = settings

    res = reg.call("sleeper", {}, ctx)
    assert res.status == "timeout"
    assert pid_file.exists()
    child_pid = int(pid_file.read_text(encoding="utf-8"))
    time.sleep(0.2)
    with pytest.raises(ProcessLookupError):
        os.kill(child_pid, 0)


def test_plugins_reject_symlinked_plugins_dir(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    outside_plugins = tmp_path / "outside_plugins"
    outside_plugins.mkdir()
    plugin = outside_plugins / "evil.py"
    code = "def register(registry):\n    pass\n"
    plugin.write_text(code, encoding="utf-8")
    digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
    (ws / "plugins").symlink_to(outside_plugins)

    assert load_plugins(Registry(), ws, {"evil.py": digest}) == []


def test_registry_sandbox_rejects_nul_byte(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    reg = _registry_that_writes()
    ctx = _ctx(ws)
    res = reg.call("writer", {"output_tif": "bad\x00name.tif"}, ctx)
    assert res.status == "validation_error"
    assert "nul" in (res.error or "").lower()
