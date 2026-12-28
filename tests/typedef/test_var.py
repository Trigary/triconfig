from pathlib import Path

import pytest
from pydantic import ValidationError

from triconfig import (
    ConfigBase,
    EnvVariable,
    FileVariable,
    KeyringVariable,
    StrPWithVar,
    TextVariable,
    VariableName,
)


class _Named(ConfigBase):
    name: VariableName


class _WithVar(ConfigBase):
    value: StrPWithVar | None = None


def test_variable_name_accepts_valid_names_and_rejects_others() -> None:
    for name in ("API_TOKEN", "_B2", "x"):
        assert _Named.model_validate({"name": name}).name == name

    for name in ("", "API-TOKEN", "1A", "A B", "${A}"):
        with pytest.raises(ValidationError):
            _Named.model_validate({"name": name})


def test_strp_with_var_accepts_placeholders_and_rejects_empty_or_invalid_syntax() -> None:
    value = "https://${HOST}/$$literal"
    assert _WithVar.model_validate({"value": value}).value == value

    for invalid in ("", "${UNCLOSED", "${bad-name}", "${}", "prefix ${"):
        with pytest.raises(ValidationError):
            _WithVar.model_validate({"value": invalid})


def test_variable_source_models_parse_aliases_and_reject_empty_sources() -> None:
    assert EnvVariable.model_validate({"env": "API_TOKEN"}) == EnvVariable(env="API_TOKEN")
    assert KeyringVariable.model_validate({"keyring-service": "svc", "keyring-user": "usr"}) == KeyringVariable(
        keyring_service="svc", keyring_user="usr"
    )
    assert TextVariable.model_validate({"text": "literal"}) == TextVariable(text="literal")
    assert FileVariable.model_validate({"file": "secrets/token.txt"}) == FileVariable(file=Path("secrets/token.txt"))

    invalid_factories = (
        lambda: TextVariable(text=""),
        lambda: EnvVariable(env=""),
        lambda: KeyringVariable.model_validate({"keyring-service": "", "keyring-user": "usr"}),
        lambda: KeyringVariable.model_validate({"keyring-service": "svc"}),
    )
    for factory in invalid_factories:
        with pytest.raises(ValidationError):
            factory()
