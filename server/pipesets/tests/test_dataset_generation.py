import pytest
from django.contrib.gis.geos import GEOSGeometry
from faker import Faker

from pipesets import dataset_generation as generator
from pipesets.models.template_contract import Column


def column(name, value_type, rule, nullable=False):
    return {"name": name, "value_type": value_type, "nullable": nullable, "rule": rule}


@pytest.mark.parametrize(
    "value_type,rule,expected",
    [
        ("string", {"kind": "choices", "values": ["0001"]}, "0001"),
        ("integer", {"kind": "choices", "values": ["12"]}, 12),
        (
            "decimal",
            {"kind": "choices", "values": ["12345678901234567890.123"]},
            "12345678901234567890.123",
        ),
        ("boolean", {"kind": "choices", "values": ["false"]}, False),
        ("date", {"kind": "choices", "values": ["2026-01-01"]}, "2026-01-01"),
        (
            "timestamp",
            {"kind": "choices", "values": ["2026-01-01T12:00:00+09:00"]},
            "2026-01-01T12:00:00+09:00",
        ),
        ("integer", {"kind": "sequence"}, 3),
        ("string", {"kind": "sequence"}, "3"),
    ],
)
def test_values_preserve_the_declared_scalar_type(value_type, rule, expected):
    result = generator.column_value(
        Column.model_validate(column("value", value_type, rule, True)), 3, {}
    )
    assert result == expected
    assert type(result) is type(expected)


@pytest.mark.parametrize("upper", [False, True])
@pytest.mark.parametrize(
    "value_type,rule,bounds",
    [
        ("integer", {"kind": "integer_range", "min": "-2", "max": "5"}, (-2, 5)),
        (
            "decimal",
            {
                "kind": "decimal_range",
                "min": "12345678901234567890.12",
                "max": "12345678901234567890.14",
                "scale": 2,
            },
            ("12345678901234567890.12", "12345678901234567890.14"),
        ),
        (
            "date",
            {"kind": "date_range", "min": "2026-01-01", "max": "2026-01-03"},
            ("2026-01-01", "2026-01-03"),
        ),
        (
            "timestamp",
            {
                "kind": "timestamp_range",
                "min": "2026-01-01T00:00:00.1+09:00",
                "max": "2026-01-01T00:00:02.9+09:00",
                "timezone": "Asia/Tokyo",
            },
            ("2026-01-01T00:00:01+09:00", "2026-01-01T00:00:02+09:00"),
        ),
        (
            "timestamp",
            {
                "kind": "timestamp_range",
                "min": "2026-01-01T00:00:00",
                "max": "2026-01-01T00:00:02",
                "timezone": None,
            },
            ("2026-01-01T00:00:00", "2026-01-01T00:00:02"),
        ),
    ],
)
def test_ranges_include_both_representable_bounds(
    monkeypatch, upper, value_type, rule, bounds
):
    monkeypatch.setattr(
        generator.random, "randint", lambda lower, higher: higher if upper else lower
    )
    assert (
        generator.column_value(
            Column.model_validate(column("value", value_type, rule)), 1, {}
        )
        == bounds[int(upper)]
    )


@pytest.mark.parametrize("bit", [0, 1])
def test_boolean_values_use_both_random_outcomes(monkeypatch, bit):
    monkeypatch.setattr(generator.random, "getrandbits", lambda _: bit)
    assert generator.column_value(
        Column.model_validate(column("value", "boolean", {"kind": "boolean"})), 1, {}
    ) is bool(bit)


@pytest.mark.parametrize("locale", ["ja_JP", "en_US"])
@pytest.mark.parametrize(
    "provider", ["text", "name", "address", "company", "email", "phone"]
)
def test_faker_values_are_generated_for_each_supported_provider_and_locale(
    provider, locale
):
    value = generator.column_value(
        Column.model_validate(
            column(
                "value",
                "string",
                {"kind": "faker", "provider": provider, "locale": locale},
            )
        ),
        1,
        {locale: Faker(locale)},
    )
    assert isinstance(value, str) and value


@pytest.mark.parametrize(
    "value_type,value",
    [
        ("integer", "1.2"),
        ("decimal", "NaN"),
        ("boolean", "unknown"),
        ("date", "invalid"),
        ("timestamp", "invalid"),
    ],
)
def test_unusable_choices_are_rejected(value_type, value):
    with pytest.raises(ValueError):
        generator.column_value(
            Column.model_validate(
                column("value", value_type, {"kind": "choices", "values": [value]})
            ),
            1,
            {},
        )


def test_timestamp_range_without_a_whole_second_is_rejected():
    definition = column(
        "value",
        "timestamp",
        {
            "kind": "timestamp_range",
            "min": "2026-01-01T00:00:00.1",
            "max": "2026-01-01T00:00:00.9",
            "timezone": None,
        },
    )

    with pytest.raises(ValueError, match="No whole-second timestamp"):
        generator.column_value(Column.model_validate(definition), 1, {})


@pytest.fixture
def road():
    return GEOSGeometry(
        "SRID=4326;LINESTRING(139.7 35.6,139.7 35.6,139.7 35.61,139.72 35.61)"
    )


@pytest.mark.parametrize("fraction", [0.25, 0.75, 0.999999])
def test_points_are_placed_at_the_selected_distance_along_the_road(
    monkeypatch, road, fraction
):
    monkeypatch.setattr(generator.random, "random", lambda: fraction)

    point = generator.road_geometry(road, "Point")

    assert point.srid == 4326
    assert road.distance(point) < 1e-12
    metric_road = road.transform(32654, clone=True)
    metric_point = point.transform(32654, clone=True)
    assert metric_road.project_normalized(metric_point) == pytest.approx(
        fraction, abs=1e-5
    )


def test_zero_selected_distance_returns_the_start_despite_zero_length_segments(
    monkeypatch, road
):
    monkeypatch.setattr(generator.random, "random", lambda: 0)

    point = generator.road_geometry(road, "Point")

    assert point.srid == 4326
    assert point.coords == road.coords[0]
