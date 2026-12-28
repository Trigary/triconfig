import json
from pathlib import Path
from typing import Annotated

import pytest
from frozendict import frozendict
from pydantic import Field, ValidationError

from triconfig import ConfigBase, ConfigRoot, FrozenDict, MergeDict, MergeList, MergeSet, load_config


class _Item(ConfigBase):
    name: str
    order: int = 0


class _Collections(ConfigRoot):
    concat: Annotated[tuple[_Item, ...], MergeList()] = ()
    sorted: Annotated[tuple[_Item, ...], MergeList(sort_key="order")] = ()
    deduped: Annotated[tuple[_Item, ...], MergeList(dedupe_key="name")] = ()
    descending: Annotated[tuple[_Item, ...], MergeList(sort_key="order", sort_ascending=False)] = ()
    optional: Annotated[list[_Item] | None, MergeList()] = None


class _MappingAndSets(ConfigRoot):
    plain: FrozenDict[str, int] = Field(default_factory=frozendict)
    mapping: Annotated[FrozenDict[str, int], MergeDict()] = Field(default_factory=frozendict)
    intersection: Annotated[FrozenDict[str, int], MergeDict(intersection=True)] = Field(default_factory=frozendict)
    items: Annotated[set[int], MergeSet()] = Field(default_factory=set)
    common: Annotated[frozenset[int], MergeSet(intersection=True)] = frozenset()


class _MissingDedupeKey(ConfigRoot):
    items: Annotated[tuple[_Item, ...], MergeList(dedupe_key="missing")] = ()


def _load_merged[M: ConfigRoot](cls: type[M], tmp_path: Path, *payloads: object) -> M:
    paths = []
    for index, payload in enumerate(payloads):
        path = tmp_path / f"config-{index}.jsonc"
        path.write_text(json.dumps(payload), encoding="utf-8")
        paths.append(path)
    return load_config(cls, paths).config


def test_merge_list_concatenates_dedupes_sorts_and_respects_override(tmp_path: Path) -> None:
    merged = _load_merged(
        _Collections,
        tmp_path,
        {
            "concat": [{"name": "a"}, {"name": "b"}],
            "sorted": [{"name": "a", "order": 30}],
            "deduped": [{"name": "a", "order": 1}, {"name": "b", "order": 2}],
            "descending": [{"name": "a", "order": 10}],
            "optional": [{"name": "a"}],
        },
        {
            "concat": [{"name": "b"}, {"name": "c"}],
            "sorted": [{"name": "b", "order": 10}, {"name": "c", "order": 20}],
            "deduped": [{"name": "b", "order": 99}, {"name": "c", "order": 3}],
            "descending": [{"name": "b", "order": 20}],
            "optional": [{"name": "b"}],
        },
    )

    assert [item.name for item in merged.concat] == ["a", "b", "b", "c"]
    assert [item.order for item in merged.sorted] == [10, 20, 30]
    assert [(item.name, item.order) for item in merged.deduped] == [("a", 1), ("b", 99), ("c", 3)]
    assert [item.order for item in merged.descending] == [20, 10]
    assert [item.name for item in merged.optional or []] == ["a", "b"]

    cleared = _load_merged(_Collections, tmp_path, {"optional": [{"name": "a"}]}, {"optional": None})
    assert cleared.optional is None


def test_merge_dict_and_set_support_union_and_intersection(tmp_path: Path) -> None:
    merged = _load_merged(
        _MappingAndSets,
        tmp_path,
        {
            "plain": {"a": 1, "b": 2},
            "mapping": {"a": 1, "b": 2},
            "intersection": {"a": 1, "b": 2},
            "items": [1, 2],
            "common": [1, 2],
        },
        {
            "plain": {"b": 3, "c": 4},
            "mapping": {"b": 3, "c": 4},
            "intersection": {"b": 3, "c": 4},
            "items": [2, 3],
            "common": [2, 3],
        },
    )

    assert isinstance(merged.plain, frozendict)
    assert merged.plain == {"b": 3, "c": 4}
    assert isinstance(merged.mapping, frozendict)
    assert merged.mapping == {"a": 1, "b": 3, "c": 4}
    assert merged.intersection == {"b": 3}
    assert merged.items == {1, 2, 3}
    assert isinstance(merged.common, frozenset)
    assert merged.common == frozenset({2})


def test_merge_list_validates_duplicates_unsupported_types_and_missing_keys() -> None:
    with pytest.raises(ValidationError, match="duplicate name.*'dup'"):
        _Collections(deduped=(_Item(name="dup"), _Item(name="dup")))

    with pytest.raises(ValidationError, match="dedupe_key.*missing"):
        _MissingDedupeKey.model_validate({"items": [{"name": "a"}]})

    with pytest.raises(TypeError, match="MergeList does not support"):

        class _InvalidList(ConfigBase):
            items: Annotated[set[int], MergeList()] = Field(default_factory=set)

    with pytest.raises(TypeError, match="MergeDict does not support"):

        class _InvalidDict(ConfigBase):
            items: Annotated[list[int], MergeDict()] = Field(default_factory=list)

    with pytest.raises(TypeError, match="MergeSet does not support"):

        class _InvalidSet(ConfigBase):
            items: Annotated[list[int], MergeSet()] = Field(default_factory=list)
