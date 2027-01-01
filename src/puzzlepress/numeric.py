"""Judging numbers an author wrote."""

import math


def finite(value: float) -> bool:
    """Whether a number can be measured with: no infinity, no NaN, and nothing too large to
    be a float, which YAML and JSON accept as a whole number."""
    try:
        return math.isfinite(value)
    except OverflowError:
        return False
