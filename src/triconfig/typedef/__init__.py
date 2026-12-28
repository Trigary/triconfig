"""Custom type definitions. These custom types can be used to create more precise configurations.

.. code-block:: python

    class Example(ConfigBase):
        not_empty_string_or_none: StrP | None = None
"""

from triconfig.typedef.container import FrozenDict, MultiValue
from triconfig.typedef.scalar import StrP
from triconfig.typedef.var import (
    EnvVariable,
    FileVariable,
    KeyringVariable,
    StrPWithVar,
    TextVariable,
    Variable,
    VariableBase,
    VariableName,
)

__all__ = [
    "EnvVariable",
    "FileVariable",
    "FrozenDict",
    "KeyringVariable",
    "MultiValue",
    "StrP",
    "StrPWithVar",
    "TextVariable",
    "Variable",
    "VariableBase",
    "VariableName",
]
