import json
from pathlib import Path
from typing import Annotated

import keyring
import pytest
from pydantic import BaseModel, Field

from triconfig import (
    ConfigBase,
    ConfigError,
    ConfigRoot,
    ScopedValueResolver,
    ScopedVar,
    StrP,
    StrPWithVar,
    UserVariablesMixin,
    VariableResolutionError,
    VariablesMixin,
    load_config,
)


class _VariablesRoot(ConfigRoot, UserVariablesMixin):
    substitute_user_variables = False

    plain: StrP = "${PLAIN_VAR}"
    value: StrPWithVar = "unset"


class _SubstitutingRoot(ConfigRoot, UserVariablesMixin):
    plain: StrP = "${PLAIN_VAR}"
    value: StrPWithVar = "unset"


class _PlaceholderRoot(ConfigRoot, VariablesMixin):
    value: Annotated[StrPWithVar, ScopedVar("TOKEN")] = "${TOKEN}"


class _ScopedInheritedChild(ConfigBase):
    url: StrPWithVar = "${HOST}"


class _ScopedInheritedRoot(ConfigRoot, VariablesMixin):
    child: Annotated[_ScopedInheritedChild, ScopedVar("HOST")] = Field(default_factory=_ScopedInheritedChild)
    outside: StrPWithVar = "plain"


class _ScalarSubstitutionRoot(ConfigRoot, UserVariablesMixin):
    value: StrPWithVar = "unset"


class _ScopedChild(ConfigBase):
    scoped_url: Annotated[StrPWithVar, ScopedVar("TOKEN")] = "${TOKEN}"
    final_value: Annotated[StrPWithVar, ScopedVar("RAW")] = "${RAW}"


class _ScopedRoot(ConfigRoot, UserVariablesMixin):
    global_ref: StrPWithVar = "${GLOBAL}"
    outside: StrPWithVar = "${TOKEN}"
    child: _ScopedChild = Field(default_factory=_ScopedChild)


class _SimpleScopedRoot(ConfigRoot, VariablesMixin):
    url: Annotated[StrPWithVar, ScopedVar("HOST")] = "${HOST}"


class _RecordingResolver(ScopedValueResolver):
    def __init__(self, values: dict[str, str]) -> None:
        self.values = dict(values)
        self.events: list[str] = []
        self.calls: list[tuple[ConfigRoot, BaseModel | None, BaseModel, str]] = []
        self.initialized_with: ConfigRoot | None = None
        self.finished_with: ConfigRoot | None = None

    def initialize(self, config_root: ConfigRoot) -> None:
        self.events.append("initialize")
        self.initialized_with = config_root

    def resolve(self, root: ConfigRoot, parent: BaseModel | None, current: BaseModel, var_name: str) -> str:
        self.calls.append((root, parent, current, var_name))
        return self.values[var_name]

    def finish(self, config_root: ConfigRoot) -> None:
        self.events.append("finish")
        self.finished_with = config_root


def _write(path: Path, payload: object) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_user_variables_resolve_sources_substitute_and_stay_private(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert UserVariablesMixin.substitute_user_variables is True
    monkeypatch.setenv("TCFG_MY_TOKEN", "env-secret")
    monkeypatch.setattr(keyring, "get_password", lambda _service, _user: "keyring-secret")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "secret.txt").write_text("file-secret\r\n\r\n", encoding="utf-8")
    path = _write(
        tmp_path / "config.jsonc",
        {
            "variables": {
                "ENV": {"env": "TCFG_MY_TOKEN"},
                "KEY": {"keyring-service": "svc", "keyring-user": "usr"},
                "TEXT": {"text": "text-value"},
                "FILE": {"file": "secret.txt"},
            },
            "value": "${ENV}/${KEY}/${TEXT}/${FILE}/$$literal",
        },
    )

    unsubstituted = load_config(_VariablesRoot, [path]).config
    assert isinstance(unsubstituted, _VariablesRoot)
    assert unsubstituted.plain == "${PLAIN_VAR}"
    assert unsubstituted.value == "${ENV}/${KEY}/${TEXT}/${FILE}/$$literal"
    expected_values = {
        "ENV": "env-secret",
        "KEY": "keyring-secret",
        "TEXT": "text-value",
        "FILE": "file-secret",
    }
    assert unsubstituted.user_variable_values == expected_values
    with pytest.raises(TypeError):
        unsubstituted.user_variable_values["ENV"] = "changed"  # ty:ignore[invalid-assignment]
    for rendered in (
        str(unsubstituted.model_dump()),
        unsubstituted.model_dump_json(),
        unsubstituted.to_json(exclude_unset=False),
        repr(unsubstituted),
        str(unsubstituted),
    ):
        assert "env-secret" not in rendered
        assert "keyring-secret" not in rendered
        assert "file-secret" not in rendered

    substituted = load_config(_SubstitutingRoot, [path]).config
    assert isinstance(substituted, _SubstitutingRoot)
    assert substituted.value == "env-secret/keyring-secret/text-value/file-secret/$literal"
    assert substituted.plain == "${PLAIN_VAR}"
    assert substituted.user_variable_values == expected_values


def test_user_variable_failures_are_aggregated_eagerly_and_do_not_leak_values(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("TCFG_MISSING_ENV", raising=False)
    monkeypatch.setattr(keyring, "get_password", lambda _service, _user: None)
    missing_file = tmp_path / "missing.txt"
    secret = "super-secret-value"
    path = _write(
        tmp_path / "config.jsonc",
        {
            "variables": {
                "E": {"env": "TCFG_MISSING_ENV"},
                "F": {"file": str(missing_file)},
                "K": {"keyring-service": "svc", "keyring-user": "usr"},
                "T": {"text": secret},
            }
        },
    )

    with pytest.raises(VariableResolutionError) as exc_info:
        load_config(_VariablesRoot, [path])

    assert isinstance(exc_info.value, ConfigError)
    assert exc_info.value.failures == [
        "E: env var 'TCFG_MISSING_ENV' not set",
        f"F: could not read {missing_file}: No such file or directory",
        "K: keyring entry (svc / usr) not found",
    ]
    assert exc_info.value.__cause__ is None
    assert secret not in str(exc_info.value)


def test_substituted_values_are_revalidated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TCFG_EMPTY_VALUE", "")
    path = _write(
        tmp_path / "config.jsonc",
        {"variables": {"VALUE": {"env": "TCFG_EMPTY_VALUE"}}, "value": "${VALUE}"},
    )

    with pytest.raises(ConfigError, match="invalid value after placeholder resolution"):
        load_config(_ScalarSubstitutionRoot, [path])


def test_scoped_annotation_applies_to_descendants_without_leaking(tmp_path: Path) -> None:
    valid = _write(tmp_path / "valid.jsonc", {"child": {"url": "https://${HOST}"}})
    config = load_config(_ScopedInheritedRoot, [valid]).config
    assert isinstance(config, _ScopedInheritedRoot)
    assert config.child.url == "https://${HOST}"

    invalid = _write(tmp_path / "invalid.jsonc", {"outside": "${HOST}"})
    with pytest.raises(ConfigError, match="undefined variable.*in placeholder.*HOST"):
        load_config(_ScopedInheritedRoot, [invalid])


def test_user_variable_definitions_merge_before_resolution(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("TCFG_OVERRIDDEN", raising=False)
    first = _write(tmp_path / "first.jsonc", {"variables": {"TOKEN": {"env": "TCFG_OVERRIDDEN"}}})
    second = _write(tmp_path / "second.jsonc", {"variables": {"TOKEN": {"text": "final"}}})

    config = load_config(_VariablesRoot, [first, second]).config

    assert isinstance(config, _VariablesRoot)
    assert config.user_variable_values == {"TOKEN": "final"}


def test_placeholder_validation_and_variables_mixin_without_user_variables(tmp_path: Path) -> None:
    assert "user_variables" not in _PlaceholderRoot.model_fields

    valid = _write(tmp_path / "valid.jsonc", {"value": "${TOKEN}"})
    config = load_config(_PlaceholderRoot, [valid]).config
    assert isinstance(config, _PlaceholderRoot)
    assert config.value == "${TOKEN}"

    undefined = _write(tmp_path / "undefined.jsonc", {"value": "${UNDEFINED}"})
    with pytest.raises(ConfigError, match="undefined variable.*in placeholder.*UNDEFINED"):
        load_config(_PlaceholderRoot, [undefined])

    extra_mapping = _write(tmp_path / "mapping.jsonc", {"value": "plain", "variables": {}})
    with pytest.raises(ConfigError, match="variables"):
        load_config(_PlaceholderRoot, [extra_mapping])


def test_scoped_resolver_lifecycle_context_and_precedence(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    resolver = _RecordingResolver({"TOKEN": "scoped-token", "RAW": "pa$$word/${GLOBAL}/$5"})
    monkeypatch.setattr(_ScopedRoot, "scoped_value_resolver", resolver)
    path = _write(
        tmp_path / "config.jsonc",
        {
            "variables": {
                "GLOBAL": {"text": "global"},
                "TOKEN": {"text": "global-token"},
                "RAW": {"text": "global-raw"},
            }
        },
    )

    config = load_config(_ScopedRoot, [path]).config

    assert isinstance(config, _ScopedRoot)
    assert config.global_ref == "global"
    assert config.outside == "global-token"
    assert config.child.scoped_url == "scoped-token"
    assert config.child.final_value == "pa$$word/${GLOBAL}/$5"
    expected_values = {"GLOBAL": "global", "TOKEN": "global-token", "RAW": "global-raw"}
    assert config.user_variable_values == expected_values
    assert resolver.events == ["initialize", "finish"]
    assert isinstance(resolver.initialized_with, _ScopedRoot)
    assert resolver.initialized_with.user_variable_values == expected_values
    assert isinstance(resolver.finished_with, _ScopedRoot)
    assert resolver.finished_with.child.scoped_url == "scoped-token"
    assert [name for *_, name in resolver.calls] == ["TOKEN", "RAW"]
    assert all(
        type(root) is _ScopedRoot and type(parent) is _ScopedRoot and type(current) is _ScopedChild
        for root, parent, current, _ in resolver.calls
    )


def test_scoped_resolver_finish_runs_when_resolution_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    resolver = _RecordingResolver({})
    monkeypatch.setattr(_SimpleScopedRoot, "scoped_value_resolver", resolver)
    path = _write(tmp_path / "config.jsonc", {})

    with pytest.raises(ConfigError):
        load_config(_SimpleScopedRoot, [path])

    assert resolver.events == ["initialize", "finish"]
