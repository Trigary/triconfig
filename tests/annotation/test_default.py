from dataclasses import FrozenInstanceError

import pytest

from triconfig import DefaultVal


def test_unset_is_a_singleton() -> None:
    assert DefaultVal.UnsetType() is DefaultVal.UNSET


def test_from_compares_by_path_and_is_immutable() -> None:
    reference = DefaultVal.From("defaults.prompt")

    assert reference == DefaultVal.From("defaults.prompt")
    assert reference != DefaultVal.From("defaults.timeout")
    assert len({reference, DefaultVal.From("defaults.prompt")}) == 1
    with pytest.raises(FrozenInstanceError):
        reference.path = "changed"  # ty:ignore[invalid-assignment]
