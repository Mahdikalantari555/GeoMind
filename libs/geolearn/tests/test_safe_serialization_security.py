"""Security and fidelity tests for safe model and embedding serialization (ML-01)."""

from __future__ import annotations

import ast
import base64
import json
import pickle
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from geolearn.association import AssociationMap
from geolearn.cache import EmbeddingCache
from geolearn.classifier import ClassifierChoice, OnlineClassifier
from geolearn.edge import EdgeLoader
from geolearn.persistence import ClassifierStore
from geolearn.versioning import ModelVersionManager

_CANARY_FIRED = False


def _trip_canary() -> None:
    global _CANARY_FIRED
    _CANARY_FIRED = True


class _ExploitPayload:
    def __reduce__(self) -> tuple[Any, tuple[()]]:
        return (_trip_canary, ())


def test_geolearn_src_never_imports_pickle_or_joblib() -> None:
    src_root = Path(__file__).resolve().parents[1] / "src" / "geolearn"
    forbidden = {"pickle", "_pickle", "joblib", "dill", "cloudpickle", "shelve", "marshal"}
    offenders: list[str] = []
    for py_file in src_root.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in forbidden:
                        offenders.append(f"{py_file.name}: import {alias.name}")
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.module.split(".")[0] in forbidden
            ):
                offenders.append(f"{py_file.name}: from {node.module}")
    assert offenders == []


def test_online_classifier_load_rejects_malicious_pickle_without_exec(tmp_path: Path) -> None:
    global _CANARY_FIRED
    _CANARY_FIRED = False
    payload_path = tmp_path / "evil.json"
    payload_path.write_bytes(pickle.dumps(_ExploitPayload()))

    with pytest.raises(ValueError, match="Refusing to load non-JSON or legacy pickle"):
        OnlineClassifier.load(payload_path)
    assert _CANARY_FIRED is False


def test_embedding_cache_rejects_malicious_pickle_without_exec(tmp_path: Path) -> None:
    global _CANARY_FIRED
    _CANARY_FIRED = False
    cache = EmbeddingCache(tmp_path)
    with sqlite3.connect(cache.db_path) as conn:
        conn.execute(
            "INSERT INTO embedding_cache (asset_id, embedding, created_at, label) "
            "VALUES (?, ?, ?, ?)",
            ("evil", pickle.dumps(_ExploitPayload()), "2026-01-01T00:00:00+00:00", 1),
        )
        conn.commit()

    with pytest.raises(ValueError, match="Refusing to load unsafe or legacy pickled"):
        cache.lookup("evil")
    with pytest.raises(ValueError, match="Refusing to load unsafe or legacy pickled"):
        cache.nn_lookup([1.0, 2.0], k=1)
    assert _CANARY_FIRED is False


def test_classifier_store_refuses_legacy_pkl_without_exec(tmp_path: Path) -> None:
    global _CANARY_FIRED
    _CANARY_FIRED = False
    store = ClassifierStore(tmp_path)
    legacy_dir = store.models_dir / "wheat__khuzestan"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    (legacy_dir / "classifier.pkl").write_bytes(pickle.dumps(_ExploitPayload()))

    with pytest.raises(ValueError, match="Refusing to load legacy pickle model artifact"):
        store.get_classifier(("wheat", "khuzestan"))
    assert _CANARY_FIRED is False


def test_version_manager_ignores_legacy_pkl_on_disk_sync(tmp_path: Path) -> None:
    mgr = ModelVersionManager(tmp_path)
    key_dir = mgr._key_dir(("wheat", "khuzestan"))
    key_dir.mkdir(parents=True, exist_ok=True)
    (key_dir / "0001_2026-01-01T00-00-00Z.pkl").write_bytes(pickle.dumps(_ExploitPayload()))
    assert mgr.list_versions(("wheat", "khuzestan")) == []


def test_edge_loader_rejects_object_npy(tmp_path: Path) -> None:
    clf = OnlineClassifier(random_state=42)
    clf.fit([[1.0, 2.0], [-1.0, -2.0]], [1, 0])
    bundle_dir = tmp_path / "edge"
    clf.export_for_edge(bundle_dir)

    np.save(bundle_dir / "weights.npy", np.array([{"bad": 1}], dtype=object), allow_pickle=True)
    with pytest.raises(ValueError):
        EdgeLoader(bundle_dir)


@pytest.mark.parametrize(
    "choice",
    [
        ClassifierChoice.SGD,
        ClassifierChoice.PASSIVE_AGGRESSIVE,
        ClassifierChoice.INCREMENTAL_KMEANS,
    ],
)
def test_safe_round_trip_and_post_load_partial_fit(
    tmp_path: Path, choice: ClassifierChoice
) -> None:
    X = np.array([[1.0, 1.0], [-1.0, -1.0], [1.2, 0.9], [-0.9, -1.1]], dtype=np.float32)
    y = np.array([1, 0, 1, 0], dtype=np.int64)
    extra_X = np.array([[0.8, 1.1], [-1.1, -0.8]], dtype=np.float32)
    extra_y = np.array([1, 0], dtype=np.int64)

    kwargs: dict[str, Any] = {"choice": choice, "random_state": 42}
    if choice == ClassifierChoice.INCREMENTAL_KMEANS:
        kwargs["n_clusters"] = 2
    clf = OnlineClassifier(**kwargs)

    # Unfitted round-trip
    unfitted_path = tmp_path / f"{choice.value}_unfitted.json"
    clf.save(unfitted_path)
    loaded_unfitted = OnlineClassifier.load(unfitted_path)
    assert loaded_unfitted.is_fitted is False
    assert loaded_unfitted.choice == choice

    # Fitted round-trip with AssociationMap
    assoc = AssociationMap(half_life_days=30.0)
    assoc.update(X[0], label=1)
    clf.association_map = assoc
    if choice == ClassifierChoice.INCREMENTAL_KMEANS:
        clf.partial_fit(X)
    else:
        clf.partial_fit(X, y)

    model_path = tmp_path / f"{choice.value}_fitted.json"
    clf.save(model_path)
    loaded = OnlineClassifier.load(model_path)

    np.testing.assert_array_equal(loaded.predict(X), clf.predict(X))
    np.testing.assert_allclose(loaded.predict_proba(X), clf.predict_proba(X))
    assert loaded.n_samples_ == clf.n_samples_
    assert loaded.classes_ == clf.classes_
    assert isinstance(loaded.association_map, AssociationMap)
    assert loaded.association_map.scores == assoc.scores

    # Writable arrays & RNG state preserve post-load partial_fit parity
    if choice == ClassifierChoice.INCREMENTAL_KMEANS:
        clf.partial_fit(extra_X)
        loaded.partial_fit(extra_X)
        np.testing.assert_allclose(loaded.clf.cluster_centers_, clf.clf.cluster_centers_)
    else:
        clf.partial_fit(extra_X, extra_y)
        loaded.partial_fit(extra_X, extra_y)
        np.testing.assert_allclose(loaded.clf.coef_, clf.clf.coef_)
        np.testing.assert_allclose(loaded.clf.intercept_, clf.clf.intercept_)


def test_tampered_json_payloads_rejected(tmp_path: Path) -> None:
    clf = OnlineClassifier(random_state=42)
    clf.fit([[1.0, 2.0], [-1.0, -2.0]], [1, 0])
    good_path = tmp_path / "good.json"
    clf.save(good_path)
    base = json.loads(good_path.read_text(encoding="utf-8"))

    # Wrong format version
    bad = dict(base, format_version=99)
    p = tmp_path / "bad_ver.json"
    p.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported or legacy classifier artifact format"):
        OnlineClassifier.load(p)

    # Unsupported estimator type
    bad = dict(base, estimator={"type": "os.system", "params": {}, "state": {}})
    p.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported estimator type"):
        OnlineClassifier.load(p)

    # Unexpected param key
    bad = json.loads(json.dumps(base))
    bad["estimator"]["params"]["__class__"] = "evil"
    p.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="Unexpected params"):
        OnlineClassifier.load(p)

    # Mismatched array byte length (shape bomb guard)
    bad = json.loads(json.dumps(base))
    bad["estimator"]["state"]["arrays"]["coef_"] = {
        "dtype": "float32",
        "shape": [100000, 100000],
        "data": base64.b64encode(b"\x00" * 4).decode("ascii"),
    }
    p.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="byte length mismatch"):
        OnlineClassifier.load(p)

    # Disallowed array dtype
    bad = json.loads(json.dumps(base))
    bad["estimator"]["state"]["arrays"]["coef_"] = {
        "dtype": "object",
        "shape": [1],
        "data": base64.b64encode(b"\x00" * 8).decode("ascii"),
    }
    p.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported serialized array dtype"):
        OnlineClassifier.load(p)


def test_embedding_cache_safe_round_trip_1d_and_2d(tmp_path: Path) -> None:
    cache = EmbeddingCache(tmp_path)
    vec1d = np.array([1.0, -2.5, 3.25], dtype=np.float32)
    vec2d = np.array([[1.0, 2.0], [3.0, 4.0]], dtype=np.float32)
    cache.insert("v1", vec1d, label=1)
    cache.insert("v2", vec2d, label=0)

    loaded1 = cache.lookup("v1")
    loaded2 = cache.lookup("v2")
    assert loaded1 is not None and loaded1.shape == (3,) and loaded1.dtype == np.float32
    assert loaded2 is not None and loaded2.shape == (2, 2) and loaded2.dtype == np.float32
    np.testing.assert_array_equal(loaded1, vec1d)
    np.testing.assert_array_equal(loaded2, vec2d)
