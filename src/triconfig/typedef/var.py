"""
Variable-related types.
"""

from pathlib import Path
from typing import Annotated

import annotated_types
import pydantic as pyd

from triconfig.annotation.var import VARIABLE_NAME_PATTERN, SupportsVar
from triconfig.main.basic import ConfigBase
from triconfig.typedef.scalar import StrP

type VariableName = Annotated[str, pyd.StringConstraints(pattern=rf"^{VARIABLE_NAME_PATTERN}$")]
"""Type definition: a string that is a valid variable name. Can be used in ``${name}`` placeholders."""

type StrPWithVar = Annotated[str, annotated_types.Len(1), SupportsVar]
"""Non-empty string that may contain ``${var}`` placeholders (``$$`` escapes a literal ``$``)."""


class VariableBase(ConfigBase):
    """Base class for variables."""


class EnvVariable(VariableBase):
    """Value read from an environment variable."""

    env: StrP
    """Environment variable name to read."""


class KeyringVariable(VariableBase):
    """Value read from the OS keyring."""

    keyring_service: StrP
    """Keyring service name."""

    keyring_user: StrP
    """Keyring user name."""


class TextVariable(VariableBase):
    """Hardcoded literal value."""

    text: StrP
    """Literal string value."""


class FileVariable(VariableBase):
    """Value read from a UTF-8 file, with trailing CR and LF characters stripped.

    A relative :attr:`file` path is resolved against the process working directory, not against the config file's
    directory.
    """

    file: Path
    """Path to a file containing the value."""


type Variable = EnvVariable | KeyringVariable | TextVariable | FileVariable
"""The implementations of :class:`VariableBase`."""
