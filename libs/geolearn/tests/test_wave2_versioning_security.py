"""Targeted security unit tests for ModelVersionManager key validation (ML-02)."""

from __future__ import annotations

from pathlib import Path

import pytest

from geolearn.versioning import ModelVersionManager


@pytest.mark.parametrize(
    "bad_key",
    [
        ("../etc", "passwd"),
        ("wheat", "../../evil"),
        ("wheat", "region", ".."),
        ("wheat/evil", "region"),
        ("wheat\\evil", "region"),
        "../escape.region",
        "wheat__../evil",
        ("bad key", "region"),
    ],
)
def test_normalize_key_rejects_traversal_and_invalid_chars(
    bad_key: tuple[str, ...] | str,
) -> None:
    with pytest.raises(ValueError):
        ModelVersionManager._normalize_key(bad_key)


def test_key_dir_rejects_escape_from_models_dir(tmp_path: Path) -> None:
    mgr = ModelVersionManager(tmp_path)
    with pytest.raises(ValueError):
        mgr._key_dir(("wheat", "../escape"))
