import json
from pathlib import Path
from typing import Annotated

import pytest
from pydantic import Field, ValidationError

from triconfig import (
    ConfigBase,
    ConfigDefaultError,
    ConfigRoot,
    DefaultsMixin,
    DefaultVal,
    StrP,
    load_config,
)


class _Timeout(ConfigBase):
    seconds: int = Field(gt=0)
    reason: StrP = "timed out"


class _Defaults(ConfigBase):
    prompt: StrP | None = None
    timeout: _Timeout | None = None


class _Ask(ConfigBase):
    prompt: Annotated[StrP | None, DefaultVal.From("defaults.prompt")] = DefaultVal.UNSET
    timeout: Annotated[_Timeout | None, DefaultVal.From("defaults.timeout")] = DefaultVal.UNSET


class _Entry(ConfigBase):
    name: StrP
    ask: _Ask = Field(default_factory=_Ask)


class _App(ConfigRoot, DefaultsMixin):
    defaults: _Defaults = Field(default_factory=_Defaults)
    entries: list[_Entry] = Field(default_factory=list)


class _DefaultedChild(ConfigBase):
    value: Annotated[str | None, DefaultVal.From("preferred")] = DefaultVal.UNSET


class _Containers(ConfigRoot, DefaultsMixin):
    preferred: str = "root"
    items: list[_DefaultedChild] = Field(default_factory=list)
    mapping: dict[str, _DefaultedChild] = Field(default_factory=dict)
    unique: frozenset[_DefaultedChild] = frozenset()


class _UnannotatedUnset(ConfigRoot, DefaultsMixin):
    value: int | None = DefaultVal.UNSET


class _MergeRoot(ConfigRoot, DefaultsMixin):
    base: int = 1
    value: Annotated[int | None, DefaultVal.From("base")] = DefaultVal.UNSET
    optional: int | None = None


class _BadPath(ConfigRoot, DefaultsMixin):
    value: Annotated[int, DefaultVal.From("missing.path")] = DefaultVal.UNSET


class _ScalarPath(ConfigRoot, DefaultsMixin):
    count: int = 1
    value: Annotated[int, DefaultVal.From("count.nested")] = DefaultVal.UNSET


class _SelfReference(ConfigRoot, DefaultsMixin):
    value: Annotated[int, DefaultVal.From("value")] = DefaultVal.UNSET


class _DependentDefault(ConfigRoot, DefaultsMixin):
    first: Annotated[int, DefaultVal.From("second")] = DefaultVal.UNSET
    second: Annotated[int, DefaultVal.From("third")] = DefaultVal.UNSET
    third: int = 3


class _InvalidDefault(ConfigRoot, DefaultsMixin):
    base: int = -1
    value: Annotated[int, Field(gt=0), DefaultVal.From("base")] = DefaultVal.UNSET


def _load[M: ConfigRoot](cls: type[M], tmp_path: Path, payload: object) -> M:
    path = tmp_path / "config.jsonc"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return load_config(cls, [path]).config


def test_defaults_resolve_nested_paths_and_preserve_explicit_values(tmp_path: Path) -> None:
    config = _load(
        _App,
        tmp_path,
        {
            "defaults": {"prompt": "global prompt", "timeout": {"seconds": 30}},
            "entries": [
                {"name": "inherited"},
                {"name": "nulls", "ask": {"prompt": None, "timeout": None}},
                {"name": "own", "ask": {"prompt": "own", "timeout": {"seconds": 5}}},
            ],
        },
    )

    inherited, nulls, own = config.entries
    assert inherited.ask.prompt == "global prompt"
    assert isinstance(inherited.ask.timeout, _Timeout)
    assert inherited.ask.timeout.seconds == 30
    assert inherited.ask.timeout.reason == "timed out"
    assert nulls.ask.prompt is None
    assert nulls.ask.timeout is None
    assert own.ask.prompt == "own"
    assert own.ask.timeout is not None
    assert own.ask.timeout.seconds == 5


def test_defaults_resolve_in_containers_and_unannotated_unset_becomes_none(tmp_path: Path) -> None:
    config = _load(
        _Containers,
        tmp_path,
        {"preferred": "root", "items": [{}], "mapping": {"key": {}}, "unique": [{}]},
    )

    assert config.items[0].value == "root"
    assert config.mapping["key"].value == "root"
    assert isinstance(config.unique, frozenset)
    assert next(iter(config.unique)).value == "root"

    unset = _load(_UnannotatedUnset, tmp_path, {})
    assert unset.value is None


def test_invalid_default_references_and_values_are_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.jsonc"
    path.write_text("{}", encoding="utf-8")

    with pytest.raises(ConfigDefaultError, match="unknown field 'missing'"):
        load_config(_BadPath, [path])
    with pytest.raises(ConfigDefaultError, match="path is invalid"):
        load_config(_ScalarPath, [path])
    with pytest.raises(ConfigDefaultError, match="must not depend on another reference"):
        load_config(_SelfReference, [path])
    with pytest.raises(ConfigDefaultError, match="must not depend on another reference"):
        load_config(_DependentDefault, [path])
    with pytest.raises(ConfigDefaultError, match="invalid default value") as exc_info:
        load_config(_InvalidDefault, [path])
    assert isinstance(exc_info.value.__cause__, ValidationError)


def test_resolved_defaults_do_not_override_earlier_explicit_merge_values(tmp_path: Path) -> None:
    first = tmp_path / "first.jsonc"
    first.write_text(json.dumps({"base": 10, "value": 3, "optional": 4}), encoding="utf-8")
    second = tmp_path / "second.jsonc"
    second.write_text(json.dumps({"base": 1}), encoding="utf-8")

    merged = load_config(_MergeRoot, [first, second]).config

    assert merged.base == 1
    assert merged.value == 3
    assert merged.optional == 4
