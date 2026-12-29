from __future__ import annotations

import base64
import json
import math
import os
import re
import tempfile
from enum import Enum
from pathlib import Path
from typing import Any

import numpy as np
import sklearn
from sklearn.cluster import MiniBatchKMeans
from sklearn.linear_model import SGDClassifier

from geolearn.association import AssociationMap
from geolearn.exceptions import ClassifierNotTrainedError


def _supports_sgd_pa1() -> bool:
    """Return True on scikit-learn >= 1.8 where SGDClassifier supports learning_rate='pa1'."""
    match = re.match(r"^(\d+)\.(\d+)", getattr(sklearn, "__version__", "0.0"))
    if match is None:
        return False
    return (int(match.group(1)), int(match.group(2))) >= (1, 8)


def _build_pa_estimator(
    random_state: int = 42,
    *,
    c_param: float = 1.0,
    max_iter: int = 1000,
    tol: float | None = 1e-3,
    pa_loss: str = "hinge",
    **extra: Any,
) -> Any:
    """Build a Passive-Aggressive classifier compatible with scikit-learn >= 1.3 and >= 1.10.

    scikit-learn 1.8 deprecated PassiveAggressiveClassifier (removed in 1.10) in favor of
    SGDClassifier(loss='hinge', penalty=None, learning_rate='pa1'|'pa2', eta0=C). A lazy
    fallback keeps the Python 3.10 floor (scikit-learn <= 1.7) installable and identical.
    """
    if pa_loss not in ("hinge", "squared_hinge"):
        raise ValueError(f"Unsupported passive-aggressive loss: {pa_loss!r}")
    if _supports_sgd_pa1():
        learning_rate = "pa2" if pa_loss == "squared_hinge" else "pa1"
        return SGDClassifier(
            loss="hinge",
            penalty=None,
            learning_rate=learning_rate,
            eta0=c_param,
            max_iter=max_iter,
            tol=tol,
            random_state=random_state,
            **extra,
        )
    from sklearn.linear_model import PassiveAggressiveClassifier

    return PassiveAggressiveClassifier(
        C=c_param,
        loss=pa_loss,
        max_iter=max_iter,
        tol=tol,
        random_state=random_state,
        **extra,
    )

_MODEL_FORMAT = "geolearn.online_classifier"
_MODEL_FORMAT_VERSION = 1
_ALLOWED_ARRAY_DTYPES = frozenset({"float32", "float64", "int32", "int64", "uint32"})
_SGD_PARAMS = frozenset(
    {
        "alpha",
        "average",
        "class_weight",
        "early_stopping",
        "epsilon",
        "eta0",
        "fit_intercept",
        "l1_ratio",
        "learning_rate",
        "loss",
        "max_iter",
        "n_iter_no_change",
        "n_jobs",
        "penalty",
        "power_t",
        "random_state",
        "shuffle",
        "tol",
        "validation_fraction",
        "verbose",
        "warm_start",
    }
)
_PA_PARAMS = frozenset(
    {
        "C",
        "average",
        "class_weight",
        "early_stopping",
        "fit_intercept",
        "loss",
        "max_iter",
        "n_iter_no_change",
        "n_jobs",
        "random_state",
        "shuffle",
        "tol",
        "validation_fraction",
        "verbose",
        "warm_start",
    }
)
_KMEANS_PARAMS = frozenset(
    {
        "batch_size",
        "compute_labels",
        "init",
        "init_size",
        "max_iter",
        "max_no_improvement",
        "n_clusters",
        "n_init",
        "random_state",
        "reassignment_ratio",
        "tol",
        "verbose",
    }
)
_LINEAR_ARRAY_ATTRS = ("classes_", "_expanded_class_weight", "coef_", "intercept_")
_LINEAR_SCALAR_ATTRS = ("n_features_in_", "t_", "n_iter_")
_KMEANS_ARRAY_ATTRS = ("cluster_centers_", "_counts", "labels_")
_KMEANS_SCALAR_ATTRS = (
    "n_features_in_",
    "n_steps_",
    "_tol",
    "_n_init",
    "_batch_size",
    "_init_size",
    "_n_threads",
    "_n_since_last_reassign",
    "inertia_",
    "_n_features_out",
)


def _is_json_primitive(value: Any) -> bool:
    return value is None or isinstance(value, (bool, int, float, str))


def _to_json_scalar(value: Any) -> Any:
    if isinstance(value, np.generic):
        return value.item()
    return value


def _encode_array(arr: np.ndarray) -> dict[str, Any]:
    dtype_name = str(arr.dtype)
    if dtype_name not in _ALLOWED_ARRAY_DTYPES:
        raise ValueError(f"Unsupported array dtype for serialization: {dtype_name}")
    contiguous = np.ascontiguousarray(arr)
    return {
        "dtype": dtype_name,
        "shape": [int(dim) for dim in contiguous.shape],
        "data": base64.b64encode(contiguous.tobytes()).decode("ascii"),
    }


def _decode_array(payload: Any) -> np.ndarray:
    if not isinstance(payload, dict) or set(payload.keys()) != {"dtype", "shape", "data"}:
        raise ValueError("Invalid serialized array payload")
    dtype_name = payload["dtype"]
    shape = payload["shape"]
    data_b64 = payload["data"]
    if not isinstance(dtype_name, str) or dtype_name not in _ALLOWED_ARRAY_DTYPES:
        raise ValueError(f"Unsupported serialized array dtype: {dtype_name!r}")
    if not isinstance(shape, list) or not all(
        isinstance(dim, int) and not isinstance(dim, bool) and dim >= 0 for dim in shape
    ):
        raise ValueError(f"Invalid serialized array shape: {shape!r}")
    if not isinstance(data_b64, str):
        raise TypeError("Serialized array data must be a base64 string")
    try:
        raw = base64.b64decode(data_b64.encode("ascii"), validate=True)
    except Exception as exc:
        raise ValueError("Serialized array data is not valid base64") from exc
    dtype = np.dtype(dtype_name)
    expected_bytes = math.prod(shape) * dtype.itemsize
    if len(raw) != expected_bytes:
        raise ValueError(
            f"Serialized array byte length mismatch: expected {expected_bytes}, got {len(raw)}"
        )
    # Copy so restored arrays are writable for subsequent partial_fit calls.
    return np.frombuffer(raw, dtype=dtype).reshape(shape).copy()


def _filter_params(params: Any, allowed: frozenset[str], label: str) -> dict[str, Any]:
    if not isinstance(params, dict):
        raise TypeError(f"Invalid params for {label}: expected object")
    unexpected = set(params.keys()) - allowed
    if unexpected:
        raise ValueError(f"Unexpected params for {label}: {sorted(unexpected)}")
    out: dict[str, Any] = {}
    for key, val in params.items():
        clean = _to_json_scalar(val)
        if not _is_json_primitive(clean):
            raise ValueError(f"Non-primitive param {label}.{key}: {type(clean).__name__}")
        out[key] = clean
    return out


def _serialize_association_map(assoc: Any) -> dict[str, Any] | None:
    if assoc is None:
        return None
    if not isinstance(assoc, AssociationMap):
        raise TypeError(
            f"Unsupported association_map type for safe serialization: {type(assoc).__name__}"
        )
    return {
        "type": "AssociationMap",
        "half_life_days": float(assoc.half_life_days),
        "scores": [
            [str(emb_hash), int(label), float(score)]
            for (emb_hash, label), score in assoc.scores.items()
        ],
    }


def _deserialize_association_map(payload: Any) -> AssociationMap | None:
    if payload is None:
        return None
    if not isinstance(payload, dict) or payload.get("type") != "AssociationMap":
        raise ValueError("Invalid serialized association_map payload")
    half_life = payload.get("half_life_days")
    if isinstance(half_life, bool) or not isinstance(half_life, (int, float)):
        raise TypeError("Invalid association_map half_life_days")
    scores_raw = payload.get("scores")
    if not isinstance(scores_raw, list):
        raise TypeError("Invalid association_map scores")
    assoc = AssociationMap(half_life_days=float(half_life))
    for entry in scores_raw:
        if not isinstance(entry, list) or len(entry) != 3:
            raise ValueError("Invalid association_map score entry")
        emb_hash, label, score = entry
        if (
            not isinstance(emb_hash, str)
            or isinstance(label, bool)
            or not isinstance(label, int)
            or isinstance(score, bool)
            or not isinstance(score, (int, float))
        ):
            raise TypeError("Invalid association_map score entry types")
        assoc.scores[(emb_hash, label)] = float(score)
    return assoc


def _serialize_estimator(clf: Any, is_fitted: bool) -> dict[str, Any]:
    array_attrs: tuple[str, ...]
    scalar_attrs: tuple[str, ...]
    if isinstance(clf, SGDClassifier):
        est_type = "SGDClassifier"
        params = _filter_params(clf.get_params(), _SGD_PARAMS, est_type)
        array_attrs = _LINEAR_ARRAY_ATTRS
        scalar_attrs = _LINEAR_SCALAR_ATTRS
    elif type(clf).__name__ == "PassiveAggressiveClassifier":
        est_type = "PassiveAggressiveClassifier"
        params = _filter_params(clf.get_params(), _PA_PARAMS, est_type)
        array_attrs = _LINEAR_ARRAY_ATTRS
        scalar_attrs = _LINEAR_SCALAR_ATTRS
    elif isinstance(clf, MiniBatchKMeans):
        est_type = "MiniBatchKMeans"
        params = _filter_params(clf.get_params(), _KMEANS_PARAMS, est_type)
        array_attrs = _KMEANS_ARRAY_ATTRS
        scalar_attrs = _KMEANS_SCALAR_ATTRS
    else:
        raise TypeError(f"Unsupported estimator type for safe serialization: {type(clf).__name__}")

    state: dict[str, Any] = {"arrays": {}, "scalars": {}}
    if is_fitted:
        for attr in array_attrs:
            if hasattr(clf, attr):
                state["arrays"][attr] = _encode_array(np.asarray(getattr(clf, attr)))
        for attr in scalar_attrs:
            if hasattr(clf, attr):
                clean = _to_json_scalar(getattr(clf, attr))
                if not _is_json_primitive(clean):
                    raise ValueError(
                        f"Non-primitive fitted attribute {est_type}.{attr}: {type(clean).__name__}"
                    )
                state["scalars"][attr] = clean
        if isinstance(clf, MiniBatchKMeans) and hasattr(clf, "_random_state"):
            algo, keys, pos, has_gauss, cached_gauss = clf._random_state.get_state()
            state["random_state"] = {
                "algo": str(algo),
                "keys": _encode_array(np.asarray(keys, dtype=np.uint32)),
                "pos": int(pos),
                "has_gauss": int(has_gauss),
                "cached_gauss": float(cached_gauss),
            }

    return {"type": est_type, "params": params, "state": state}


def _restore_estimator_state(
    clf: Any,
    state: Any,
    est_type: str,
    array_attrs: tuple[str, ...],
    scalar_attrs: tuple[str, ...],
    is_fitted: bool,
) -> None:
    if not isinstance(state, dict):
        raise TypeError(f"Invalid estimator state for {est_type}")
    arrays = state.get("arrays", {})
    scalars = state.get("scalars", {})
    if not isinstance(arrays, dict) or not isinstance(scalars, dict):
        raise TypeError(f"Invalid estimator state maps for {est_type}")
    bad_arrays = set(arrays.keys()) - set(array_attrs)
    bad_scalars = set(scalars.keys()) - set(scalar_attrs)
    if bad_arrays or bad_scalars:
        raise ValueError(
            f"Unexpected state attributes for {est_type}: {sorted(bad_arrays | bad_scalars)}"
        )
    if not is_fitted:
        return
    for attr, arr_payload in arrays.items():
        setattr(clf, attr, _decode_array(arr_payload))
    for attr, val in scalars.items():
        if not _is_json_primitive(val):
            raise ValueError(f"Non-primitive state scalar {est_type}.{attr}")
        setattr(clf, attr, val)
    if est_type == "MiniBatchKMeans" and "random_state" in state:
        rs_data = state["random_state"]
        if not isinstance(rs_data, dict):
            raise ValueError("Invalid MiniBatchKMeans random_state payload")
        if rs_data.get("algo") != "MT19937":
            raise ValueError(f"Unsupported RandomState algorithm: {rs_data.get('algo')!r}")
        keys = _decode_array(rs_data.get("keys"))
        if keys.dtype != np.uint32 or keys.shape != (624,):
            raise ValueError("Invalid RandomState key array")
        pos = rs_data.get("pos")
        has_gauss = rs_data.get("has_gauss")
        cached_gauss = rs_data.get("cached_gauss")
        if (
            isinstance(pos, bool)
            or not isinstance(pos, int)
            or isinstance(has_gauss, bool)
            or not isinstance(has_gauss, int)
            or isinstance(cached_gauss, bool)
            or not isinstance(cached_gauss, (int, float))
        ):
            raise ValueError("Invalid RandomState scalar fields")
        rs = np.random.RandomState()
        rs.set_state(("MT19937", keys, pos, has_gauss, float(cached_gauss)))
        clf._random_state = rs


def _deserialize_estimator(payload: Any, is_fitted: bool) -> Any:
    if not isinstance(payload, dict):
        raise TypeError("Invalid estimator payload")
    est_type = payload.get("type")
    raw_params = payload.get("params")
    state = payload.get("state", {})

    if est_type == "SGDClassifier":
        params = _filter_params(raw_params, _SGD_PARAMS, est_type)
        lr = params.get("learning_rate")
        if lr in ("pa1", "pa2") and not _supports_sgd_pa1():
            pa_loss = "squared_hinge" if lr == "pa2" else "hinge"
            common = {
                k: v
                for k, v in params.items()
                if k in _PA_PARAMS and k not in ("C", "loss", "max_iter", "tol", "random_state")
            }
            clf: Any = _build_pa_estimator(
                random_state=params.get("random_state", 42),
                c_param=float(params.get("eta0", 1.0)),
                max_iter=params.get("max_iter", 1000),
                tol=params.get("tol", 1e-3),
                pa_loss=pa_loss,
                **common,
            )
        else:
            clf = SGDClassifier(**params)
        _restore_estimator_state(
            clf, state, est_type, _LINEAR_ARRAY_ATTRS, _LINEAR_SCALAR_ATTRS, is_fitted
        )
        return clf
    if est_type == "PassiveAggressiveClassifier":
        params = _filter_params(raw_params, _PA_PARAMS, est_type)
        common = {
            k: v
            for k, v in params.items()
            if k not in ("C", "loss", "max_iter", "tol", "random_state")
        }
        clf = _build_pa_estimator(
            random_state=params.get("random_state", 42),
            c_param=float(params.get("C", 1.0)),
            max_iter=params.get("max_iter", 1000),
            tol=params.get("tol", 1e-3),
            pa_loss=str(params.get("loss", "hinge")),
            **common,
        )
        _restore_estimator_state(
            clf, state, est_type, _LINEAR_ARRAY_ATTRS, _LINEAR_SCALAR_ATTRS, is_fitted
        )
        return clf
    if est_type == "MiniBatchKMeans":
        params = _filter_params(raw_params, _KMEANS_PARAMS, est_type)
        clf = MiniBatchKMeans(**params)
        _restore_estimator_state(
            clf, state, est_type, _KMEANS_ARRAY_ATTRS, _KMEANS_SCALAR_ATTRS, is_fitted
        )
        return clf
    raise ValueError(f"Unsupported estimator type in classifier artifact: {est_type!r}")


class ClassifierChoice(str, Enum):
    SGD = "sgd"
    PASSIVE_AGGRESSIVE = "passive_aggressive"
    INCREMENTAL_KMEANS = "incremental_kmeans"


class OnlineClassifier:
    def __init__(
        self,
        default_classes: list[int] | None = None,
        random_state: int = 42,
        choice: ClassifierChoice | str = ClassifierChoice.SGD,
        n_clusters: int | None = None,
        association_map: Any = None,
    ) -> None:
        self.choice: ClassifierChoice = (
            ClassifierChoice(choice) if isinstance(choice, str) else choice
        )
        self.random_state: int = random_state
        self.classes_: list[int] | None = (
            list(default_classes) if default_classes is not None else None
        )
        self.is_fitted: bool = False
        self.n_samples_: int = 0
        self._n_clusters_param: int | None = n_clusters
        self.association_map: Any = association_map

        if self.choice == ClassifierChoice.SGD:
            self.clf: Any = SGDClassifier(loss="log_loss", random_state=random_state)
        elif self.choice == ClassifierChoice.PASSIVE_AGGRESSIVE:
            self.clf = _build_pa_estimator(random_state=random_state)
        elif self.choice == ClassifierChoice.INCREMENTAL_KMEANS:
            k = n_clusters
            if k is None:
                k = len(self.classes_) if self.classes_ is not None else 8
            self.clf = MiniBatchKMeans(n_clusters=k, random_state=random_state)
        else:
            raise ValueError(f"Unknown classifier choice: {self.choice}")

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.__dict__.update(state)
        if "choice" not in self.__dict__:
            self.choice = ClassifierChoice.SGD
        if "n_samples_" not in self.__dict__:
            self.n_samples_ = 0
        if "_n_clusters_param" not in self.__dict__:
            self._n_clusters_param = None
        if "random_state" not in self.__dict__:
            self.random_state = 42
        if "association_map" not in self.__dict__:
            self.association_map = None

    def fit(
        self,
        X: Any,
        y: Any = None,
        classes: list[int] | None = None,
    ) -> OnlineClassifier:
        X_arr = np.asarray(X, dtype=np.float32)

        if self.choice == ClassifierChoice.INCREMENTAL_KMEANS:
            if y is not None:
                y_arr = np.asarray(y, dtype=np.int64)
                if classes is not None:
                    self.classes_ = sorted(set(classes))
                else:
                    self.classes_ = sorted(set(y_arr))
                if self._n_clusters_param is None:
                    self.clf = MiniBatchKMeans(
                        n_clusters=len(self.classes_), random_state=self.random_state
                    )
            else:
                if classes is not None:
                    self.classes_ = sorted(set(classes))
                    if self._n_clusters_param is None:
                        self.clf = MiniBatchKMeans(
                            n_clusters=len(self.classes_), random_state=self.random_state
                        )
                elif self.classes_ is None:
                    self.classes_ = list(range(int(self.clf.n_clusters)))
            self.clf.fit(X_arr)
            self.is_fitted = True
            self.n_samples_ = len(X_arr)
            return self

        if y is None:
            raise ValueError(f"y is required for {self.choice.value}")
        y_arr = np.asarray(y, dtype=np.int64)

        if classes is not None:
            self.classes_ = sorted(set(classes))
        else:
            self.classes_ = sorted(set(y_arr))

        if len(self.classes_) == 1:
            single_cls = self.classes_[0]
            self.classes_ = [0, 1] if single_cls in (0, 1) else sorted({0, single_cls})
            self.clf.partial_fit(
                X_arr, y_arr, classes=np.asarray(self.classes_, dtype=np.int64)
            )
        else:
            self.clf.fit(X_arr, y_arr)
        self.is_fitted = True
        self.n_samples_ = len(X_arr)
        return self

    def partial_fit(
        self,
        X: Any,
        y: Any = None,
        classes: list[int] | None = None,
    ) -> OnlineClassifier:
        X_arr = np.asarray(X, dtype=np.float32)

        if self.choice == ClassifierChoice.INCREMENTAL_KMEANS:
            if not self.is_fitted:
                if y is not None:
                    y_arr = np.asarray(y, dtype=np.int64)
                    if classes is not None:
                        self.classes_ = sorted(set(classes))
                    else:
                        self.classes_ = sorted(set(y_arr))
                    if self._n_clusters_param is None:
                        self.clf = MiniBatchKMeans(
                            n_clusters=len(self.classes_),
                            random_state=self.random_state,
                        )
                else:
                    if classes is not None:
                        self.classes_ = sorted(set(classes))
                        if self._n_clusters_param is None:
                            self.clf = MiniBatchKMeans(
                                n_clusters=len(self.classes_),
                                random_state=self.random_state,
                            )
                    elif self.classes_ is None:
                        self.classes_ = list(range(int(self.clf.n_clusters)))
            self.clf.partial_fit(X_arr)
            self.is_fitted = True
            self.n_samples_ += len(X_arr)
            return self

        if y is None:
            raise ValueError(f"y is required for {self.choice.value}")
        y_arr = np.asarray(y, dtype=np.int64)

        if classes is not None:
            self.classes_ = sorted(set(classes))
        elif not self.is_fitted and self.classes_ is None:
            self.classes_ = sorted(set(y_arr))

        if not self.is_fitted:
            self.clf.partial_fit(
                X_arr, y_arr, classes=np.asarray(self.classes_, dtype=np.int64)
            )
            self.is_fitted = True
        else:
            self.clf.partial_fit(X_arr, y_arr)
        self.n_samples_ += len(X_arr)
        return self

    def predict(
        self,
        X: Any,
        user_id: str | None = None,
        **kwargs: Any,
    ) -> np.ndarray:
        if not self.is_fitted:
            raise ClassifierNotTrainedError("Classifier must be fitted before predict")
        X_arr = np.asarray(X, dtype=np.float32)

        assoc = kwargs.get("association_map") or getattr(self, "association_map", None)
        if assoc is not None and self.classes_ is not None:
            probas = self.predict_proba(X_arr, user_id=user_id, **kwargs)
            best_indices = np.argmax(probas, axis=1)
            return np.asarray([self.classes_[i] for i in best_indices], dtype=np.int64)

        preds = self.clf.predict(X_arr)
        return np.asarray(preds, dtype=np.int64)

    def predict_proba(
        self,
        X: Any,
        key: tuple[str, str] | None = None,
        association_map: Any = None,
        **kwargs: Any,
    ) -> np.ndarray:
        if not self.is_fitted:
            raise ClassifierNotTrainedError(
                "Classifier must be fitted before predict_proba"
            )
        X_arr = np.asarray(X, dtype=np.float32)

        if self.choice == ClassifierChoice.PASSIVE_AGGRESSIVE:
            df = np.asarray(self.clf.decision_function(X_arr))
            if df.ndim == 1 or (df.ndim == 2 and df.shape[1] == 1):
                df_flat = df.ravel()
                p1 = 1.0 / (1.0 + np.exp(-np.clip(df_flat, -500.0, 500.0)))
                p0 = 1.0 - p1
                probas = np.column_stack([p0, p1])
            else:
                shifted = df - np.max(df, axis=1, keepdims=True)
                exp_df = np.exp(np.clip(shifted, -500.0, 500.0))
                probas = exp_df / np.sum(exp_df, axis=1, keepdims=True)
            res = np.asarray(probas, dtype=np.float64)
        elif self.choice == ClassifierChoice.INCREMENTAL_KMEANS:
            distances = np.asarray(self.clf.transform(X_arr), dtype=np.float64)
            inv_dist = 1.0 / np.maximum(distances, 1e-10)
            probas = inv_dist / np.sum(inv_dist, axis=1, keepdims=True)
            res = np.asarray(probas, dtype=np.float64)
        else:
            probas = self.clf.predict_proba(X_arr)
            res = np.asarray(probas, dtype=np.float64)

        assoc = association_map or getattr(self, "association_map", None)
        if assoc is not None:
            classes = self.classes_ if self.classes_ is not None else list(range(res.shape[1]))
            res = np.asarray(
                assoc.blend(res, X_arr, key=key, classes=classes),
                dtype=np.float64,
            )
        return res

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "format": _MODEL_FORMAT,
            "format_version": _MODEL_FORMAT_VERSION,
            "choice": self.choice.value,
            "random_state": int(self.random_state),
            "classes_": (
                [int(c) for c in self.classes_] if self.classes_ is not None else None
            ),
            "is_fitted": bool(self.is_fitted),
            "n_samples_": int(self.n_samples_),
            "_n_clusters_param": (
                int(self._n_clusters_param) if self._n_clusters_param is not None else None
            ),
            "association_map": _serialize_association_map(self.association_map),
            "estimator": _serialize_estimator(self.clf, self.is_fitted),
        }
        encoded = json.dumps(payload, allow_nan=False).encode("utf-8")
        fd, tmp_name = tempfile.mkstemp(dir=p.parent, prefix=f".{p.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(encoded)
            os.replace(tmp_name, p)
        except Exception:
            Path(tmp_name).unlink(missing_ok=True)
            raise

    def export_for_edge(self, output_dir: str | Path) -> dict[str, Any]:
        if not self.is_fitted:
            raise ClassifierNotTrainedError("Classifier must be fitted before export_for_edge")
        from geolearn.edge import export_edge_model

        return export_edge_model(self, output_dir)

    @classmethod
    def load(cls, path: str | Path) -> OnlineClassifier:
        raw = Path(path).read_bytes()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(
                "Refusing to load non-JSON or legacy pickle classifier artifact; "
                "retrain and save using safe JSON format"
            ) from exc

        if not isinstance(payload, dict):
            raise TypeError("Invalid classifier artifact: expected JSON object")
        if (
            payload.get("format") != _MODEL_FORMAT
            or payload.get("format_version") != _MODEL_FORMAT_VERSION
        ):
            raise ValueError(
                "Unsupported or legacy classifier artifact format; "
                f"expected {_MODEL_FORMAT} v{_MODEL_FORMAT_VERSION}"
            )

        raw_choice = payload.get("choice", ClassifierChoice.SGD.value)
        if not isinstance(raw_choice, str):
            raise TypeError("Invalid classifier choice")
        choice = ClassifierChoice(raw_choice)

        raw_random_state = payload.get("random_state", 42)
        if isinstance(raw_random_state, bool) or not isinstance(raw_random_state, int):
            raise TypeError("Invalid random_state")

        raw_classes = payload.get("classes_")
        if raw_classes is not None:
            if not isinstance(raw_classes, list) or not all(
                isinstance(c, int) and not isinstance(c, bool) for c in raw_classes
            ):
                raise ValueError("Invalid classes_ list")
            classes: list[int] | None = list(raw_classes)
        else:
            classes = None

        is_fitted = payload.get("is_fitted", False)
        if not isinstance(is_fitted, bool):
            raise TypeError("Invalid is_fitted flag")

        raw_n_samples = payload.get("n_samples_", 0)
        if isinstance(raw_n_samples, bool) or not isinstance(raw_n_samples, int):
            raise TypeError("Invalid n_samples_")

        raw_n_clusters = payload.get("_n_clusters_param")
        if raw_n_clusters is not None and (
            isinstance(raw_n_clusters, bool) or not isinstance(raw_n_clusters, int)
        ):
            raise ValueError("Invalid _n_clusters_param")

        assoc = _deserialize_association_map(payload.get("association_map"))
        estimator = _deserialize_estimator(payload.get("estimator"), is_fitted=is_fitted)

        obj = cls.__new__(cls)
        obj.choice = choice
        obj.random_state = raw_random_state
        obj.classes_ = classes
        obj.is_fitted = is_fitted
        obj.n_samples_ = raw_n_samples
        obj._n_clusters_param = raw_n_clusters
        obj.association_map = assoc
        obj.clf = estimator
        return obj

