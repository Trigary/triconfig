"""
Definition of custom mixins to aid in defining more accurate config classes.
Usage: the config class should inherit from a base class and the result of the mixin function.
"""

from typing import Any, Self

from pydantic import BaseModel, model_validator


def mixin_exactly_one(*fields: str) -> type[Any]:
    """Create a mixin enforcing that exactly one of *fields* is not ``None``.

    .. code-block:: python

        class Example(ConfigBase, mixin_exactly_one("token", "password")):
            token: str | None = None
            password: str | None = None
    """
    if not fields:
        raise ValueError("mixin_exactly_one requires at least one field name")
    duplicates = [field for index, field in enumerate(fields) if field in fields[:index]]
    if duplicates:
        raise ValueError(f"duplicate field name(s) for mixin_exactly_one: {duplicates}")

    class _Mixin(BaseModel):
        @classmethod
        def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
            super().__pydantic_init_subclass__(**kwargs)
            if unknown := [field for field in fields if field not in cls.model_fields]:
                raise ValueError(f"mixin_exactly_one: unknown field(s) {unknown} for {cls.__name__}")

        @model_validator(mode="after")
        def _check_exactly_one(self) -> Self:
            non_none_count = sum(1 for field in fields if getattr(self, field) is not None)
            if non_none_count != 1:
                raise ValueError(f"exactly one of {fields} must be set, but {non_none_count} were set")
            return self

    return _Mixin
