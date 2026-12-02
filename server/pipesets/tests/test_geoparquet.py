import json

import pyarrow as pa
import pytest

from pipesets.geoparquet import geo_metadata


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(b"not json", id="malformed-json"),
        pytest.param(b"null", id="null-metadata"),
        pytest.param(b"{}", id="missing-geo-declarations"),
        pytest.param(
            json.dumps(
                {
                    "version": "1.1.0",
                    "primary_column": "missing",
                    "columns": {"missing": {"encoding": "WKB", "geometry_types": []}},
                }
            ).encode(),
            id="geometry-column-absent-from-schema",
        ),
    ],
)
def test_invalid_geo_metadata_is_rejected(raw):
    # Supply a Parquet schema whose geo declaration cannot describe its columns.
    schema = pa.schema([("shape", pa.binary())], metadata={b"geo": raw})

    # Verify: Invalid metadata produces an explicit GeoParquet error.
    with pytest.raises(ValueError, match="Invalid GeoParquet"):
        geo_metadata(schema)


def test_schema_without_geo_metadata_has_no_geo_declaration():
    # Read a schema containing only unrelated application metadata.
    geo = geo_metadata(pa.schema([("id", pa.string())], metadata={b"pandas": b"{}"}))

    # Verify: Ordinary Parquet data does not acquire GeoParquet declarations.
    assert geo is None
