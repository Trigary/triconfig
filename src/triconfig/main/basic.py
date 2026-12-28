"""
Basic building blocks of declarative configuration schemas.
"""

import typing
from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, SerializationInfo, SerializerFunctionWrapHandler, model_serializer
from pydantic.main import IncEx


class ConfigError(Exception):
    """Base class for configuration loading/resolution errors."""


class ConfigBase(BaseModel):
    """Base Pydantic model for configurations."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        populate_by_name=True,
        alias_generator=lambda field_name: field_name.replace("_", "-"),
        serialize_by_alias=True,
    )

    @model_serializer(mode="wrap")
    def serializer_include_literals(
        self, next_serializer: SerializerFunctionWrapHandler, info: SerializationInfo
    ) -> dict[str, Any]:
        """
        Serialized the model. Non-``None`` literal fields are included, as they are
        usually required if the exported config is to be parsed (loaded) again.
        """
        from triconfig.impl.annotations import walk_annotation

        result = next_serializer(self)

        def is_literal_annotation(annotation: Any) -> bool:
            branches = [branch for branch, _ in walk_annotation(annotation) if branch is not type(None)]
            return bool(branches) and all(typing.get_origin(branch) is typing.Literal for branch in branches)

        # info.by_alias is None when alias mode comes from model_config.serialize_by_alias.
        if (by_alias := info.by_alias) is None:
            by_alias = type(self).model_config.get("serialize_by_alias", False)

        # Rebuild in schema field order so re-added literal fields stay in place.
        ordered: dict[str, Any] = {}
        for field_name, field_info in type(self).model_fields.items():
            key = (field_info.serialization_alias or field_info.alias or field_name) if by_alias else field_name
            if key in result:
                ordered[key] = result[key]
                continue
            # Re-add non-None literal fields omitted by dump filters such as exclude_defaults.
            if field_info.exclude or not is_literal_annotation(field_info.annotation):
                continue
            if info.include is not None:
                if isinstance(info.include, Mapping):
                    if not bool(info.include.get(field_name)):
                        continue
                elif field_name not in info.include:
                    continue
            if info.exclude_unset and field_name not in self.model_fields_set:
                continue
            if info.exclude is not None:
                if isinstance(info.exclude, Mapping):
                    if bool(info.exclude.get(field_name)):
                        continue
                    # Must not skip here: info.exclude[field_name] is a non-truthy value
                elif field_name in info.exclude:
                    continue
            if (value := getattr(self, field_name)) is not None:
                ordered[key] = value
        # Keep any extra keys (such as computed fields) after the schema fields.
        for key, value in result.items():
            if key not in ordered:
                ordered[key] = value
        return ordered


class ConfigRoot(ConfigBase):
    """
    Base class of root-level configuration objects: the schema type handed to :func:`load_config`.
    Optional features can be added by mixing in classes based on :class:`ConfigRootMixin`.
    """

    def to_json(
        self,
        *,
        include: IncEx | None = None,
        exclude: IncEx | None = None,
        by_alias: bool | None = None,
        exclude_unset: bool = True,
        exclude_defaults: bool = False,
        exclude_none: bool = False,
        indent: int | None = 2,
        ensure_ascii: bool = False,
        trailing_newline: bool = False,
    ) -> str:
        """
        Serialize the config to a JSON string.

        - *include*, *exclude*: Pydantic ``model_dump_json`` include/exclude filter (field names or nested filters).
        - *by_alias*: whether to serialize using schema aliases; ``None`` defers to the model config (aliases are
          enabled by default on :class:`ConfigRoot`).
        - *exclude_unset*: omit fields that were not explicitly set; enabled by default
        - *exclude_defaults*: omit fields equal to their defaults; disabled by default.
        - *exclude_none*: omit fields whose value is ``None``; disabled by default.
        - *indent*: indentation width, or ``None`` for compact output; defaults to 2.
        - *ensure_ascii*: escape non-ASCII characters; disabled by default.
        - *trailing_newline*: append a final newline; disabled by default.

        Non-``None`` literal fields are always included unless excluded because they are usually required to parse
        the exported config again.
        """
        if by_alias is None:
            by_alias = bool(self.model_config.get("serialize_by_alias", False))
        text = self.model_dump_json(
            indent=indent,
            ensure_ascii=ensure_ascii,
            include=include,
            exclude=exclude,
            by_alias=by_alias,
            exclude_unset=exclude_unset,
            exclude_defaults=exclude_defaults,
            exclude_none=exclude_none,
        )
        return f"{text}\n" if trailing_newline else text


class ConfigRootMixin:
    """
    Base class of optional :class:`ConfigRoot` features.
    """

    @classmethod
    def apply_mixin_resolving[M: ConfigRoot](cls, config: M) -> M:
        """Returns an updated *config* as part of this mixin's feature; the default implementation does nothing."""
        return config

    @classmethod
    def get_mixin_resolving_priority(cls) -> int:
        """
        Determines when this class's resolving and validation hooks should be called in relation to those of other
        classes. Classes with smaller priority values are called before those with greater values. The default
        value is zero. Negative values are allowed.
        """
        return 0

    @classmethod
    def apply_mixin_validation(cls, config: ConfigRoot) -> None:
        """Validate *config* for this mixin's feature; the default implementation does nothing."""
