"""
Default-handling implementation.
"""

import logging
from typing import Any

from pydantic import BaseModel, ValidationError
from pydantic.fields import FieldInfo

from triconfig.annotation.default import DefaultVal
from triconfig.impl.annotations import find_meta
from triconfig.impl.containers import map_container_items
from triconfig.impl.models import update_model

_logger = logging.getLogger(__name__)


def _try_resolve_default_val_from(meta: DefaultVal.From, root: BaseModel) -> Any:
    """Resolve the dotted path in *meta* against *root*."""
    from triconfig.mixin.root.default import ConfigDefaultError

    obj: Any = root
    for part in meta.path.split("."):
        # A dotted path can only traverse model fields.
        if not isinstance(obj, BaseModel):
            raise ConfigDefaultError(f"{meta}: the path is invalid")
        field_info = type(obj).model_fields.get(part)
        if field_info is None:
            raise ConfigDefaultError(f"{meta}: the path is invalid (unknown field {part!r})")
        # Reject defaults whose path traverses a field directly annotated with another default reference.
        if find_meta(field_info, DefaultVal.From) is not None:
            raise ConfigDefaultError(
                f"{meta} must not depend on another reference: that is undefined behaviour, prone to breaking"
            )
        obj = getattr(obj, part)
    return obj


def _resolve_value_default(value: Any, root: BaseModel, *, field_info: FieldInfo | None = None) -> Any:
    """Recursively resolve ``DefaultVal.UNSET`` values in *value* using *root* for path lookups.

    .. code-block:: python

        class Example(ConfigBase):
            base: int = 1
            value: Annotated[int | None, DefaultVal.From("base")] = DefaultVal.UNSET

        # Resolves value to 1 when Example is processed with a root instance.
    """
    from triconfig.mixin.root.default import ConfigDefaultError

    # Resolve sentinels from their configured path, or to None when no path is present.
    if value is DefaultVal.UNSET:
        meta = find_meta(field_info, DefaultVal.From)
        return None if meta is None else _try_resolve_default_val_from(meta, root)
    # Recurse into nested models and revalidate them to catch constraint violations.
    if isinstance(value, BaseModel):
        _logger.debug("Resolving defaults in %s", type(value).__name__)
        try:
            return update_model(
                value,
                {
                    field_name: _resolve_value_default(getattr(value, field_name), root, field_info=child_field_info)
                    for field_name, child_field_info in type(value).model_fields.items()
                },
            )
        except ValidationError as exc:
            raise ConfigDefaultError(f"invalid default value in {type(value).__name__}: {exc}") from exc
    # Resolve defaults inside containers; nested models are revalidated and may be rebuilt.
    return map_container_items(value, lambda item, _key: _resolve_value_default(item, root))
