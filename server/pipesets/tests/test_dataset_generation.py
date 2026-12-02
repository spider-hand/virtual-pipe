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
        pytest.param("null", None, None, id="null-type-generates-null"),
        pytest.param("empty", None, "", id="empty-type-generates-empty-text"),
        pytest.param(
            "string",
            {"kind": "choices", "values": [""]},
            "",
            id="empty-choice-stays-empty",
        ),
        pytest.param(
            "string",
            {"kind": "choices", "values": ["0001"]},
            "0001",
            id="string-keeps-leading-zeros",
        ),
        pytest.param(
            "integer",
            {"kind": "choices", "values": ["12"]},
            12,
            id="integer-choice-becomes-integer",
        ),
        pytest.param(
            "decimal",
            {"kind": "choices", "values": ["12345678901234567890.123"]},
            "12345678901234567890.123",
            id="decimal-choice-keeps-precision",
        ),
        pytest.param(
            "boolean",
            {"kind": "choices", "values": ["false"]},
            False,
            id="boolean-choice-becomes-false",
        ),
        pytest.param(
            "date",
            {"kind": "choices", "values": ["2026-01-01"]},
            "2026-01-01",
            id="date-choice-keeps-iso-text",
        ),
        pytest.param(
            "timestamp",
            {"kind": "choices", "values": ["2026-01-01T12:00:00+09:00"]},
            "2026-01-01T12:00:00+09:00",
            id="timestamp-choice-keeps-offset",
        ),
        pytest.param(
            "integer", {"kind": "sequence"}, 3, id="integer-sequence-is-numeric"
        ),
        pytest.param("string", {"kind": "sequence"}, "3", id="string-sequence-is-text"),
    ],
)
def test_values_preserve_the_declared_scalar_type(value_type, rule, expected):
    # Generate a value from the selected scalar type and rule at sequence position three.
    result = generator.column_value(
        Column.model_validate(column("value", value_type, rule, True)), 3, {}
    )

    # Verify: The generated value has the expected content and exact scalar type.
    assert result == expected
    assert type(result) is type(expected)


@pytest.mark.parametrize(
    "upper",
    [
        pytest.param(False, id="lower-bound-is-included"),
        pytest.param(True, id="upper-bound-is-included"),
    ],
)
@pytest.mark.parametrize(
    "value_type,rule,bounds",
    [
        pytest.param(
            "integer",
            {"kind": "integer_range", "min": "-2", "max": "5"},
            (-2, 5),
            id="integer-bounds-are-inclusive",
        ),
        pytest.param(
            "decimal",
            {
                "kind": "decimal_range",
                "min": "12345678901234567890.12",
                "max": "12345678901234567890.14",
                "scale": 2,
            },
            ("12345678901234567890.12", "12345678901234567890.14"),
            id="decimal-bounds-keep-precision",
        ),
        pytest.param(
            "date",
            {"kind": "date_range", "min": "2026-01-01", "max": "2026-01-03"},
            ("2026-01-01", "2026-01-03"),
            id="date-bounds-are-inclusive",
        ),
        pytest.param(
            "timestamp",
            {
                "kind": "timestamp_range",
                "min": "2026-01-01T00:00:00.1+09:00",
                "max": "2026-01-01T00:00:02.9+09:00",
                "timezone": "Asia/Tokyo",
            },
            ("2026-01-01T00:00:01+09:00", "2026-01-01T00:00:02+09:00"),
            id="zoned-timestamps-use-whole-seconds",
        ),
        pytest.param(
            "timestamp",
            {
                "kind": "timestamp_range",
                "min": "2026-01-01T00:00:00",
                "max": "2026-01-01T00:00:02",
                "timezone": None,
            },
            ("2026-01-01T00:00:00", "2026-01-01T00:00:02"),
            id="naive-timestamps-use-whole-seconds",
        ),
    ],
)
def test_ranges_include_both_representable_bounds(
    monkeypatch, upper, value_type, rule, bounds
):
    # Force random selection to the requested end of the range.
    monkeypatch.setattr(
        generator.random, "randint", lambda lower, higher: higher if upper else lower
    )

    # Generate a value using the selected column rule.
    value = generator.column_value(
        Column.model_validate(column("value", value_type, rule)), 1, {}
    )

    # Verify: The generated value equals the selected representable endpoint.
    assert value == bounds[int(upper)]


@pytest.mark.parametrize(
    "bit",
    [
        pytest.param(0, id="zero-bit-produces-false"),
        pytest.param(1, id="one-bit-produces-true"),
    ],
)
def test_boolean_values_use_both_random_outcomes(monkeypatch, bit):
    # Force the selected random bit for a boolean column.
    monkeypatch.setattr(generator.random, "getrandbits", lambda _: bit)

    # Generate a value using the selected column rule.
    value = generator.column_value(
        Column.model_validate(column("value", "boolean", {"kind": "boolean"})), 1, {}
    )

    # Verify: The generated boolean matches the selected random bit.
    assert value is bool(bit)


@pytest.mark.parametrize(
    "locale",
    [
        pytest.param("ja_JP", id="japanese-locale-is-supported"),
        pytest.param("en_US", id="english-locale-is-supported"),
    ],
)
@pytest.mark.parametrize(
    "provider",
    [
        pytest.param("text", id="text-provider-is-supported"),
        pytest.param("name", id="name-provider-is-supported"),
        pytest.param("address", id="address-provider-is-supported"),
        pytest.param("company", id="company-provider-is-supported"),
        pytest.param("email", id="email-provider-is-supported"),
        pytest.param("phone", id="phone-provider-is-supported"),
    ],
)
def test_faker_values_are_generated_for_each_supported_provider_and_locale(
    provider, locale
):
    # Generate text using the selected Faker provider and locale.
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

    # Verify: The selected provider and locale produce nonempty text.
    assert isinstance(value, str) and value


@pytest.mark.parametrize(
    "value_type,value",
    [
        pytest.param("integer", "1.2", id="fractional-integer-is-rejected"),
        pytest.param("decimal", "NaN", id="nonfinite-decimal-is-rejected"),
        pytest.param("boolean", "unknown", id="unknown-boolean-is-rejected"),
        pytest.param("date", "invalid", id="invalid-date-is-rejected"),
        pytest.param("timestamp", "invalid", id="invalid-timestamp-is-rejected"),
    ],
)
def test_unusable_choices_are_rejected(value_type, value):
    # Verify: Generating a value from the unusable choice raises ValueError.
    with pytest.raises(ValueError):
        generator.column_value(
            Column.model_validate(
                column("value", value_type, {"kind": "choices", "values": [value]})
            ),
            1,
            {},
        )


def test_timestamp_range_without_a_whole_second_is_rejected():
    # Define a timestamp interval that contains no whole second.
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

    # Verify: Generation raises ValueError because the interval contains no whole second.
    with pytest.raises(ValueError, match="No whole-second timestamp"):
        generator.column_value(Column.model_validate(definition), 1, {})


@pytest.fixture
def road():
    return GEOSGeometry(
        "SRID=4326;LINESTRING(139.7 35.6,139.7 35.6,139.7 35.61,139.72 35.61)"
    )


@pytest.mark.parametrize(
    "fraction",
    [
        pytest.param(0.25, id="first-segment-is-interpolated"),
        pytest.param(0.75, id="later-segment-is-interpolated"),
        pytest.param(0.999999, id="near-endpoint-stays-on-road"),
    ],
)
def test_points_are_placed_at_the_selected_distance_along_the_road(
    monkeypatch, road, fraction
):
    # Select a distance along a road that includes a zero-length segment.
    monkeypatch.setattr(generator.random, "random", lambda: fraction)

    # Place a point at the selected distance along the road.
    point = generator.road_geometry(road, "Point")

    # Verify: The point remains on the road in EPSG:4326 at the selected proportional distance.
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
    # Select the start of a road whose first segment has zero length.
    monkeypatch.setattr(generator.random, "random", lambda: 0)

    # Place a point at the selected distance along the road.
    point = generator.road_geometry(road, "Point")

    # Verify: The point equals the road start and retains EPSG:4326.
    assert point.srid == 4326
    assert point.coords == road.coords[0]
