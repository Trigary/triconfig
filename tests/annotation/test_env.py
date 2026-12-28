from triconfig import EnvOverrideAllowed


def test_allowed_defaults_to_true_and_can_be_disabled() -> None:
    assert EnvOverrideAllowed().allowed is True
    assert EnvOverrideAllowed(True).allowed is True
    assert EnvOverrideAllowed(False).allowed is False
