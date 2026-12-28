"""
Definition of custom scalar types.
"""

from typing import Annotated

import annotated_types

type StrP = Annotated[str, annotated_types.Len(1)]
"""Non-empty string."""
