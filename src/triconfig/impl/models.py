"""
Internal helpers for Pydantic model fields, validation, and state preservation.
"""

from collections.abc import Callable, Mapping
from collections.abc import Set as AbstractSet
from typing import Any

from pydantic import BaseModel
from pydantic.fields import FieldInfo


def get_attribute(item: Any, attribute_name: str, context: str) -> Any:
    """Return *attribute_name* from *item*, reporting *context* when the attribute is missing."""
    try:
        return getattr(item, attribute_name)
    except AttributeError as exc:
        raise ValueError(f"{context} attribute {attribute_name!r} not found on {type(item).__name__}") from exc


def collect_model_updates[M: BaseModel](
    model: M,
    fn: Callable[[M, str, FieldInfo, Any], Any],
) -> dict[str, Any]:
    """Return a mapping of fields whose values changed after applying *fn* to each field."""
    # Collect only fields whose mapped values actually changed.
    updates: dict[str, Any] = {}
    for field_name, field_info in type(model).model_fields.items():
        old_value = getattr(model, field_name)
        new_value = fn(model, field_name, field_info, old_value)
        if new_value is not old_value and new_value != old_value:
            updates[field_name] = new_value
    return updates


def map_model_fields[M: BaseModel](
    model: M,
    fn: Callable[[M, str, FieldInfo, Any], Any],
) -> M:
    """Map each field value of *model* with *fn*, rebuilding only when a value changed."""
    updates = collect_model_updates(model, fn)
    # Return the original model if nothing changed; otherwise rebuild and preserve fields set.
    if not updates:
        return model
    result = model.model_copy(update=updates)
    result.__pydantic_fields_set__ = set(model.model_fields_set)
    return result


def model_field_values[M: BaseModel](
    model: M,
    updates: Mapping[str, Any] | None = None,
    *,
    fields_set_only: bool = False,
) -> dict[str, Any]:
    """Return model field values, optionally limited to explicitly set fields, with *updates* applied."""
    field_names = model.model_fields_set if fields_set_only else type(model).model_fields
    field_values = {field_name: getattr(model, field_name) for field_name in field_names}
    if updates:
        field_values.update(updates)
    return field_values


def revalidate_model[M: BaseModel](
    model: M,
    field_values: Mapping[str, Any],
    *,
    fields_set: AbstractSet[str] | None = None,
    preserve_private_attributes: bool = False,
) -> M:
    """
    Validate *field_values* as *model*'s type, copying its fields set unless *fields_set* overrides it,
    and optionally preserving private attributes.
    """
    # Validate as the original model type, then restore metadata outside the validated field values.
    result = type(model).model_validate(field_values)
    result.__pydantic_fields_set__ = set(model.model_fields_set if fields_set is None else fields_set)
    if preserve_private_attributes and model.__pydantic_private__ is not None:
        result.__pydantic_private__ = model.__pydantic_private__.copy()
    return result


def update_model[M: BaseModel](
    model: M,
    updates: Mapping[str, Any],
    *,
    fields_set_only: bool = False,
    fields_set: AbstractSet[str] | None = None,
    preserve_private_attributes: bool = False,
) -> M:
    """
    Validate *model* with *updates* applied.

    When *fields_set_only* is true, only explicitly set fields plus *updates* are included; otherwise all fields
    are included. The resulting fields set is copied from *model* unless *fields_set* overrides it, and private
    attributes are optionally preserved.
    """
    # Merge updates into field values and revalidate through the shared helper.
    field_values = model_field_values(model, updates, fields_set_only=fields_set_only)
    return revalidate_model(
        model,
        field_values,
        fields_set=fields_set,
        preserve_private_attributes=preserve_private_attributes,
    )
