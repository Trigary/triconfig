"""
Configuration loading logic, including import handling.
Works with root-level pydantic models (see :class:`ConfigRoot`).
They may mix in :class:`~triconfig.mixin.ImportsMixin` to reference further configuration files.
"""

import logging
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import json5
import yaml
from pydantic import BaseModel

from triconfig.impl.feature.merge import merge_models
from triconfig.main.basic import ConfigError, ConfigRoot, ConfigRootMixin
from triconfig.mixin.root.imports import ImportsMixin

_logger = logging.getLogger(__name__)


class ConfigCycleError(ConfigError):
    """Raised when configuration imports form a cycle; :attr:`chain` tuple contains the traversed paths."""

    chain: tuple[Path, ...]
    """The traversed paths, starting and ending with the repeated path."""

    def __init__(self, chain: Sequence[Path]) -> None:
        self.chain = tuple(chain)
        rendered = " -> ".join(str(p) for p in self.chain)
        super().__init__(f"import cycle detected: {rendered}")


@dataclass(frozen=True)
class LoadedConfig[M: BaseModel]:
    """A loaded config and every file it was loaded from (resolved, deduplicated, in read order)."""

    config: M
    """The config instance that got loaded."""

    loaded_paths: tuple[Path, ...]
    """The various paths that the config got loaded from, deduplicated, in order of reading."""


def load_config[M: ConfigRoot](root_type: type[M], config_paths: Sequence[Path]) -> LoadedConfig[M]:
    """
    Load, merge and validate configs from the given file paths and return a :class:`LoadedConfig` containing the
    *root_type* instance and loaded paths.

    - If the root model extends :class:`~triconfig.mixin.ImportsMixin`, then the referenced configuration files
      will also be resolved (relative to the importing file's directory) and merged.
    - Files listed later override earlier ones (same semantics as with importing).
    - The features of the various mixins are applied.

    Raises :exc:`ConfigError` for I/O, structural, and schema problems, including an empty *config_paths*.
    """
    if not config_paths:
        raise ConfigError("at least one config path is required")
    _logger.info("Loading config(s) from %s", ", ".join(str(p) for p in config_paths))
    mixins = _get_mixins(root_type)
    loaded_paths: list[Path] = []
    try:
        config = _load_config_without_finalization(root_type, config_paths, (), loaded_paths)
        for mixin in mixins:
            config = mixin.apply_mixin_resolving(config)
        for mixin in mixins:
            mixin.apply_mixin_validation(config)
        return LoadedConfig(config=config, loaded_paths=tuple(dict.fromkeys(loaded_paths)))
    except ConfigError:
        raise
    except Exception as exc:
        raise ConfigError(f"could not load config from {config_paths}: {exc}") from exc


def _get_mixins[M: ConfigRoot](root_type: type[M]) -> list[type[ConfigRootMixin]]:
    """Returns the mixins declared for the specified config root type, sorted according to resolving priority."""
    mixins: list[type[ConfigRootMixin]] = []
    for mixin in root_type.__mro__:
        # Skip root/config models and classes that are not mixins.
        if (
            mixin is root_type
            or mixin is ConfigRootMixin
            or not issubclass(mixin, ConfigRootMixin)
            or issubclass(mixin, ConfigRoot)
        ):
            continue
        # A more-derived mixin in the MRO already covers this base mixin.
        if any(issubclass(selected, mixin) for selected in mixins):
            continue
        mixins.append(mixin)
    return sorted(mixins, key=lambda x: x.get_mixin_resolving_priority())


def _load_config_without_finalization[M: ConfigRoot](
    root_type: type[M],
    paths: Sequence[Path],
    loaded_paths_stack: tuple[Path, ...],
    loaded_paths: list[Path],
) -> M:
    """Load and merge configs without running the final cross-config checks."""
    result: M | None = None

    for path in paths:
        path = Path(path).resolve()
        _logger.debug("Parsing config: %s", path)
        if path in loaded_paths_stack:
            raise ConfigCycleError([*loaded_paths_stack, path])
        loaded_paths.append(path)

        config = root_type.model_validate(_load_file(path))
        if isinstance(config, ImportsMixin) and config.imports:
            child_paths = [path.parent / imported_path for imported_path in config.imports]
            children = _load_config_without_finalization(
                root_type, child_paths, (*loaded_paths_stack, path), loaded_paths
            )
            config = merge_models(children, config)

        result = config if result is None else merge_models(result, config)

    assert result is not None
    return result


def _load_file(path: Path) -> dict[str, Any]:
    """Load a config file using the parser selected by its extension."""

    def _load_jsonc() -> Any:
        return json5.loads(path.read_text(encoding="utf-8"))

    def _load_yaml() -> Any:
        text = path.read_text(encoding="utf-8")
        if yaml.compose(text) is None:
            return {}
        return yaml.safe_load(text)

    def _load_toml() -> Any:
        return tomllib.loads(path.read_text(encoding="utf-8"))

    try:
        loader = {
            ".json": _load_jsonc,
            ".jsonc": _load_jsonc,
            ".yaml": _load_yaml,
            ".yml": _load_yaml,
            ".toml": _load_toml,
        }[path.suffix.lower()]
    except KeyError:
        raise ConfigError(f"unsupported config file extension {path.suffix!r} in {path}") from None

    try:
        data = loader()
    except Exception as exc:
        raise ConfigError(f"could not read/parse config file {path}: {exc}") from exc

    if not isinstance(data, dict):
        raise ConfigError(f"config root must be an object, got {type(data).__name__} in {path}")
    return data
