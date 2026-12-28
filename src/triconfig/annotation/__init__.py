"""
Custom annotation definitions. These can be used to influence how types behave.

.. code-block:: python

    class Example(ConfigBase):
        example: Annotated[tuple[str, ...], MergeList()] = ()
"""

from triconfig.annotation.default import DefaultVal
from triconfig.annotation.env import EnvOverrideAllowed
from triconfig.annotation.merge import MergeDict, MergeList, MergeMeta, MergeSet
from triconfig.annotation.var import ScopedVar, SupportsVar

__all__ = [
    "DefaultVal",
    "EnvOverrideAllowed",
    "MergeDict",
    "MergeList",
    "MergeMeta",
    "MergeSet",
    "ScopedVar",
    "SupportsVar",
]
