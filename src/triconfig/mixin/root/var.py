"""
Root mixins and resolver interfaces for ``${var}`` placeholders and user-defined variables.
"""

import logging
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from typing import Annotated, Any, ClassVar

from frozendict import frozendict
from pydantic import BaseModel, Field, PrivateAttr

from triconfig.annotation.merge import MergeDict
from triconfig.impl.feature.var_common import resolve_placeholders, validate_placeholders
from triconfig.impl.feature.var_user import resolve_user_variables
from triconfig.main.basic import ConfigBase, ConfigError, ConfigRoot, ConfigRootMixin
from triconfig.typedef.container import FrozenDict
from triconfig.typedef.var import Variable, VariableName

_logger = logging.getLogger(__name__)


class ScopedValueResolver[M: ConfigRoot = ConfigRoot](ABC):
    """
    Interface for resolving scoped variable values during config loading.
    Parameterize it with the root config type (``ScopedValueResolver[MyConfig]``).
    """

    def initialize(self, config_root: M) -> None:
        """Prepare the resolver before scoped variables are resolved for *config_root*."""

    @abstractmethod
    def resolve(self, root: M, parent: BaseModel | None, current: BaseModel, var_name: str) -> str:
        """Return the value for *var_name* in *current*, whose parent is *parent* and root is *root*."""

    def finish(self, config_root: M) -> None:
        """Release resolver resources after resolution completes or fails for *config_root*."""


class VariableResolutionError(ConfigError):
    """Raised when one or more user-defined variable value sources cannot be resolved at load time."""

    def __init__(self, failures: Sequence[str]) -> None:
        self.failures: list[str] = list(failures)
        super().__init__("; ".join(self.failures))


class VariablesMixin(ConfigRootMixin, ConfigBase):
    """
    Root mixin enabling ``${var}`` placeholder validation and scoped variable resolution.
    Use the :class:`UserVariablesMixin` instead if you also want to support user-defined variables.

    Scoped variables are declared with :class:`~triconfig.annotation.ScopedVar` annotations.
    :attr:`scoped_value_resolver` may be ``None`` (declaration validation only) or a :class:`ScopedValueResolver`
    instance (resolution/substitution too). If no resolver was specified, then strings can be substituted manually
    using ``SupportsVar.substitute(value, "your-desired-value-here")``.

    Validation means that ``${var}`` placeholders are identified in each
    :class:`~triconfig.annotation.SupportsVar`-annotated string and an error is raised if a placeholder does not name
    a declared variable.

    .. code-block:: python

        class Example(ConfigRoot, VariablesMixin):
            url: Annotated[StrPWithVar, ScopedVar("API_HOST")] = "${API_HOST}/api"
    """

    scoped_value_resolver: ClassVar[ScopedValueResolver[Any] | None] = None
    """Resolver assigning values to variables declared with :class:`~triconfig.annotation.ScopedVar`."""

    _placeholders_processed: bool = PrivateAttr(default=False)

    @classmethod
    def get_mixin_resolving_priority(cls) -> int:
        return 100  # Run after env overrides/defaults so placeholders see final values.

    @classmethod
    def apply_mixin_resolving[M: ConfigRoot](cls, config: M) -> M:
        resolved = resolve_placeholders(
            config,
            user_variable_values=frozendict(),
            user_variable_names=set(),
            substitute_user_variables=False,
            scoped_resolver=getattr(type(config), "scoped_value_resolver", None),
        )
        assert isinstance(resolved, VariablesMixin)
        resolved._placeholders_processed = True
        return resolved

    @classmethod
    def apply_mixin_validation(cls, config: ConfigRoot) -> None:
        """Validate placeholders for directly validated configs."""
        assert isinstance(config, VariablesMixin)
        if not config._placeholders_processed:
            validate_placeholders(config, set())


class UserVariablesMixin(VariablesMixin):
    """
    Root mixin adding a :attr:`user_variables` mapping (config alias ``variables``) and optional automatic substitution.
    Scoped variable resolution from :class:`VariablesMixin` remains available.

    By default, ``${var}`` placeholders in :class:`~triconfig.annotation.SupportsVar`-annotated strings are replaced
    automatically on load. Set ``substitute_user_variables = False`` to keep them as-is; resolved values are still
    available in :attr:`user_variable_values`, and strings can be substituted manually using
    ``SupportsVar.substitute(value, config.user_variable_values.__getitem__)``.

    ``${var}`` placeholders are validated, meaning they are identified in each
    :class:`~triconfig.annotation.SupportsVar`-annotated string and an error is raised if a placeholder does not name
    a declared user-defined or active scoped variable.

    .. code-block:: python

        class Example(ConfigRoot, UserVariablesMixin):
            substitute_user_variables = True
            token: StrPWithVar = "${TOKEN}"

        # Example config data: {"variables": {"TOKEN": {"env": "EXAMPLE_TOKEN"}}}
    """

    substitute_user_variables: ClassVar[bool] = True
    """
    Whether to replace ``${var}`` placeholders in :class:`~triconfig.annotation.SupportsVar`-annotated strings using
    resolved user variables on load.
    """

    user_variables: Annotated[FrozenDict[VariableName, Variable], MergeDict()] = Field(
        default_factory=frozendict, alias="variables"
    )
    """The variable sources defined within the config."""

    # Pydantic requires PrivateAttr names to start with "_"; the property below exposes it.
    # PrivateAttr is required because this field mustn't be exposed in data dumps, mustn't be parsed from data, etc.
    _user_variable_values: frozendict[VariableName, str] | None = PrivateAttr(default=None)

    @property
    def user_variable_values(self) -> Mapping[VariableName, str]:
        """
        Resolved variable values attached by :func:`~triconfig.main.load_config`; empty for directly validated models.
        """
        return self._user_variable_values if self._user_variable_values is not None else frozendict()

    @classmethod
    def apply_mixin_resolving[M: ConfigRoot](cls, config: M) -> M:
        assert isinstance(config, UserVariablesMixin)
        _logger.debug(
            "Resolving user variables for %s: %s", type(config).__name__, ", ".join(config.user_variables) or "<none>"
        )
        resolved_user_variables = frozendict(resolve_user_variables(config.user_variables))
        result = config.model_copy()
        result._user_variable_values = resolved_user_variables
        final = resolve_placeholders(
            result,
            user_variable_values=resolved_user_variables,
            user_variable_names=set(result.user_variables),
            substitute_user_variables=config.substitute_user_variables,
            scoped_resolver=config.scoped_value_resolver,
        )
        assert isinstance(final, VariablesMixin)
        final._placeholders_processed = True
        return final

    @classmethod
    def apply_mixin_validation(cls, config: ConfigRoot) -> None:
        assert isinstance(config, UserVariablesMixin)
        if not config._placeholders_processed:
            validate_placeholders(config, set(config.user_variables))
