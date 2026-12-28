import json

import pytest
from frozendict import frozendict
from pydantic import ValidationError

from triconfig import ConfigBase, FrozenDict, MultiValue


class _FrozenMapping(ConfigBase):
    value: FrozenDict[str, str | None]


class _Multi(ConfigBase):
    value: MultiValue[int | None]


def test_frozen_dict_validates_is_immutable_and_serializes_as_object() -> None:
    model = _FrozenMapping.model_validate({"value": {"a": "b", "c": None}})

    assert isinstance(model.value, frozendict)
    assert model.value == {"a": "b", "c": None}
    assert _FrozenMapping.model_validate({"value": frozendict({"a": "b"})}).value == {"a": "b"}
    with pytest.raises(TypeError):
        model.value["a"] = "changed"  # ty:ignore[invalid-assignment]

    dumped = model.model_dump(mode="json")
    assert type(dumped["value"]) is dict
    assert json.loads(model.model_dump_json()) == {"value": {"a": "b", "c": None}}

    with pytest.raises(ValidationError):
        _FrozenMapping.model_validate({"value": ["a"]})
    with pytest.raises(ValidationError):
        _FrozenMapping.model_validate({"value": {"a": 1}})


def test_multi_value_normalizes_validates_rejects_empty_and_serializes_as_array() -> None:
    assert _Multi.model_validate({"value": 7}).value == (7,)
    assert _Multi.model_validate({"value": None}).value == (None,)
    assert _Multi.model_validate({"value": [1, None, 2]}).value == (1, None, 2)
    assert _Multi.model_validate({"value": (1, 2)}).value == (1, 2)

    for empty in ([], ()):
        with pytest.raises(ValidationError):
            _Multi.model_validate({"value": empty})
    with pytest.raises(ValidationError):
        _Multi.model_validate({"value": ["not-an-int"]})

    dumped = _Multi.model_validate({"value": [1, None]}).model_dump(mode="json")
    assert type(dumped["value"]) is list
    assert dumped["value"] == [1, None]
