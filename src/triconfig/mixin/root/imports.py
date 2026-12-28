"""
Importing of referenced configuration files.
"""

from pathlib import Path

from pydantic import Field

from triconfig.main.basic import ConfigBase, ConfigRootMixin


class ImportsMixin(ConfigRootMixin, ConfigBase):
    """
    Adds an :attr:`imports` field; :func:`~triconfig.main.load_config` resolves the referenced files relative to the
    importing config.

    Imported configs are merged first in listed order (later imports override earlier ones). The importing config is
    then merged last as the override; merge annotations control how fields combine.

    .. code-block:: python

        class Example(ConfigRoot, ImportsMixin):
            name: str

    Config file example:

    .. code-block:: json

        {"imports": ["base.jsonc"], "name": "app"}
    """

    imports: tuple[Path, ...] = Field(default_factory=tuple)
    """The config files referenced directly by this config instance."""
