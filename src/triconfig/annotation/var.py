"""
Variable-related annotations.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pydantic as pyd
from pydantic_core import core_schema as pyd_core_schema

VARIABLE_NAME_PATTERN = r"[A-Za-z_][A-Za-z0-9_]*"
"""Regex pattern that variable names must fully match."""

_PLACEHOLDER_TOKEN = re.compile(rf"\$\$|\$\{{(?P<name>{VARIABLE_NAME_PATTERN})}}|(?P<invalid>\$\{{)")


class SupportsVar:
    """
    Marker and validator for ``${var}`` placeholders in a string.
    Escaped ``$$`` sequences are replaced with a literal ``$`` when substitution runs.
    Consider using types such as :data:`~triconfig.typedef.StrPWithVar` instead of this annotation.
    """

    def __init__(self) -> None:
        raise TypeError(f"{self.__class__.__name__} is not instantiable")

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source_type: Any, handler: pyd.GetCoreSchemaHandler
    ) -> pyd_core_schema.CoreSchema:
        def validate(value: str) -> str:
            if any(match.group("invalid") is not None for match in _PLACEHOLDER_TOKEN.finditer(value)):
                raise ValueError(
                    f"invalid placeholder syntax in {value!r}; use ${{NAME}} or escape a literal '$' as '$$'"
                )
            return value

        return pyd_core_schema.no_info_after_validator_function(validate, handler(source_type))

    @classmethod
    def extract_variable_names(cls, value: str) -> frozenset[str]:
        """Extract the variable names used by ``${var}`` placeholders in a string."""
        names: set[str] = set()
        for match in _PLACEHOLDER_TOKEN.finditer(value):
            name = match.group("name")
            if name is not None:
                names.add(name)
        return frozenset(names)

    @classmethod
    def substitute(cls, value: str, variables: Callable[[str], str]) -> str:
        """Replace ``$$`` escapes with a literal ``$`` and ``${name}`` placeholders with their variable values.

        Raises :class:`~triconfig.main.ConfigError` if *value* contains invalid placeholder syntax.
        """
        from triconfig.main.basic import ConfigError

        def replace(match: re.Match[str]) -> str:
            name = match.group("name")
            if name is not None:
                return variables(name)
            if match.group("invalid") is not None:
                raise ConfigError(f"invalid placeholder syntax in {value!r}")
            return "$"

        return _PLACEHOLDER_TOKEN.sub(replace, value)


@dataclass(frozen=True, init=False)
class ScopedVar:
    """
    Annotation declaring one or more scoped variable names for the annotated field and its descendants.

    .. code-block:: python

        class Example(ConfigBase):
            example_single: Annotated[StrPWithVar, ScopedVar("API_HOST")]
            example_tuple: Annotated[dict[str, StrPWithVar], ScopedVar(("API_HOST", "API_TOKEN"))]
    """

    variable_names: tuple[str, ...]
    """Normalized tuple of scoped variable names."""

    def __init__(self, variable_names: str | tuple[str, *tuple[str, ...]]) -> None:
        # Normalize the arguments
        if isinstance(variable_names, str):
            normalized = (variable_names,)
        elif isinstance(variable_names, tuple) and len(variable_names) > 0:
            normalized = variable_names
        else:
            raise TypeError("scoped variable names must be a string or a tuple of strings")

        # Validate each name is a valid variable name
        for name in normalized:
            if not isinstance(name, str) or re.fullmatch(VARIABLE_NAME_PATTERN, name) is None:
                raise ValueError(f"invalid scoped variable name {name!r}")

        # Detect duplicates
        if duplicates := dict.fromkeys(name for name in normalized if normalized.count(name) > 1):
            raise ValueError(f"duplicate scoped variable name(s): {', '.join(duplicates)}")

        object.__setattr__(self, "variable_names", normalized)
