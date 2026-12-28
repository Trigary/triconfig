"""
Environment-variable override implementation for loaded configuration models.
"""

import logging
import os
from dataclasses import dataclass
from typing import Any

from pydantic import AliasChoices, AliasPath, BaseModel, TypeAdapter, ValidationError
from pydantic.fields import FieldInfo

from triconfig.annotation.env import EnvOverrideAllowed
from triconfig.impl.annotations import iter_meta_of_type
from triconfig.impl.containers import map_container_items
from triconfig.impl.models import update_model
from triconfig.main.basic import ConfigError

_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _EnvPath:
    """Candidate name paths for lookup; the first entry is the canonical field path."""

    variants: tuple[tuple[str, ...], ...]

    @classmethod
    def root(cls) -> _EnvPath:
        """Return the empty path at the configuration root."""
        return cls(((),))

    @property
    def canonical_path(self) -> tuple[str, ...]:
        """Return the canonical field path for diagnostics."""
        return self.variants[0]

    def field(self, field_name: str, field_names: tuple[str, ...]) -> _EnvPath:
        """Return the path for a child field using *field_name* and candidate *field_names* for lookup."""
        return _EnvPath(tuple((*variant, name) for variant in self.variants for name in field_names))

    def item(self, key: str) -> _EnvPath:
        """Return the path for a container item, retaining collection-wide fallbacks."""
        indexed = tuple((*variant, key) for variant in self.variants)
        return _EnvPath((*indexed, *self.variants))


def _field_env_names(field_name: str, field_info: FieldInfo) -> tuple[str, ...]:
    """Return the field name and its string aliases in lookup priority order."""
    name_candidates = [field_name]

    def add_alias(alias: str | AliasPath | AliasChoices | None) -> None:
        # Flatten AliasChoices and append string aliases in lookup order.
        # AliasPath describes a nested input path rather than an alternate field name; it is intentionally ignored.
        if isinstance(alias, str):
            name_candidates.append(alias)
        elif isinstance(alias, AliasChoices):
            for choice in alias.choices:
                add_alias(choice)

    add_alias(field_info.alias)
    add_alias(field_info.validation_alias)
    return tuple(dict.fromkeys(name_candidates))


def _annotation_override_policy(field_info: FieldInfo) -> bool | None:
    """Return the explicit :class:`EnvOverrideAllowed` policy declared in *field_info*, or ``None`` if absent."""
    # Collect all explicit policies; any annotation that disallows overrides wins.
    policies = [
        item is EnvOverrideAllowed or item.allowed
        for item in iter_meta_of_type(
            field_info.annotation,
            tuple(field_info.metadata),
            EnvOverrideAllowed,
            recursive=True,
            include_types=True,
        )
    ]
    return all(policies) if policies else None


@dataclass(frozen=True)
class _EnvOverrideApplier:
    """Walks a model tree and applies matching environment-variable overrides."""

    prefix: str
    delimiter: str
    override_all: bool

    def apply[M: BaseModel](self, model: M) -> M:
        """Return *model* with eligible environment-variable overrides applied."""
        return self._apply_model(model, _EnvPath.root(), self.override_all)

    def _apply_model[M: BaseModel](self, model: M, path: _EnvPath, inherited_policy: bool) -> M:
        cls = type(model)
        updates: dict[str, Any] = {}
        env_sources: dict[str, str] = {}

        for field_name, field_info in cls.model_fields.items():
            # Resolve the field policy from annotations or the inherited default.
            explicit_policy = _annotation_override_policy(field_info)
            policy = inherited_policy if explicit_policy is None else explicit_policy
            field_path = path.field(field_name, _field_env_names(field_name, field_info))
            field_value = getattr(model, field_name)

            # Recurse into nested models and containers with this field's effective policy.
            new_value = self._apply_value(field_value, field_path, policy)
            if new_value is not field_value:
                updates[field_name] = new_value

            # Direct environment-variable overrides take precedence over nested model updates.
            if policy and (match := self._lookup_env(field_path)) is not None:
                env_name, raw = match
                env_sources[field_name] = env_name
                _logger.debug("Applying env override %s to %s", env_name, ".".join(field_path.canonical_path))
                updates[field_name] = self._parse_value(field_info, raw)

        # Avoid rebuilding and revalidating when nothing changed.
        if not updates:
            return model

        try:
            return update_model(
                model,
                updates,
                fields_set_only=True,
                fields_set=model.model_fields_set | set(updates),
            )
        except ValidationError as exc:
            # Keep only the root field locations that actually failed validation.
            failing = {str(error["loc"][0]) for error in exc.errors() if error.get("loc")} & env_sources.keys()
            # Include direct environment-variable sources for failing fields.
            sources = ", ".join(
                f"{'.'.join((*path.canonical_path, field_name))} via {env_name}"
                for field_name, env_name in env_sources.items()
                if field_name in failing
            )
            details = f" ({sources})" if sources else ""
            raise ConfigError(f"invalid environment override for {cls.__name__}{details}: {exc}") from exc

    def _apply_value(self, value: Any, path: _EnvPath, inherited_policy: bool) -> Any:
        if isinstance(value, BaseModel):
            return self._apply_model(value, path, inherited_policy)
        return map_container_items(
            value,
            lambda item, key: self._apply_value(item, path.item(str(key)), inherited_policy),
        )

    def _lookup_env(self, path: _EnvPath) -> tuple[str, str] | None:
        """Return the matching uppercase environment variable name and value, or ``None``."""
        for variant in path.variants:
            name = (self.prefix + self.delimiter.join(variant)).upper()
            if (value := os.environ.get(name)) is not None:
                return name, value
        return None

    @staticmethod
    def _parse_value(field_info: FieldInfo, raw: str) -> Any:
        """Parse *raw* with Pydantic, trying JSON first for collection-shaped input.

        .. code-block:: python

            _parse_value(int_field, "42")  # 42
            _parse_value(list_field, "[1, 2]")  # [1, 2]
        """
        assert field_info.annotation is not None
        adapter = TypeAdapter(field_info.annotation)
        # Try JSON first when the input looks like a collection.
        parsers = [adapter.validate_python, adapter.validate_json]
        if raw.strip().startswith(("[", "{")):
            parsers.reverse()
        # Fall back to JSON parsing for scalar JSON tokens, then let validation report errors.
        for parser in parsers:
            try:
                return parser(raw)
            except ValidationError:
                pass
        return raw
