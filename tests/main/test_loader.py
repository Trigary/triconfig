from pathlib import Path

import pytest
from pydantic import Field, ValidationError

from triconfig import ConfigBase, ConfigError, ConfigRoot, ConfigRootMixin, load_config


class _Limits(ConfigBase):
    retries: int = 1
    reason: str = "default"


class _Root(ConfigRoot):
    name: str = "default"
    limits: _Limits = Field(default_factory=_Limits)


def _write(directory: Path, name: str, content: str) -> Path:
    path = directory / name
    path.write_text(content, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("filename", "content", "expected_name"),
    [
        ("c.jsonc", '{\n // comment\n "name": "jsonc",\n}', "jsonc"),
        ("c.yaml", "name: yaml\n", "yaml"),
        ("c.toml", 'name = "toml"\n', "toml"),
        ("C.YML", "name: upper\n", "upper"),
    ],
)
def test_loads_supported_config_formats(tmp_path: Path, filename: str, content: str, expected_name: str) -> None:
    path = _write(tmp_path, filename, content)

    loaded = load_config(_Root, [path])

    assert loaded.config.name == expected_name
    assert loaded.loaded_paths == (path.resolve(),)


def test_load_config_accepts_path_sequence(tmp_path: Path) -> None:
    path = _write(tmp_path, "c.yaml", "name: tuple\n")

    loaded = load_config(_Root, (path,))

    assert loaded.config.name == "tuple"
    assert loaded.loaded_paths == (path.resolve(),)


def test_empty_yaml_uses_defaults_and_explicit_null_root_is_rejected(tmp_path: Path) -> None:
    empty = _write(tmp_path, "empty.yaml", "")
    loaded = load_config(_Root, [empty])
    assert loaded.config.name == "default"
    assert loaded.config.limits == _Limits()

    for content in ("null\n", "~\n", "---\n"):
        path = _write(tmp_path, "bad.yaml", content)
        with pytest.raises(ConfigError, match="config root must be an object"):
            load_config(_Root, [path])


def test_later_files_override_earlier_files_and_merge_nested_models(tmp_path: Path) -> None:
    first = _write(tmp_path, "first.json", '{"name": "first", "limits": {"retries": 3, "reason": "custom"}}')
    second = _write(tmp_path, "second.json", '{"name": "second", "limits": {"retries": 5}}')

    loaded = load_config(_Root, [first, second])

    assert loaded.config.name == "second"
    assert loaded.config.limits.retries == 5
    assert loaded.config.limits.reason == "custom"
    assert loaded.loaded_paths == (first.resolve(), second.resolve())


def test_loader_errors_report_context_and_cause(tmp_path: Path) -> None:
    missing = tmp_path / "missing.jsonc"
    with pytest.raises(ConfigError) as missing_exc:
        load_config(_Root, [missing])
    assert str(missing.resolve()) in str(missing_exc.value)
    assert isinstance(missing_exc.value.__cause__, FileNotFoundError)

    malformed = _write(tmp_path, "malformed.jsonc", "{ invalid")
    with pytest.raises(ConfigError) as malformed_exc:
        load_config(_Root, [malformed])
    assert str(malformed.resolve()) in str(malformed_exc.value)
    assert malformed_exc.value.__cause__ is not None

    unsupported = _write(tmp_path, "c.ini", "name = ini")
    with pytest.raises(ConfigError, match="unsupported config file extension"):
        load_config(_Root, [unsupported])

    with pytest.raises(ConfigError, match="at least one config path is required"):
        load_config(_Root, [])

    invalid_schema = _write(tmp_path, "invalid.jsonc", '{"unknown": 1}')
    with pytest.raises(ConfigError) as schema_exc:
        load_config(_Root, [invalid_schema])
    assert isinstance(schema_exc.value.__cause__, ValidationError)


def test_custom_mixin_hooks_run_in_priority_order(tmp_path: Path) -> None:
    calls: list[str] = []

    class _Second(ConfigRootMixin):
        @classmethod
        def get_mixin_resolving_priority(cls) -> int:
            return 2

        @classmethod
        def apply_mixin_resolving[M: ConfigRoot](cls, config: M) -> M:
            calls.append("resolve-second")
            return config

        @classmethod
        def apply_mixin_validation(cls, config: ConfigRoot) -> None:
            calls.append("validate-second")

    class _First(ConfigRootMixin):
        @classmethod
        def get_mixin_resolving_priority(cls) -> int:
            return 1

        @classmethod
        def apply_mixin_resolving[M: ConfigRoot](cls, config: M) -> M:
            calls.append("resolve-first")
            return config

        @classmethod
        def apply_mixin_validation(cls, config: ConfigRoot) -> None:
            calls.append("validate-first")

    class _Hybrid(ConfigRoot, _Second, _First):
        pass

    path = _write(tmp_path, "c.jsonc", "{}")
    load_config(_Hybrid, [path])
    assert calls == ["resolve-first", "resolve-second", "validate-first", "validate-second"]

    calls.clear()

    class _Inherited(_Hybrid):
        pass

    load_config(_Inherited, [path])
    assert calls == ["resolve-first", "resolve-second", "validate-first", "validate-second"]
