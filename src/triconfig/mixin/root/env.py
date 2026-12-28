"""
Root mixin enabling environment-variable overrides.
"""

from typing import ClassVar, cast

from pydantic import BaseModel

from triconfig.impl.feature.env import _EnvOverrideApplier
from triconfig.main.basic import ConfigRoot, ConfigRootMixin


class EnvOverridesMixin(ConfigRootMixin, BaseModel):
    """
    Root mixin enabling environment-variable overrides.

    Without this mixin, no environment-variable overrides are applied. Fields are overridable when annotated with
    :class:`~triconfig.annotation.EnvOverrideAllowed`, or by default when :attr:`env_override_all` is true;
    ``EnvOverrideAllowed(False)`` disables overrides for the annotated field and its descendants unless a descendant
    declares its own :class:`~triconfig.annotation.EnvOverrideAllowed` annotation.

    Environment variable names combine nested field names and ``alias``/``validation_alias`` values using
    :attr:`env_prefix` and :attr:`env_delimiter`, uppercased.

    .. code-block:: python

        class Example(ConfigRoot, EnvOverridesMixin):
            env_prefix = "APP_"
            value: Annotated[str, EnvOverrideAllowed()] = "default"
    """

    env_prefix: ClassVar[str] = ""
    """Prefix prepended to generated environment variable names."""

    env_delimiter: ClassVar[str] = "__"
    """Delimiter inserted between nested path segments in environment variable names."""

    env_override_all: ClassVar[bool] = False
    """
    Whether fields without :class:`~triconfig.annotation.EnvOverrideAllowed` annotations are env-overridable by default.
    """

    @classmethod
    def get_mixin_resolving_priority(cls) -> int:
        return -100  # Run before defaults so env overrides feed default resolution.

    @classmethod
    def apply_mixin_resolving[M: ConfigRoot](cls, config: M) -> M:
        root_cls = cast("type[EnvOverridesMixin]", type(config))
        applier = _EnvOverrideApplier(root_cls.env_prefix, root_cls.env_delimiter, root_cls.env_override_all)
        return applier.apply(config)
