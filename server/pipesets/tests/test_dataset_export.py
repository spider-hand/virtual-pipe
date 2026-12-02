from decimal import Decimal

import pyarrow as pa
import pytest

from pipesets.dataset_export import parquet_value


@pytest.mark.parametrize(
    "value,expected",
    [
        pytest.param("1.25", "1.2", id="positive-tie-rounds-down-to-even"),
        pytest.param("1.35", "1.4", id="positive-tie-rounds-up-to-even"),
        pytest.param("-1.25", "-1.2", id="negative-tie-rounds-up-to-even"),
        pytest.param("-1.35", "-1.4", id="negative-tie-rounds-down-to-even"),
    ],
)
def test_parquet_decimal_rounding_uses_nearest_even_at_ties(value, expected):
    # Round a value exactly halfway between two representable decimals.
    result = parquet_value(Decimal(value), pa.decimal128(3, 1))

    # Verify that ties round to the nearest even final digit for either sign.
    assert result == Decimal(expected)
