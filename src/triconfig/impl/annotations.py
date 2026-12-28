"""
Internal helpers for inspecting annotations, metadata, and runtime types.
"""

from collections import deque
from collections.abc import Generator, Iterable, Mapping
from types import UnionType
from typing import Annotated, Any, NewType, TypeAliasType, TypeVar, Union, get_args, get_origin

from pydantic.fields import FieldInfo


def _substitute_type_params(annotation: Any, mapping: Mapping[Any, Any]) -> Any:
    """Replace type variables in *annotation* with their values from *mapping*."""
    # Replace a bare type variable directly.
    if isinstance(annotation, TypeVar):
        return mapping.get(annotation, annotation)
    # Recurse into list-based parameter specifications such as Callable[[T], T].
    if isinstance(annotation, list):
        return [_substitute_type_params(arg, mapping) for arg in annotation]
    origin = get_origin(annotation)
    args = get_args(annotation)
    # Non-parameterized annotations have nothing left to substitute.
    if origin is None or not args:
        return annotation
    # Preserve Annotated metadata while substituting the wrapped annotation.
    if origin is Annotated:
        new_base = _substitute_type_params(args[0], mapping)
        return annotation if new_base == args[0] else Annotated[new_base, *args[1:]]
    # Rebuild unions using the | operator so the resulting annotation stays a union.
    if origin in (Union, UnionType):
        new_args = tuple(_substitute_type_params(arg, mapping) for arg in args)
        if new_args == args:
            return annotation
        result = new_args[0]
        for arg in new_args[1:]:
            result = result | arg
        return result
    # Recursively substitute generic arguments while preserving Ellipsis.
    new_args = tuple(arg if arg is Ellipsis else _substitute_type_params(arg, mapping) for arg in args)
    if new_args == args:
        return annotation
    # Rebuild parameterized aliases through their runtime origin.
    if isinstance(origin, TypeAliasType):
        return origin[new_args[0]] if len(new_args) == 1 else origin[new_args]
    try:
        return origin[new_args]
    except TypeError:
        copy_with = getattr(annotation, "copy_with", None)
        return copy_with(new_args) if copy_with is not None else annotation


def _unwrap_annotation(annotation: Any) -> Any:
    """Expand type aliases and ``NewType`` wrappers."""
    while True:
        origin = get_origin(annotation)
        if isinstance(annotation, TypeAliasType):
            annotation = annotation.__value__
        elif isinstance(annotation, NewType):
            annotation = annotation.__supertype__
        elif isinstance(origin, TypeAliasType):
            mapping = dict(zip(origin.__type_params__, get_args(annotation), strict=False))
            annotation = _substitute_type_params(origin.__value__, mapping)
        else:
            return annotation


def walk_annotation(annotation: Any, metadata: tuple[Any, ...] = ()) -> Generator[tuple[Any, tuple[Any, ...]]]:
    """Yield leaf annotations and accumulated metadata after unwrapping aliases, ``Annotated``, and ``Union`` forms.

    .. code-block:: python

        list(walk_annotation(Annotated[int, "meta"]))
        # [(int, ("meta",))]
    """
    while True:
        annotation = _unwrap_annotation(annotation)
        # Peel off each Annotated layer and append its metadata to the accumulated tuple.
        if get_origin(annotation) is Annotated:
            args = get_args(annotation)
            annotation = args[0]
            metadata = (*metadata, *args[1:])
        else:
            break
    # Flatten union branches recursively so callers only see leaf annotations.
    if get_origin(annotation) in (Union, UnionType):
        for branch in get_args(annotation):
            yield from walk_annotation(branch, metadata)
    else:
        yield annotation, metadata


def iter_meta(annotation: Any, metadata: Iterable[Any] = (), *, recursive: bool = False) -> Generator[Any]:
    """Yield metadata attached to *annotation*, optionally traversing nested type arguments."""
    yield from metadata
    queue = deque([annotation])
    while queue:
        for branch, branch_metadata in walk_annotation(queue.popleft()):
            yield from branch_metadata
            if recursive:
                queue.extend(get_args(branch))


def iter_meta_of_type(
    annotation: Any,
    metadata: Iterable[Any] = (),
    meta_type: type | tuple[type, ...] = object,
    *,
    recursive: bool = False,
    include_types: bool = False,
) -> Generator[Any]:
    """Yield metadata matching *meta_type*, optionally including matching metadata classes."""
    for meta in iter_meta(annotation, metadata, recursive=recursive):
        if isinstance(meta, meta_type) or (include_types and isinstance(meta, type) and issubclass(meta, meta_type)):
            yield meta


def find_meta[T](
    field_info: FieldInfo | None, to_find: type[T], *to_find_any_of: type[T], recursive: bool = True
) -> T | None:
    """
    Iterates over the field's metadata and returns the first instance of *to_find* or *to_find_any_of* found.
    Returns ``None`` if *field_info* is ``None`` or if no instance is found.
    By default, the search is recursive: the inner annotations are also checked in breadth-first order.

    .. note::
        Only instantiated metadata is checked, not the classes themselves.
    """
    # Missing field info has no metadata to search.
    if field_info is None:
        return None
    # Return the first matching metadata instance in traversal order.
    return next(
        iter_meta_of_type(
            field_info.annotation,
            field_info.metadata,
            (to_find, *to_find_any_of),
            recursive=recursive,
        ),
        None,
    )


def matches_types(value: Any, types: tuple[type, ...]) -> bool:
    """Match a runtime value or a type/generic annotation against the given types."""
    for branch, _ in walk_annotation(value):
        if isinstance(branch, types):
            return True
        candidate = get_origin(branch) or branch
        if isinstance(candidate, type) and issubclass(candidate, types):
            return True
    return False
