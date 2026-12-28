"""
Internal helpers for inspecting and transforming container values and annotations.
"""

from collections.abc import Callable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from typing import Any, Literal, get_origin

from frozendict import frozendict

from triconfig.impl.annotations import matches_types, walk_annotation

type ContainerKind = Literal["mapping", "set", "sequence"]


def is_dict(value: Any) -> bool:
    """Return whether *value* is a dict/frozendict value or annotation."""
    return matches_types(value, (dict, frozendict))


def is_list(value: Any) -> bool:
    """Return whether *value* is a list/tuple value or annotation."""
    return matches_types(value, (list, tuple))


def is_set(value: Any) -> bool:
    """Return whether *value* is a set/frozenset value or annotation."""
    return matches_types(value, (set, frozenset))


def _single_annotation_container_kind(branch: Any) -> ContainerKind | None:
    """Return the container kind represented by one annotation branch, or ``None``."""
    origin = get_origin(branch) or branch
    if origin is Any or not isinstance(origin, type):
        return None
    if issubclass(origin, Mapping):
        return "mapping"
    if issubclass(origin, AbstractSet):
        return "set"
    if issubclass(origin, Sequence) and not issubclass(origin, (str, bytes, bytearray)):
        return "sequence"
    return None


def runtime_container_kind(value: Any) -> ContainerKind | None:
    """Return the container kind of runtime *value*: mapping, set, sequence, or ``None``."""
    return _single_annotation_container_kind(type(value))


def select_container_annotation(
    annotation: Any, metadata: tuple[Any, ...], value: Any, kind: ContainerKind
) -> Any | None:
    """
    Select the annotation branch matching *kind* from *annotation*, preferring one compatible with *value*.
    Falls back to the first matching branch if none is runtime-compatible with *value*.
    """
    # Find all branches that describe containers of the requested kind.
    candidates = [
        branch
        for branch, _ in walk_annotation(annotation, metadata)
        if _single_annotation_container_kind(branch) == kind
    ]
    if not candidates:
        return None
    origins = [(branch, get_origin(branch) or branch) for branch in candidates]
    # Prefer an exact runtime container type, then any compatible superclass.
    for branch, origin in origins:
        if origin is type(value):
            return branch
    for branch, origin in origins:
        if isinstance(value, origin):
            return branch
    # Fall back to the first supported container branch.
    return candidates[0]


def map_container_items(value: Any, fn: Callable[[Any, Any], Any]) -> Any:
    """
    Transform items of mappings, lists, tuples, sets, and frozen sets with ``fn(item, key_or_index)``.
    Mapping keys are preserved. Returns the original container when every transformed item is the same object
    as the original item; other container types are returned unchanged.
    """
    # Rebuild mappings only when at least one value changed.
    if isinstance(value, Mapping):
        changed_items: dict[Any, Any] = {}
        for key, item in value.items():
            new_item = fn(item, key)
            if new_item is not item:
                changed_items[key] = new_item
        return type(value)({**value, **changed_items}) if changed_items else value
    # Rebuild sequences and sets only when at least one item changed.
    if isinstance(value, (list, tuple, set, frozenset)):
        new_items: list[Any] = []
        changed = False
        for index, item in enumerate(value):
            new_item = fn(item, index)
            new_items.append(new_item)
            changed |= new_item is not item
        return type(value)(new_items) if changed else value
    return value
