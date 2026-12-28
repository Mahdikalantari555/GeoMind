import json
import os
from pathlib import Path

import pytest

from geofront_api.state import get_state


@pytest.mark.parametrize("set_key", [False, True])
def test_settings_reject_disallowed_env_name(client, open_ws, set_key):
    before = os.environ.get("PATH")
    body = {"llm_api_key_env": "PATH"}
    if set_key:
        body["llm_api_key"] = "test-value"
    response = client.put("/api/v1/workspace/settings", json=body)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "invalid_key_env"
    assert os.environ.get("PATH") == before


@pytest.mark.parametrize("value", ["test-value", ""])
def test_settings_accept_allowed_env_name(client, open_ws, monkeypatch, value):
    name = "GEOMEMORY_TEST_API_KEY"
    monkeypatch.setenv(name, "previous-value")
    response = client.put(
        "/api/v1/workspace/settings", json={"llm_api_key_env": f" {name} ", "llm_api_key": value}
    )
    assert response.status_code == 200, response.text
    assert response.json()["llm_api_key_env"] == name
    assert "llm_api_key" not in response.json()
    if value:
        assert os.environ[name] == value
    else:
        assert name not in os.environ


def test_open_workspace_filters_secret_env_names(client, open_ws, monkeypatch):
    from geofront_api.routers.workspace import _validate_key_env

    name = "GEOMEMORY_TEST_KEY"
    monkeypatch.setenv(name, "previous-value")
    previous_root = os.environ.get("GEOFOND_WORKSPACE")

    # Plaintext secret persistence is disabled (061d624)
    response = client.put("/api/v1/workspace/settings", json={"persist_secrets": True})
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "persist_secrets_disabled"

    # Legacy .geofront/secrets.json is never loaded on reopen
    path = Path(get_state().require_workspace().path)
    secrets = path / ".geofront" / "secrets.json"
    secrets.parent.mkdir(parents=True, exist_ok=True)
    secrets.write_text(
        json.dumps({"GEOFOND_WORKSPACE": "unused-test-path", name: "test-value"}), encoding="utf-8"
    )
    assert client.post("/api/v1/workspace/close").status_code == 200
    response = client.post("/api/v1/workspace/open", json={"path": str(path)})
    assert response.status_code == 200, response.text
    assert os.environ[name] == "previous-value"
    assert os.environ.get("GEOFOND_WORKSPACE") == previous_root

    # Disabling persist_secrets deletes legacy .geofront/secrets.json
    cleanup = client.put("/api/v1/workspace/settings", json={"persist_secrets": False})
    assert cleanup.status_code == 200, cleanup.text
    assert not secrets.exists()

    # _validate_key_env / allowlist enforcement still rejects disallowed env names
    assert _validate_key_env("GEOFOND_WORKSPACE") is None
    assert _validate_key_env("PATH") is None
    assert _validate_key_env(name) is None  # missing _API_KEY / _API_TOKEN suffix
    assert _validate_key_env("GEOMEMORY_TEST_API_KEY") == "GEOMEMORY_TEST_API_KEY"
    rejected = client.put(
        "/api/v1/workspace/settings",
        json={"llm_api_key_env": "GEOFOND_WORKSPACE", "llm_api_key": "test-value"},
    )
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["error"]["code"] == "invalid_key_env"
