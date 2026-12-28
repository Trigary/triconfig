"""
Annotations controlling environment-variable overrides.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class EnvOverrideAllowed:
    """
    Annotation allowing or denying environment-variable overrides for the annotated field and its descendants.
    Descendants inherit this policy unless they declare their own :class:`EnvOverrideAllowed` annotation.
    """

    allowed: bool = True
    """Whether environment-variable overrides are allowed."""
