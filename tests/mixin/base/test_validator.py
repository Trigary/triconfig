import pytest
from pydantic import ValidationError

from triconfig import ConfigBase, mixin_exactly_one


class _ExactlyOne(ConfigBase, mixin_exactly_one("a", "b")):
    a: str | None = None
    b: str | None = None


@pytest.mark.parametrize(
    ("payload", "expected_a", "expected_b"),
    [
        ({"a": "x"}, "x", None),
        ({"b": "y"}, None, "y"),
        ({"a": "x", "b": None}, "x", None),
        ({"a": ""}, "", None),
    ],
)
def test_exactly_one_non_none_value_is_valid(
    payload: dict[str, str | None], expected_a: str | None, expected_b: str | None
) -> None:
    model = _ExactlyOne.model_validate(payload)

    assert model.a == expected_a
    assert model.b == expected_b


@pytest.mark.parametrize("payload", [{}, {"a": None}, {"a": "x", "b": "y"}])
def test_zero_or_multiple_non_none_values_are_rejected(payload: dict[str, str | None]) -> None:
    with pytest.raises(ValidationError, match="exactly one"):
        _ExactlyOne.model_validate(payload)


def test_falsy_non_none_values_count_as_set() -> None:
    class _Falsy(ConfigBase, mixin_exactly_one("flag", "count")):
        flag: bool | None = None
        count: int | None = None

    assert _Falsy.model_validate({"flag": False}).flag is False
    assert _Falsy.model_validate({"count": 0}).count == 0


def test_invalid_field_declarations_are_rejected() -> None:
    with pytest.raises(ValueError, match="mixin_exactly_one requires at least one field"):
        mixin_exactly_one()
    with pytest.raises(ValueError, match=r"duplicate field.*mixin_exactly_one"):
        mixin_exactly_one("a", "a")

    with pytest.raises(ValueError, match=r"mixin_exactly_one: unknown field.*typo"):

        class _Unknown(ConfigBase, mixin_exactly_one("a", "typo")):
            a: str | None = None

    with pytest.raises(ValueError, match=r"mixin_exactly_one: unknown field.*model_dump"):

        class _MethodName(ConfigBase, mixin_exactly_one("model_dump")):
            a: str | None = None
