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
        ("府中市", ["34208", "13206"]),
        ("中区", ["14104", "01234"]),
        ("横浜", ["01235", "14104"]),
        ("神奈川県 横浜市", ["14104"]),
        ("浜市", ["14104"]),
    ],
)
def test_search_returns_ranked_districts_with_bounds(
    client, district_catalog, query, codes
):
    response = client.get("/api/districts/", {"q": query})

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
        ("YOKOHAMA", ["01235", "14104"]),
        ("Ｙｏｋｏｈａｍａ shi, Naka-ku", ["14104"]),
        ("Naka-ku", ["14104", "01234"]),
        ("Yokohamashi", ["14104", "01235"]),
        ("ohamashi", ["01235", "14104"]),
    ],
)
def test_search_returns_ranked_districts_for_romanized_names(
    client, district_catalog, query, codes
):
    response = client.get("/api/districts/", {"q": query})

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
    response = client.get("/api/districts/", {"q": "広島県 府中市"})

    assert response.status_code == 200
    [district] = response.json()
    assert district["label"] == "広島県 府中市"
    assert district["label_en"] is None


@pytest.mark.parametrize("query", ["", "   ", "該当なし", "%", ",-"])
def test_search_returns_empty_results_for_blank_or_unmatched_text(
    client, district_catalog, query
):
    response = client.get("/api/districts/", {"q": query})

    assert response.status_code == 200
    assert response.json() == []


def test_search_limits_suggestions_to_ten(client, district_catalog):
    with duckdb.connect(str(district_catalog)) as connection:
        connection.execute(
            """
            INSERT INTO districts
            SELECT lpad(i::VARCHAR, 5, '0'), '試験町', NULL, '試験県 試験町',
                NULL, NULL, [130, 31, 131, 32]
            FROM range(12) AS rows(i)
            """
        )

    response = client.get("/api/districts/", {"q": "試験町"})

    assert response.status_code == 200
    assert [district["code"] for district in response.json()] == [
        f"{i:05d}" for i in range(10)
    ]


def test_search_reports_unavailable_when_catalog_is_missing(
    client, monkeypatch, tmp_path
):
    monkeypatch.setattr(
        "pipesets.district_catalog.CATALOG", tmp_path / "missing.duckdb"
    )

    assert client.get("/api/districts/", {"q": "府中市"}).status_code == 503
    assert client.get("/api/health/").status_code == 200
