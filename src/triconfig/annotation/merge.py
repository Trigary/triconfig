"""
Definition of custom merge annotation types.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pydantic as pyd
from pydantic_core import core_schema as pyd_core_schema

from triconfig.impl.annotations import walk_annotation
from triconfig.impl.containers import is_dict, is_list, is_set
from triconfig.impl.models import get_attribute


class MergeMeta:
    """Base class for annotations that opt a field into merging."""

    def merge(self, base: Any, override: Any) -> Any:
        """Merge *override* into *base* for the annotated field."""
        raise NotImplementedError

    def _validate_container_type(self, source_type: Any, predicate: Callable[[Any], bool]) -> None:
        """Validates that the source type matches what the annotation requires as per the predicate."""
        candidates = [branch for branch, _ in walk_annotation(source_type) if branch is not type(None)]
        if len(candidates) == 1 and predicate(candidates[0]):
            return
        raise TypeError(f"{type(self).__name__} does not support {source_type!r}")


@dataclass(frozen=True)
class MergeList(MergeMeta):
    """
    Annotates a list/tuple field to merge entries during merging.

    Entries are concatenated by default (base first, then override). If either side is ``None``, the override
    value is used without merging.

    - When :attr:`dedupe_key` is set, config validation rejects duplicate keys, and merging
      replaces same-keyed base entries with the override entry.
    - When :attr:`sort_key` is set, the result is sorted by that attribute during validation and merge.
    """

    dedupe_key: str | None = None
    """Entry attribute name used to detect duplicate entries and replace matching base entries during merge."""

    sort_key: str | None = None
    """Entry attribute name used to sort entries during validation and merge."""

    sort_ascending: bool = True
    """Whether entries are sorted ascending by :attr:`sort_key`."""

    def _process_items(self, items: list[Any], *, raise_on_duplicate: bool = False) -> list[Any]:
        if self.dedupe_key is not None:
            deduped: dict[Any, Any] = {}
            for item in items:
                key = get_attribute(item, self.dedupe_key, "dedupe_key")
                try:
                    if raise_on_duplicate and key in deduped:
                        raise ValueError(f"duplicate {self.dedupe_key}: {key!r}")
                    deduped[key] = item
                except TypeError as exc:
                    raise ValueError(
                        f"dedupe_key {self.dedupe_key!r} produced unhashable value {key!r} on {type(item).__name__}"
                    ) from exc
            items = list(deduped.values())
        if self.sort_key is not None:
            sort_key = self.sort_key
            items.sort(
                key=lambda x: get_attribute(x, sort_key, "sort_key"),
                reverse=not self.sort_ascending,
            )
        return items

    def merge(self, base: Any, override: Any) -> Any:
        if base is None or override is None:
            return override
        return type(override)(self._process_items([*base, *override]))

    def __get_pydantic_core_schema__(
        self, source_type: Any, handler: pyd.GetCoreSchemaHandler
    ) -> pyd_core_schema.CoreSchema:
        self._validate_container_type(source_type, is_list)

        def validate(value: Any) -> Any:
            if value is None:
                return None
            return type(value)(self._process_items(list(value), raise_on_duplicate=True))

        return pyd_core_schema.no_info_after_validator_function(validate, handler(source_type))


@dataclass(frozen=True)
class MergeDict(MergeMeta):
    """
    Annotates a dict/frozendict field to merge keys during merging, with override values winning.

    By default keys are unioned; when :attr:`intersection` is true, only keys present in both mappings are kept.
    If either side is ``None``, the override value is used without merging.
    """

    intersection: bool = False
    """When True, keep only keys present in both mappings."""

    def merge(self, base: Any, override: Any) -> Any:
        if base is None or override is None:
            return override
        if self.intersection:
            return type(override)({key: override[key] for key in base if key in override})
        return type(override)({**base, **override})

    def __get_pydantic_core_schema__(
        self, source_type: Any, handler: pyd.GetCoreSchemaHandler
    ) -> pyd_core_schema.CoreSchema:
        self._validate_container_type(source_type, is_dict)
        return handler(source_type)


@dataclass(frozen=True)
class MergeSet(MergeMeta):
    """
    Annotates a set/frozenset field to merge values during merging.

    By default values are unioned; when :attr:`intersection` is true, only values present in both sets are kept.
    If either side is ``None``, the override value is used without merging.
    """

    intersection: bool = False
    """When True, keep only values present in both sets."""

    def merge(self, base: Any, override: Any) -> Any:
        if base is None or override is None:
            return override
        if self.intersection:
            return type(override)(set(base) & set(override))
        return type(override)(set(base) | set(override))

    def __get_pydantic_core_schema__(
        self, source_type: Any, handler: pyd.GetCoreSchemaHandler
    ) -> pyd_core_schema.CoreSchema:
        self._validate_container_type(source_type, is_set)
        return handler(source_type)
