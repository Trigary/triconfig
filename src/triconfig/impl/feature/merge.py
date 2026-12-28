"""
Configuration merging logic.
Which fields should be merged is declared in the schema; this module implements the merging.
"""

import logging
from typing import Any

from pydantic import BaseModel
from pydantic.fields import FieldInfo

from triconfig.annotation.default import DefaultVal
from triconfig.annotation.merge import MergeMeta
from triconfig.impl.annotations import find_meta
from triconfig.impl.models import model_field_values, revalidate_model

_logger = logging.getLogger(__name__)


def _merge_field(field_info: FieldInfo, base_value: Any, override_value: Any) -> Any:
    if isinstance(base_value, BaseModel) and isinstance(override_value, BaseModel):
        return merge_models(base_value, override_value)
    if (meta := find_meta(field_info, MergeMeta, recursive=False)) is not None:
        return meta.merge(base_value, override_value)
    return override_value


def merge_models[M: BaseModel](base: M, override: M) -> M:
    """
    Merge *override* onto *base*.

    Only fields explicitly set on *override* are considered. Nested models merge recursively, fields annotated
    with merge metadata use their configured merging logic, and other explicitly set fields replace *base* values.
    """
    _logger.debug(
        "Merging: overriding %s with %s (fields: %s)",
        type(base).__qualname__,
        type(override).__qualname__,
        ", ".join(sorted(override.model_fields_set)) or "<none>",
    )
    # Warn when merging across different schemas since only shared fields are handled.
    if base.__class__ is not override.__class__:
        _logger.warning(
            "Merging: overriding %s with %s is undefined behaviour",
            base.__class__.__qualname__,
            override.__class__.__qualname__,
        )

    # Compute merged values only for fields explicitly set on the override.
    updates = {
        field_name: _merge_field(field_info, getattr(base, field_name), getattr(override, field_name))
        for field_name, field_info in type(base).model_fields.items()
        if field_name in override.model_fields_set
    }
    if not updates:
        return base

    # Build merged field values while dropping UNSET sentinels so they remain missing fields.
    field_values = {
        field_name: value
        for field_name, value in model_field_values(base, updates).items()
        if value is not DefaultVal.UNSET
    }
    # Revalidate constraints and preserve fields explicitly set by either config.
    return revalidate_model(base, field_values, fields_set=base.model_fields_set | set(updates))
