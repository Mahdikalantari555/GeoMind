"""Tests for doctor endpoint vision/embedding availability flags."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_doctor_includes_vision_model_available(
    client: TestClient, open_ws: dict[str, object]
) -> None:
    resp = client.get("/api/v1/doctor")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "diagnostics" in body
    assert "vision" in body["diagnostics"]
    assert "model_available" in body["diagnostics"]["vision"], (
        f"diagnostics.vision missing model_available field; actual keys: {body['diagnostics']['vision'].keys()}"
    )


def test_doctor_includes_embedding_model_available(
    client: TestClient, open_ws: dict[str, object]
) -> None:
    resp = client.get("/api/v1/doctor")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "diagnostics" in body
    assert "embedding" in body["diagnostics"]
    assert "model_available" in body["diagnostics"]["embedding"], (
        f"diagnostics.embedding missing model_available field; actual keys: {body['diagnostics']['embedding'].keys()}"
    )


def test_doctor_llm_probe(client: TestClient, open_ws: dict[str, object]) -> None:
    resp = client.get("/api/v1/doctor/llm")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "provider" in body
    assert "key_configured" in body

    # Test active probe with test=true
    resp_test = client.get("/api/v1/doctor/llm?test=true")
    assert resp_test.status_code == 200, resp_test.text
    body_test = resp_test.json()
    assert "reachable" in body_test
    assert "error" in body_test or "latency_ms" in body_test


def test_doctor_llm_unprobed_ok_is_none_and_capabilities_present(
    client: TestClient, open_ws: dict[str, object]
) -> None:
    resp = client.get("/api/v1/doctor")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["diagnostics"]["llm"]["ok"] is None
    assert "capabilities" in body
    assert {"vision_installed", "opendataloader_installed", "qdrant_installed", "lancedb_installed", "sqlite_vec_installed"} <= set(body["capabilities"])


def test_doctor_llm_probe_supports_custom_and_offline(
    client: TestClient, open_ws: dict[str, object]
) -> None:
    client.put(
        "/api/v1/workspace/settings",
        json={"llm_provider": "custom", "llm_api_base_url": "https://example.test/v1", "offline": True},
    )
    resp = client.get("/api/v1/doctor/llm?test=true")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["reachable"] is False
    assert "offline" in body["error"].lower()
    assert "unsupported provider" not in body["error"].lower()

    client.put("/api/v1/workspace/settings", json={"offline": False})
    resp2 = client.get("/api/v1/doctor/llm?test=true")
    assert resp2.status_code == 200, resp2.text
    body2 = resp2.json()
    assert body2["reachable"] is False
    assert "unsupported provider" not in body2["error"].lower()

