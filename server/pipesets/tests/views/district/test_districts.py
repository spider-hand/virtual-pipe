import duckdb
import pytest


@pytest.fixture
def district_catalog(tmp_path, monkeypatch):
    catalog = tmp_path / "districts.duckdb"
    monkeypatch.setattr("pipesets.district_catalog.CATALOG", catalog)

    with duckdb.connect(str(catalog)) as connection:
        connection.execute(
            """
            CREATE TABLE districts AS
            SELECT code, municipality, ward, label, city_en, label_en, bounds
            FROM (VALUES
                ('13206', '府中市', NULL, '東京都 府中市', 'Fuchushi',
                    'Tokyo Fuchushi', [139.4, 35.6, 139.6, 35.7]),
                ('34208', '府中市', NULL, '広島県 府中市', NULL,
                    NULL, [133.1, 34.5, 133.4, 34.8]),
                ('14104', '横浜市', '中区', '神奈川県 横浜市 中区', 'Yokohamashi, Nakaku',
                    'Kanagawa Yokohamashi, Nakaku', [139.5, 35.4, 139.7, 35.5]),
                ('01234', '中区町', NULL, '北海道 中区町', 'Nakakucho',
                    'Hokkaido Nakakucho', [141.0, 43.0, 142.0, 44.0]),
                ('01235', '横浜白町', NULL, '北海道 横浜白町', 'Yokohamashirocho',
                    'Hokkaido Yokohamashirocho', [141.0, 43.0, 142.0, 44.0])
            ) AS entries(code, municipality, ward, label, city_en, label_en, bounds)
            """
        )

    return catalog


@pytest.mark.parametrize(
    ("query", "codes"),
    [
        pytest.param(
            "府中市", ["34208", "13206"], id="equal-city-names-use-code-order"
        ),
        pytest.param("中区", ["14104", "01234"], id="exact-ward-precedes-prefix"),
        pytest.param("横浜", ["01235", "14104"], id="city-prefix-matches-are-ranked"),
        pytest.param(
            "神奈川県 横浜市", ["14104"], id="prefecture-and-city-narrow-results"
        ),
        pytest.param("浜市", ["14104"], id="city-substring-is-found"),
    ],
)
def test_search_returns_ranked_districts_with_bounds(
    client, district_catalog, query, codes
):
    # Fetch the district suggestions from the prepared district catalog.
    response = client.get("/api/districts/", {"q": query})

    # Verify: Results follow the expected ranking and include names and map bounds.
    assert response.status_code == 200
    results = response.json()
    assert [district["code"] for district in results] == codes
    if results[0]["code"] == "14104":
        assert results[0] == {
            "code": "14104",
            "label": "神奈川県 横浜市 中区",
            "label_en": "Kanagawa Yokohamashi, Nakaku",
            "bounds": [139.5, 35.4, 139.7, 35.5],
        }


@pytest.mark.parametrize(
    ("query", "codes"),
    [
        pytest.param(
            "YOKOHAMA", ["01235", "14104"], id="uppercase-query-is-normalized"
        ),
        pytest.param(
            "Ｙｏｋｏｈａｍａ shi, Naka-ku",
            ["14104"],
            id="fullwidth-and-punctuation-are-normalized",
        ),
        pytest.param("Naka-ku", ["14104", "01234"], id="exact-ward-precedes-prefix"),
        pytest.param(
            "Yokohamashi", ["14104", "01235"], id="exact-city-precedes-prefix"
        ),
        pytest.param(
            "ohamashi", ["01235", "14104"], id="substring-matches-use-code-order"
        ),
    ],
)
def test_search_returns_ranked_districts_for_romanized_names(
    client, district_catalog, query, codes
):
    # Fetch the district suggestions from the prepared district catalog.
    response = client.get("/api/districts/", {"q": query})

    # Verify: Normalized romanized names return the expected ranking and English labels.
    assert response.status_code == 200
    results = response.json()
    assert [district["code"] for district in results] == codes
    assert (
        next(result for result in results if result["code"] == "14104")["label_en"]
        == "Kanagawa Yokohamashi, Nakaku"
    )


def test_search_returns_japanese_names_for_districts_without_romanization(
    client, district_catalog
):
    # Fetch the district suggestions from the prepared district catalog.
    response = client.get("/api/districts/", {"q": "広島県 府中市"})

    # Verify: The matching district retains its Japanese name and has no English label.
    assert response.status_code == 200
    [district] = response.json()
    assert district["label"] == "広島県 府中市"
    assert district["label_en"] is None


@pytest.mark.parametrize(
    "query",
    [
        pytest.param("", id="empty-query-returns-no-results"),
        pytest.param("   ", id="whitespace-query-returns-no-results"),
        pytest.param("該当なし", id="unmatched-query-returns-no-results"),
        pytest.param("%", id="sql-wildcard-is-literal"),
        pytest.param(",-", id="punctuation-only-query-returns-no-results"),
    ],
)
def test_search_returns_empty_results_for_blank_or_unmatched_text(
    client, district_catalog, query
):
    # Fetch the district suggestions from the prepared district catalog.
    response = client.get("/api/districts/", {"q": query})

    # Verify: The request succeeds with no suggestions.
    assert response.status_code == 200
    assert response.json() == []


def test_search_limits_suggestions_to_ten(client, district_catalog):
    # Add twelve districts with the same searchable name.
    with duckdb.connect(str(district_catalog)) as connection:
        connection.execute(
            """
            INSERT INTO districts
            SELECT lpad(i::VARCHAR, 5, '0'), '試験町', NULL, '試験県 試験町',
                NULL, NULL, [130, 31, 131, 32]
            FROM range(12) AS rows(i)
            """
        )

    # Fetch the district suggestions from the prepared district catalog.
    response = client.get("/api/districts/", {"q": "試験町"})

    # Verify: Only the first ten suggestions in code order are returned.
    assert response.status_code == 200
    assert [district["code"] for district in response.json()] == [
        f"{i:05d}" for i in range(10)
    ]


def test_search_reports_unavailable_when_catalog_is_missing(
    client, monkeypatch, tmp_path
):
    # Point district lookup at a missing catalog.
    monkeypatch.setattr(
        "pipesets.district_catalog.CATALOG", tmp_path / "missing.duckdb"
    )

    # Search districts while the catalog is missing.
    response = client.get("/api/districts/", {"q": "府中市"})

    # Verify: District search returns 503 while the health endpoint remains available.
    assert response.status_code == 503

    # Check that the health endpoint still responds without the catalog.
    response = client.get("/api/health/")

    assert response.status_code == 200
