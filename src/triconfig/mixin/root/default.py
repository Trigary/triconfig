"""
Handling of default values for configuration entries.
The default values that should be set are defined in the schema in a declarative manner;
this module is responsible for actually setting them.
"""

from triconfig.impl.feature.default import _resolve_value_default
from triconfig.main.basic import ConfigError, ConfigRoot, ConfigRootMixin


class ConfigDefaultError(ConfigError):
    """Raised when a default value cannot be resolved or validated."""


class DefaultsMixin(ConfigRootMixin):
    """
    Resolves :class:`~triconfig.annotation.DefaultVal` annotations in loaded configs.

    .. code-block:: python

        class Example(ConfigRoot, DefaultsMixin):
            default_value: str = "value"
            example: Annotated[str, DefaultVal.From("default_value")] = DefaultVal.UNSET
    """

    @classmethod
    def apply_mixin_resolving[M: ConfigRoot](cls, config: M) -> M:
        return _resolve_value_default(config, config)
