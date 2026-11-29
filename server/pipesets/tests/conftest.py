from unittest.mock import patch

import pytest

from pipesets.tests.template_helpers import column


@pytest.fixture
def template_samples():
    return [
        {
            "filename": "assets.csv",
            "format": "csv",
            "source_row_count": 1001,
            "source_schema": None,
            "column_names": ["id", "note", "created", "shape", "mystery"],
            "rows": [],
        },
        {
            "filename": "equipment.parquet",
            "format": "parquet",
            "source_row_count": 1,
            "source_schema": {"fields": []},
            "column_names": ["asset_id"],
            "rows": [["0001"]],
        },
    ]


@pytest.fixture
def inference_result():
    return {
        "files": [
            {
                "filename": "assets.csv",
                "primary_key": "id",
                "columns": [
                    column(
                        "id",
                        rule={
                            "kind": "sequence",
                        },
                    ),
                    column(
                        "note",
                        rule={"kind": "faker", "provider": "text", "locale": "ja_JP"},
                    ),
                    column(
                        "created",
                        "timestamp",
                        {
                            "kind": "timestamp_range",
                            "min": "2026-01-01T00:00:00+09:00",
                            "max": "2026-01-02T00:00:00+09:00",
                            "timezone": "+09:00",
                        },
                    ),
                    column(
                        "shape",
                        "geometry",
                        {
                            "kind": "geometry",
                            "type": "Point",
                            "encoding": "wkt",
                            "crs": "EPSG:4326",
                        },
                    ),
                    column("mystery", rule={"kind": "choices", "values": ["a", "b"]}),
                ],
            },
            {
                "filename": "equipment.parquet",
                "primary_key": None,
                "columns": [
                    column(
                        "asset_id",
                        rule={
                            "kind": "foreign_key",
                            "filename": "assets.csv",
                            "column": "id",
                        },
                    )
                ],
            },
        ],
    }


@pytest.fixture
def template_storage():
    with patch("pipesets.template.storage_client") as factory:
        yield factory.return_value
