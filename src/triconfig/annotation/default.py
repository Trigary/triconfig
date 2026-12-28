"""
Definition of custom default-value annotation types.
"""

from dataclasses import dataclass
from typing import Any, Final


class DefaultVal:
    """
    Namespace for declarative default-value annotations.

    .. code-block:: python

        class Example(ConfigRoot, DefaultsMixin):
            default_value: str = "value"
            example: Annotated[str, DefaultVal.From("default_value")] = DefaultVal.UNSET
    """

    class UnsetType:
        """Singleton type representing an omitted configuration field."""

        _instance: DefaultVal.UnsetType | None = None

        def __new__(cls) -> DefaultVal.UnsetType:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
            return cls._instance

    @dataclass(frozen=True)
    class From:
        """
        Annotates a field to resolve its value from an (absolute) dotted path when unset.
        It is not possible to index into containers. The referenced field mustn't be
        annotated with :class:`DefaultVal` itself. Invalid paths raise
        :class:`~triconfig.mixin.ConfigDefaultError`.
        """

        path: str
        """The dotted path to the default value."""

    UNSET: Final[Any] = UnsetType()
    """
    Singleton representing an omitted config field. Used to mark the field to receive a default value.
    """
