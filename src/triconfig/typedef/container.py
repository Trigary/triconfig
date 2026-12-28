"""
Definition of custom value-container types.
"""

from collections.abc import Hashable
from types import GenericAlias
from typing import Annotated, Any, get_args

import pydantic as pyd
from frozendict import frozendict
from pydantic import BeforeValidator
from pydantic_core import core_schema as pyd_core_schema

from triconfig.impl.containers import is_list


class _PydanticFrozenDictAnnotation:
    @classmethod
    def __get_pydantic_core_schema__(
        cls, source_type: Any, handler: pyd.GetCoreSchemaHandler
    ) -> pyd_core_schema.CoreSchema:
        def validate_from_dict(d: dict[Any, Any] | frozendict[Any, Any]) -> frozendict[Any, Any]:
            return frozendict(d)

        args = get_args(source_type)
        dict_type = GenericAlias(dict, args) if args else dict
        frozendict_schema = pyd_core_schema.chain_schema(
            [
                handler.generate_schema(dict_type),
                pyd_core_schema.no_info_plain_validator_function(validate_from_dict),
                pyd_core_schema.is_instance_schema(frozendict),
            ]
        )
        return pyd_core_schema.json_or_python_schema(
            json_schema=frozendict_schema,
            python_schema=frozendict_schema,
            serialization=pyd_core_schema.plain_serializer_function_ser_schema(dict),
        )


type FrozenDict[K: Hashable, V] = Annotated[frozendict[K, V], _PydanticFrozenDictAnnotation]
"""Immutable mapping type for config fields. Validation accepts dicts and frozendicts."""


def _normalize_multi_value(value: Any) -> tuple[Any, ...]:
    """Normalize a single value or a list of values into a tuple. Rejects empty lists/tuples."""
    if is_list(value):
        if len(value) == 0:
            raise ValueError("at least one value is required")
        return tuple(value)
    return (value,)


type MultiValue[T] = Annotated[tuple[T, ...], BeforeValidator(_normalize_multi_value)]
"""One or more values, exposed as a tuple. A bare value is accepted and wrapped into a 1-element tuple."""
