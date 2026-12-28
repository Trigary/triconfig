import datetime
import importlib
import importlib.metadata
import re
from typing import TypeAliasType

from sphinx.pycode import ModuleAnalyzer

project = "triconfig"
author = "Trigary"
copyright = f"{datetime.datetime.now(tz=datetime.UTC).date().year}, {author}"
release = importlib.metadata.version("triconfig")
version = release

extensions = [
    "myst_parser",
    "sphinx.ext.autodoc",
]

autodoc_member_order = "bysource"
autodoc_default_options = {
    "members": True,
    # Pydantic internals whose docstrings are not compatible with reStructuredText.
    "exclude-members": "model_config, model_post_init",
}
add_module_names = False

html_theme = "furo"
exclude_patterns = ["_build"]


def _copy_type_alias_docstrings(app, config):
    # Autodoc looks for type alias docstrings in the source of the documenting
    # package, not in the submodule defining the alias. Sphinx has no public hook
    # for this, so copy them into the package's analyzer.
    for module_name in ("triconfig.annotation", "triconfig.main", "triconfig.mixin", "triconfig.typedef"):
        module = importlib.import_module(module_name)
        analyzer = ModuleAnalyzer.for_module(module_name)
        analyzer.analyze()
        for name in module.__all__:
            obj = getattr(module, name)
            if isinstance(obj, TypeAliasType):
                source = ModuleAnalyzer.for_module(obj.__module__)
                source.analyze()
                if docs := source.attr_docs.get(("", obj.__name__)):
                    analyzer.attr_docs[("", name)] = list(docs)


def _shorten_type_annotations(app, what, name, obj, options, signature, return_annotation):
    # Autodoc emits shortened annotations as ``~module.Type``. Sphinx can fail to
    # parse these in signatures (for example in Pydantic-generated constructors), so
    # replace them with their short display names.
    def shorten(match):
        return match.group(1).rsplit(".", 1)[-1]

    if signature:
        signature = re.sub(r"~([A-Za-z_][A-Za-z0-9_.]*)", shorten, signature)
    if return_annotation:
        return_annotation = re.sub(r"~([A-Za-z_][A-Za-z0-9_.]*)", shorten, return_annotation)
    return signature, return_annotation


def setup(app):
    app.connect("config-inited", _copy_type_alias_docstrings)
    app.connect("autodoc-process-signature", _shorten_type_annotations)
