import pytest

from triconfig import ConfigError, ScopedVar, SupportsVar


def test_supports_var_extracts_names_and_ignores_escaped_dollars() -> None:
    names = SupportsVar.extract_variable_names("$$ and ${A} and $B and ${A} and ${_B2}")

    assert isinstance(names, frozenset)
    assert names == {"A", "_B2"}
    assert SupportsVar.extract_variable_names("$${literal}") == frozenset()


def test_supports_var_substitution_does_not_rescan_replacements() -> None:
    result = SupportsVar.substitute("$$ and ${A} and ${A}", lambda _name: "${B}")

    assert result == "$ and ${B} and ${B}"
    assert SupportsVar.substitute("$${literal}", lambda _name: "replaced") == "${literal}"
    with pytest.raises(ConfigError, match="invalid placeholder syntax"):
        SupportsVar.substitute("prefix ${", lambda _name: "unused")


def test_supports_var_is_not_instantiable() -> None:
    with pytest.raises(TypeError):
        SupportsVar()


def test_scoped_var_normalizes_and_validates_names() -> None:
    assert ScopedVar("HOST").variable_names == ("HOST",)
    assert ScopedVar(("HOST", "TOKEN")).variable_names == ("HOST", "TOKEN")

    with pytest.raises(TypeError, match="must be a string or a tuple"):
        ScopedVar(())  # ty:ignore[invalid-argument-type]
    with pytest.raises(TypeError, match="must be a string or a tuple"):
        ScopedVar(["HOST"])  # ty:ignore[invalid-argument-type]
    with pytest.raises(ValueError, match="invalid scoped variable name"):
        ScopedVar("bad-name")
    with pytest.raises(ValueError, match="invalid scoped variable name"):
        ScopedVar((1,))  # ty:ignore[invalid-argument-type]
    with pytest.raises(ValueError, match="duplicate scoped variable name"):
        ScopedVar(("HOST", "HOST"))
