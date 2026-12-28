"""
Shared placeholder traversal, validation, and resolution.
"""

from collections.abc import Callable, Mapping
from collections.abc import Set as AbstractSet
from typing import TYPE_CHECKING, Any, get_args, get_origin

from pydantic import BaseModel, ValidationError
from pydantic.fields import FieldInfo

from triconfig.annotation.var import ScopedVar, SupportsVar
from triconfig.impl.annotations import iter_meta_of_type
from triconfig.impl.containers import runtime_container_kind, select_container_annotation
from triconfig.impl.models import collect_model_updates, map_model_fields, update_model
from triconfig.main.basic import ConfigError, ConfigRoot

if TYPE_CHECKING:
    from triconfig.mixin.root.var import ScopedValueResolver


def scoped_variable_names_from_annotation(
    annotation: Any, metadata: tuple[Any, ...], inherited_names: frozenset[str]
) -> frozenset[str]:
    """Return *inherited_names* extended with scoped variable names declared in *annotation* metadata."""
    declared_names = {
        name for meta in iter_meta_of_type(annotation, metadata, ScopedVar) for name in meta.variable_names
    }
    return inherited_names | declared_names


def _map_annotation_value(
    annotation: Any,
    value: Any,
    metadata: tuple[Any, ...],
    *,
    scoped_names: frozenset[str],
    on_string: Callable[[str, frozenset[str]], str],
    on_model: Callable[[BaseModel, frozenset[str]], BaseModel] | None = None,
) -> Any:
    """
    Transform *value* by following its *annotation* and *metadata*.

    - Scoped variable names declared via :class:`ScopedVar` are accumulated for the value and its descendants.
    - A string is passed to *on_string* only if its annotation has :class:`SupportsVar`.
    - Dicts, lists, tuples, and sets are processed item by item using their element annotations.
      Fixed-length tuples use a separate annotation for each position.
    - A nested model is passed to *on_model* when provided; otherwise it is left unchanged.
    - A container is rebuilt only when one of its items changes.
    - Values that do not match a supported container or string type are left unchanged.

    .. admonition:: Example

        For ``dict[str, tuple[StrPWithVar, str]]``, the value ``{"a": ("${HOST}", "${NAME}")}``
        sends ``"${HOST}"`` to *on_string* and leaves ``"${NAME}"`` unchanged because it is a plain ``str``.
    """
    # Accumulate scoped variables declared by this annotation before handling the value.
    active_scoped_names = scoped_variable_names_from_annotation(annotation, metadata, scoped_names)
    # Leave nested model handling to the caller so it can preserve model and parent context.
    if isinstance(value, BaseModel):
        return on_model(value, active_scoped_names) if on_model is not None else value
    # Replace only strings annotated with SupportsVar.
    if isinstance(value, str):
        supports_var = any(iter_meta_of_type(annotation, metadata, SupportsVar, include_types=True))
        return on_string(value, active_scoped_names) if supports_var else value

    # Recurse into the matching container annotation using its key/element type arguments.
    kind = runtime_container_kind(value)
    if kind is None:
        return value
    branch = select_container_annotation(annotation, metadata, value, kind)
    if branch is None:
        return value
    args = get_args(branch)

    def map_item(item: Any, item_annotation: Any) -> Any:
        return _map_annotation_value(
            item_annotation,
            item,
            (),
            scoped_names=active_scoped_names,
            on_string=on_string,
            on_model=on_model,
        )

    # Map both keys and values of mappings using their respective annotations.
    if kind == "mapping":
        key_annotation, value_annotation = args[:2] if len(args) >= 2 else (Any, Any)
        mapped = type(value)(
            {map_item(key, key_annotation): map_item(item, value_annotation) for key, item in value.items()}
        )
    else:
        # Fixed tuples use positional type arguments; other containers share the first type argument.
        fixed_tuple = get_origin(branch) is tuple and bool(args) and args[-1] is not Ellipsis
        child = args[0] if args else Any
        mapped = type(value)(
            map_item(item, args[index] if fixed_tuple and index < len(args) else child)
            for index, item in enumerate(value)
        )
    # Keep the original container instance when mapping did not change it.
    return mapped if mapped != value else value


def _map_placeholder_tree[M: BaseModel](
    config: M,
    *,
    on_string: Callable[[str, frozenset[str], BaseModel | None, BaseModel], str],
    validate: bool = False,
) -> M:
    """
    Walk the model tree under *config* and apply *on_string* to every :class:`SupportsVar`-annotated string.

    *on_string* receives the string, the active scoped variable names for its field, the parent model
    (``None`` for the root model), and the model containing the field. It returns the replacement string.
    Model fields are revalidated when *validate* is set.
    """

    def process[N: BaseModel](node: N, parent: BaseModel | None, inherited_names: frozenset[str]) -> N:
        def process_field(instance: BaseModel, _field_name: str, field_info: FieldInfo, value: Any) -> Any:
            # Map strings and nested models while accumulating annotation-declared scopes.
            return _map_annotation_value(
                field_info.annotation,
                value,
                tuple(field_info.metadata),
                scoped_names=inherited_names,
                on_string=lambda text, scoped_names: on_string(text, scoped_names, parent, instance),
                on_model=lambda child, scoped_names: process(child, instance, scoped_names),
            )

        if not validate:
            # Rebuild the model only if a field mapping produced a change.
            return map_model_fields(node, process_field)
        # Recursively validate nested models and collect any changed field values.
        updates = collect_model_updates(node, process_field)
        try:
            # Revalidate with Pydantic and preserve fields set and private attributes.
            return update_model(node, updates, preserve_private_attributes=True)
        except ValidationError as exc:
            raise ConfigError(f"invalid value after placeholder resolution in {type(node).__name__}: {exc}") from exc

    return process(config, None, frozenset())


def _validate_model_tree[M: BaseModel](model: M) -> M:
    """Revalidate *model* and nested models reached through annotated fields after placeholder resolution."""
    return _map_placeholder_tree(
        model,
        on_string=lambda text, _scoped_names, _parent, _current: text,
        validate=True,
    )


def resolve_placeholders[M: ConfigRoot](
    config: M,
    *,
    user_variable_values: Mapping[str, str],
    user_variable_names: AbstractSet[str],
    substitute_user_variables: bool,
    scoped_resolver: ScopedValueResolver[Any] | None = None,
) -> M:
    """
    Validate placeholders and, when substitution or a scoped resolver is active, apply it and revalidate *config*.

    .. code-block:: python

        resolved = resolve_placeholders(
            config,
            user_variable_values={"HOST": "example"},
            user_variable_names={"HOST"},
            substitute_user_variables=True,
        )
    """
    # Validate all placeholders before touching any values.
    validate_placeholders(config, user_variable_names)
    # Nothing to transform when neither substitution nor a scoped resolver is configured.
    if not substitute_user_variables and scoped_resolver is None:
        return config

    try:
        if scoped_resolver is not None:
            scoped_resolver.initialize(config)

        def replace(text: str, scoped_names: frozenset[str], parent: BaseModel | None, current: BaseModel) -> str:
            # With only a scoped resolver, leave unrelated strings untouched (including $$ escapes).
            if not substitute_user_variables and not (SupportsVar.extract_variable_names(text) & scoped_names):
                return text

            def lookup(name: str) -> str:
                # Scoped values take precedence over user-defined variables.
                if name in scoped_names:
                    if scoped_resolver is not None:
                        return scoped_resolver.resolve(config, parent, current, name)
                elif substitute_user_variables and name in user_variable_values:
                    return user_variable_values[name]
                return f"${{{name}}}"

            return SupportsVar.substitute(text, lookup)

        # Revalidate after replacement because constraints may apply to resolved values.
        config = _validate_model_tree(_map_placeholder_tree(config, on_string=replace))
    finally:
        # Always release resolver state, even when resolution fails.
        if scoped_resolver is not None:
            scoped_resolver.finish(config)
    return config


def validate_placeholders(config: ConfigRoot, user_variable_names: AbstractSet[str]) -> None:
    """Validate ``${var}`` placeholders in :class:`SupportsVar`-annotated strings against user and scoped names."""
    missing: set[str] = set()

    def check(value: str, scoped_names: frozenset[str], _parent: BaseModel | None, _current: BaseModel) -> str:
        # Track variable names in placeholders not covered by active scoped names or user variables.
        missing.update(SupportsVar.extract_variable_names(value) - scoped_names - user_variable_names)
        return value

    _map_placeholder_tree(config, on_string=check)
    if missing:
        raise ConfigError(f"undefined variable(s) in placeholder(s): {', '.join(sorted(missing))}")
