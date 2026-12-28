"""
Variable features specific to user-defined variables.
"""

import os
from collections.abc import Mapping
from pathlib import Path

import keyring

from triconfig.typedef.var import EnvVariable, FileVariable, KeyringVariable, TextVariable, Variable


def _resolve_variable(variable: Variable) -> str:
    """Resolve a single variable to its string value, reading file values as UTF-8 without trailing CR/LF."""
    from triconfig.mixin.root.var import VariableResolutionError

    # Dispatch on the source type and report a source-specific error when unavailable.
    match variable:
        case EnvVariable(env=env_name):
            if (value := os.environ.get(env_name)) is None:
                raise VariableResolutionError([f"env var '{env_name}' not set"])
            return value
        case KeyringVariable(keyring_service=service, keyring_user=user):
            if (value := keyring.get_password(service, user)) is None:
                raise VariableResolutionError([f"keyring entry ({service} / {user}) not found"])
            return value
        case TextVariable(text=text):
            return text
        case FileVariable(file=file_path):
            try:
                return file_path.read_text(encoding="utf-8").rstrip("\r\n")
            except OSError as exc:
                raise VariableResolutionError([f"could not read {file_path}: {exc.strerror or exc}"]) from exc
        case _:
            raise AssertionError(f"Unexpected match value: {variable}")


def resolve_user_variables(user_variables: Mapping[str, Variable]) -> Mapping[str, str]:
    """Resolve all user-defined variables, collecting every failure into one :class:`VariableResolutionError`."""
    from triconfig.mixin.root.var import VariableResolutionError

    # Resolve each variable independently so every failure can be reported together.
    errors: list[str] = []
    resolved: dict[str, str] = {}
    for variable_name, variable in user_variables.items():
        try:
            resolved[variable_name] = _resolve_variable(variable)
        except Exception as exc:  # noqa: BLE001
            detail = str(exc) if isinstance(exc, VariableResolutionError) else f"{type(exc).__name__}: {exc}"
            errors.append(f"{variable_name}: {detail}")
    if errors:
        raise VariableResolutionError(errors)
    return resolved


def list_file_variable_paths(user_variables: Mapping[str, Variable]) -> tuple[Path, ...]:
    """
    Return absolute paths of all file-backed variables, resolving relative paths against the process working
    directory.
    """
    return tuple(variable.file.resolve() for variable in user_variables.values() if isinstance(variable, FileVariable))
