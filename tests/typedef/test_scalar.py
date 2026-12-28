import pytest
from pydantic import ValidationError

from triconfig import ConfigBase, StrP


class _Text(ConfigBase):
    value: StrP


def test_strp_accepts_non_empty_strings_and_rejects_other_values() -> None:
    assert _Text.model_validate({"value": "x"}).value == "x"
    assert _Text.model_validate({"value": " "}).value == " "

    for invalid in ("", None, 123, []):
        with pytest.raises(ValidationError):
            _Text.model_validate({"value": invalid})
