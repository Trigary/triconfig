import json
from pathlib import Path
from typing import Annotated

import pytest
from pydantic import Field

from triconfig import ConfigBase, ConfigCycleError, ConfigError, ConfigRoot, ImportsMixin, MergeList, StrP, load_config


class _Entry(ConfigBase):
    name: StrP
    order: int = 0


class _Config(ConfigRoot, ImportsMixin):
    entries: Annotated[tuple[_Entry, ...], MergeList(dedupe_key="name", sort_key="order")] = Field(
        default_factory=tuple
    )


def _write(directory: Path, name: str, payload: dict[str, object]) -> Path:
    path = directory / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_imports_field_defaults_to_empty_tuple_and_accepts_path_list() -> None:
    assert _Config().imports == ()
    assert _Config.model_validate({"imports": ["a.jsonc", "b.jsonc"]}).imports == (
        Path("a.jsonc"),
        Path("b.jsonc"),
    )


def test_relative_transitive_imports_merge_and_report_paths_once(tmp_path: Path) -> None:
    child = _write(tmp_path, "sub/child.jsonc", {"entries": [{"name": "child", "order": 30}]})
    middle = _write(
        tmp_path,
        "sub/middle.jsonc",
        {"imports": ["child.jsonc"], "entries": [{"name": "middle", "order": 20}]},
    )
    first = _write(
        tmp_path,
        "first.jsonc",
        {"imports": ["sub/middle.jsonc"], "entries": [{"name": "first", "order": 10}]},
    )
    second = _write(
        tmp_path,
        "second.jsonc",
        {"imports": ["sub/child.jsonc"], "entries": [{"name": "second", "order": 5}]},
    )

    loaded = load_config(_Config, [first, second])

    assert [entry.name for entry in loaded.config.entries] == ["second", "first", "middle", "child"]
    assert loaded.config.imports == (Path("sub/child.jsonc"),)
    assert loaded.loaded_paths == (
        first.resolve(),
        middle.resolve(),
        child.resolve(),
        second.resolve(),
    )


def test_import_cycles_and_missing_imports_are_reported(tmp_path: Path) -> None:
    first = _write(tmp_path, "a.jsonc", {"imports": ["b.jsonc"]})
    second = _write(tmp_path, "b.jsonc", {"imports": ["a.jsonc"]})

    with pytest.raises(ConfigCycleError) as exc_info:
        load_config(_Config, [first])
    assert exc_info.value.chain == [first.resolve(), second.resolve(), first.resolve()]
    assert " -> " in str(exc_info.value)

    chain = (first.resolve(), second.resolve(), first.resolve())
    error = ConfigCycleError(chain)
    assert error.chain == list(chain)
    assert error.chain is not chain

    missing = _write(tmp_path, "missing-parent.jsonc", {"imports": ["does-not-exist.jsonc"]})
    with pytest.raises(ConfigError, match=r"does-not-exist\.jsonc"):
        load_config(_Config, [missing])
