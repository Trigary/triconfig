import json
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from triconfig import ConfigError, ConfigRoot, ConfigWrapper, ImportsMixin, UserVariablesMixin, load_config


class _Config(ConfigRoot):
    name: str = "default"


class _WatchedConfig(ConfigRoot, ImportsMixin):
    name: str = "default"


class _VariableConfig(ConfigRoot, UserVariablesMixin):
    pass


def _write(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")


def _write_until(path: Path, content: str, predicate: Callable[[], bool], *, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        _write(path, content)
        assert time.monotonic() < deadline, "condition was not met in time"
        time.sleep(0.05)


def test_manual_reload_updates_callback_and_keeps_previous_on_failure(tmp_path: Path) -> None:
    path = tmp_path / "config.jsonc"
    _write(path, '{"name": "first"}')
    reloaded: list[str] = []
    wrapper = ConfigWrapper(
        lambda: load_config(_Config, [path]),
        lambda config: config.name,
        on_reload=lambda: reloaded.append(wrapper.config),
    )

    assert wrapper.config == "first"
    assert reloaded == []

    _write(path, '{"name": "second"}')
    wrapper.reload()
    assert wrapper.config == "second"
    assert reloaded == ["second"]

    _write(path, "{ invalid")
    with pytest.raises(ConfigError):
        wrapper.reload()
    assert wrapper.config == "second"
    assert reloaded == ["second"]


def test_failed_build_keeps_value_and_callback_errors_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "config.jsonc"
    _write(path, '{"name": "first"}')
    attempts = 0
    callback_calls = 0

    def build(config: _Config) -> str:
        nonlocal attempts
        attempts += 1
        if attempts == 2:
            raise RuntimeError("build failed")
        return config.name

    def on_reload() -> None:
        nonlocal callback_calls
        callback_calls += 1
        raise RuntimeError("callback failed")

    wrapper = ConfigWrapper(lambda: load_config(_Config, [path]), build, on_reload=on_reload)
    _write(path, '{"name": "second"}')

    with pytest.raises(RuntimeError, match="build failed"):
        wrapper.reload()
    assert wrapper.config == "first"
    assert callback_calls == 0

    wrapper.reload()
    assert wrapper.config == "second"
    assert callback_calls == 1

    _write(path, '{"name": "third"}')
    wrapper.reload()
    assert wrapper.config == "third"
    assert callback_calls == 2


def test_watch_reloads_changed_imported_file_and_stops_on_context_exit(tmp_path: Path) -> None:
    child = tmp_path / "child.jsonc"
    root = tmp_path / "root.jsonc"
    _write(child, '{"name": "child-v1"}')
    _write(root, '{"imports": ["child.jsonc"]}')

    with ConfigWrapper(lambda: load_config(_WatchedConfig, [root]), lambda config: config.name, watch=True) as wrapper:
        assert wrapper.config == "child-v1"

        _write_until(child, '{"name": "child-v2"}', lambda: wrapper.config == "child-v2")

    _write(child, '{"name": "child-v3"}')
    time.sleep(0.5)
    assert wrapper.config == "child-v2"


def test_watch_reloads_changed_file_variable(tmp_path: Path) -> None:
    variable = tmp_path / "secret.txt"
    config = tmp_path / "config.jsonc"
    _write(variable, "one")
    config.write_text(json.dumps({"variables": {"TOKEN": {"file": str(variable)}}}), encoding="utf-8")

    def build(loaded_config: _VariableConfig) -> str:
        return loaded_config.user_variable_values["TOKEN"]

    with ConfigWrapper(lambda: load_config(_VariableConfig, [config]), build, watch=True) as wrapper:
        assert wrapper.config == "one"

        _write_until(variable, "two", lambda: wrapper.config == "two")


def test_stop_rejects_negative_timeout_and_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "config.jsonc"
    _write(path, '{"name": "first"}')
    wrapper = ConfigWrapper(lambda: load_config(_Config, [path]), lambda config: config.name)
    wrapper.stop()

    with pytest.raises(ValueError, match="timeout"):
        wrapper.stop(timeout_sec=-1)
