from pathlib import Path
from typing import Annotated

import pytest
from pydantic import AliasChoices, Field

from triconfig import (
    ConfigBase,
    ConfigError,
    ConfigRoot,
    DefaultsMixin,
    DefaultVal,
    EnvOverrideAllowed,
    EnvOverridesMixin,
    load_config,
)


class _PlainRoot(ConfigRoot):
    value: Annotated[str, EnvOverrideAllowed()] = "default"


class _PolicyRoot(ConfigRoot, EnvOverridesMixin):
    env_prefix = "TCFG_APP_"
    allowed: Annotated[str, EnvOverrideAllowed()] = "default"
    denied: Annotated[str, EnvOverrideAllowed(False)] = "default"
    plain: str = "default"


class _OverridableChild(ConfigBase):
    allowed: Annotated[str, EnvOverrideAllowed()] = "default"
    plain: str = "default"


class _NestedRoot(ConfigRoot, EnvOverridesMixin):
    env_prefix = "TCFG_NEST_"
    env_override_all = True
    allowed_child: Annotated[_OverridableChild, EnvOverrideAllowed()] = Field(default_factory=_OverridableChild)
    denied_child: Annotated[_OverridableChild, EnvOverrideAllowed(False)] = Field(default_factory=_OverridableChild)


class _PlainChild(ConfigBase):
    value: str = "default"


class _ContainerAliasRoot(ConfigRoot, EnvOverridesMixin):
    env_prefix = "TCFG_CONTAINER_"
    env_override_all = True
    items: list[_PlainChild] = Field(default_factory=list)
    mapping: dict[str, _PlainChild] = Field(default_factory=dict)
    choice: str = Field(default="default", validation_alias=AliasChoices("choice_alias", "other_alias"))


class _ShapesRoot(ConfigRoot, EnvOverridesMixin):
    env_prefix = "TCFG_SHAPES_"
    env_override_all = True
    text: str = "default"
    json_text: str = "default"
    number: int = 0
    flag: bool = False
    path: Path = Path("default")
    items: list[int] = Field(default_factory=list)
    pair: tuple[str, ...] = ()
    unique: set[int] = Field(default_factory=set)


class _PlainIntChild(ConfigBase):
    value: int = 0


class _InvalidEnvRoot(ConfigRoot, EnvOverridesMixin):
    env_prefix = "TCFG_INVALID_"
    env_override_all = True
    good: int = 0
    nested: _PlainIntChild = Field(default_factory=_PlainIntChild)


class _DefaultChild(ConfigBase):
    value: Annotated[str | None, DefaultVal.From("global_value")] = DefaultVal.UNSET


class _EnvAndDefaultsRoot(ConfigRoot, EnvOverridesMixin, DefaultsMixin):
    env_prefix = "TCFG_DEFAULT_"
    env_override_all = True
    global_value: str = "file-default"
    child: _DefaultChild = Field(default_factory=_DefaultChild)


def _load(cls: type[ConfigRoot], tmp_path: Path, content: str = "{}") -> ConfigRoot:
    path = tmp_path / "config.jsonc"
    path.write_text(content, encoding="utf-8")
    return load_config(cls, [path]).config


def test_overrides_require_root_mixin_and_are_controlled_by_annotations(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert EnvOverridesMixin.env_override_all is False

    monkeypatch.setenv("VALUE", "from-env")
    plain = _load(_PlainRoot, tmp_path, '{"value": "from-file"}')
    assert isinstance(plain, _PlainRoot)
    assert plain.value == "from-file"

    monkeypatch.setenv("TCFG_APP_ALLOWED", "allowed-env")
    monkeypatch.setenv("TCFG_APP_DENIED", "denied-env")
    monkeypatch.setenv("TCFG_APP_PLAIN", "plain-env")
    config = _load(_PolicyRoot, tmp_path)
    assert isinstance(config, _PolicyRoot)
    assert config.allowed == "allowed-env"
    assert config.denied == "default"
    assert config.plain == "default"


def test_nested_policy_inheritance_and_descendant_override(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TCFG_NEST_ALLOWED_CHILD__ALLOWED", "allowed-env")
    monkeypatch.setenv("TCFG_NEST_ALLOWED_CHILD__PLAIN", "plain-env")
    monkeypatch.setenv("TCFG_NEST_DENIED_CHILD__ALLOWED", "child-allowed-env")
    monkeypatch.setenv("TCFG_NEST_DENIED_CHILD__PLAIN", "denied-plain-env")

    config = _load(_NestedRoot, tmp_path)

    assert isinstance(config, _NestedRoot)
    assert config.allowed_child.allowed == "allowed-env"
    assert config.allowed_child.plain == "plain-env"
    assert config.denied_child.allowed == "child-allowed-env"
    assert config.denied_child.plain == "default"


def test_overrides_traverse_containers_and_respect_field_alias_priority(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("TCFG_CONTAINER_ITEMS__0__VALUE", "first-env")
    monkeypatch.setenv("TCFG_CONTAINER_ITEMS__1__VALUE", "second-env")
    monkeypatch.setenv("TCFG_CONTAINER_MAPPING__KEY__VALUE", "mapped-env")
    monkeypatch.setenv("TCFG_CONTAINER_CHOICE", "field-env")
    monkeypatch.setenv("TCFG_CONTAINER_CHOICE_ALIAS", "alias-env")
    content = '{"items": [{"value": "a"}, {"value": "b"}], "mapping": {"key": {"value": "c"}}}'

    config = _load(_ContainerAliasRoot, tmp_path, content)
    assert isinstance(config, _ContainerAliasRoot)
    assert [item.value for item in config.items] == ["first-env", "second-env"]
    assert config.mapping["key"].value == "mapped-env"
    assert config.choice == "field-env"

    monkeypatch.delenv("TCFG_CONTAINER_CHOICE")
    alias_only = _load(_ContainerAliasRoot, tmp_path, content)
    assert isinstance(alias_only, _ContainerAliasRoot)
    assert alias_only.choice == "alias-env"


def test_environment_values_are_parsed_and_explicit_empty_values_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("TCFG_SHAPES_TEXT", "")
    monkeypatch.setenv("TCFG_SHAPES_JSON_TEXT", '{"not": "json"}')
    monkeypatch.setenv("TCFG_SHAPES_NUMBER", "42")
    monkeypatch.setenv("TCFG_SHAPES_FLAG", "true")
    monkeypatch.setenv("TCFG_SHAPES_PATH", "123")
    monkeypatch.setenv("TCFG_SHAPES_ITEMS", "[1, 2, 3]")
    monkeypatch.setenv("TCFG_SHAPES_PAIR", '["a", "b"]')
    monkeypatch.setenv("TCFG_SHAPES_UNIQUE", "[1, 2, 2]")

    config = _load(_ShapesRoot, tmp_path, '{"text": "from-file"}')

    assert isinstance(config, _ShapesRoot)
    assert config.text == ""
    assert config.json_text == '{"not": "json"}'
    assert config.number == 42
    assert config.flag is True
    assert config.path == Path("123")
    assert config.items == [1, 2, 3]
    assert config.pair == ("a", "b")
    assert config.unique == {1, 2}
    assert isinstance(config.unique, set)


def test_invalid_overrides_report_the_failing_field_and_environment_variable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("TCFG_INVALID_GOOD", "1")
    monkeypatch.setenv("TCFG_INVALID_NESTED__VALUE", "not-an-int")

    with pytest.raises(ConfigError) as exc_info:
        _load(_InvalidEnvRoot, tmp_path)
    message = str(exc_info.value)
    assert "invalid environment override" in message
    assert "nested.value via TCFG_INVALID_NESTED__VALUE" in message
    assert "good via TCFG_INVALID_GOOD" not in message

    monkeypatch.setenv("TCFG_SHAPES_ITEMS", "[1,")
    with pytest.raises(ConfigError) as list_exc_info:
        _load(_ShapesRoot, tmp_path)
    assert "items via TCFG_SHAPES_ITEMS" in str(list_exc_info.value)


def test_overrides_are_applied_before_default_resolution(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TCFG_DEFAULT_GLOBAL_VALUE", "from-env")

    config = _load(_EnvAndDefaultsRoot, tmp_path)

    assert isinstance(config, _EnvAndDefaultsRoot)
    assert config.global_value == "from-env"
    assert config.child.value == "from-env"
