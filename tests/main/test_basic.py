import json
from typing import Literal

import pytest
from pydantic import ValidationError

from triconfig import ConfigBase, ConfigRoot, ConfigRootMixin


class _User(ConfigBase):
    display_name: str
    kind: Literal["fixed"] = "fixed"
    count: int = 5


class _Root(ConfigRoot):
    display_name: str
    kind: Literal["fixed"] = "fixed"
    count: int = 5


def test_config_base_accepts_aliases_rejects_extra_fields_and_is_frozen() -> None:
    from_alias = _User.model_validate({"display-name": "Ada"})
    from_name = _User.model_validate({"display_name": "Grace"})

    assert from_alias.display_name == "Ada"
    assert from_name.display_name == "Grace"
    with pytest.raises(ValidationError):
        _User.model_validate({"unknown": 1})
    with pytest.raises(ValidationError):
        from_alias.display_name = "changed"  # ty:ignore[invalid-assignment]


def test_config_root_to_json_serializes_with_filters_and_aliases() -> None:
    config = _Root(display_name="Ada")

    assert config.to_json() == '{\n  "display-name": "Ada"\n}'
    assert not config.to_json().endswith("\n")
    assert config.to_json(trailing_newline=True).endswith("\n")
    assert json.loads(config.to_json(exclude_unset=False)) == {
        "display-name": "Ada",
        "kind": "fixed",
        "count": 5,
    }
    assert json.loads(config.to_json(exclude_unset=False, exclude_defaults=True)) == {
        "display-name": "Ada",
        "kind": "fixed",
    }
    explicit = _Root(display_name="Ada", count=5)
    assert list(json.loads(explicit.to_json())) == ["display-name", "count"]
    assert json.loads(explicit.to_json(by_alias=False)) == {
        "display_name": "Ada",
        "count": 5,
    }
    assert json.loads(config.to_json(exclude={"count"}, exclude_unset=False)) == {
        "display-name": "Ada",
        "kind": "fixed",
    }
    assert json.loads(config.to_json(include={"display_name"})) == {"display-name": "Ada"}
    assert "Adé" in _Root(display_name="Adé").to_json()


def test_config_root_mixin_default_hooks_are_noops() -> None:
    config = ConfigRoot()

    assert ConfigRootMixin.get_mixin_resolving_priority() == 0
    assert ConfigRootMixin.apply_mixin_resolving(config) is config
    assert ConfigRootMixin.apply_mixin_validation(config) is None
