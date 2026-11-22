"""The same deterministic whole-count decision in validation and publication."""
import numpy as np

from pipeline.common import ModelingError

ROUNDING_POLICY = "nonnegative_round_half_up_per_group_v1"


def integer_counts(expected):
    values = np.asarray(expected, dtype=float)
    if not np.isfinite(values).all() or (values < 0).any() or (values > 2**53 - 1).any():
        raise ModelingError("Invalid or unrepresentable expected request count")
    return np.floor(values + 0.5).astype(np.int64)
