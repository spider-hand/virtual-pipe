import json


def geo_metadata(schema):
    raw = (schema.metadata or {}).get(b"geo")
    if raw is None:
        return None

    try:
        geo = json.loads(raw)
        if (
            not isinstance(geo, dict)
            or not isinstance(geo.get("version"), str)
            or not isinstance(geo.get("columns"), dict)
            or not isinstance(geo.get("primary_column"), str)
            or geo["primary_column"] not in geo["columns"]
        ):
            raise ValueError("Invalid GeoParquet file metadata.")

        for name, column in geo["columns"].items():
            if (
                name not in schema.names
                or not isinstance(column, dict)
                or not isinstance(column.get("encoding"), str)
                or not isinstance(column.get("geometry_types"), list)
            ):
                raise ValueError("Invalid GeoParquet column metadata.")

        return geo
    except (TypeError, ValueError) as error:
        raise ValueError(f"Invalid GeoParquet metadata: {error}") from error


def encode_geo_metadata(geo):
    return json.dumps(geo, ensure_ascii=False, allow_nan=False).encode("utf-8")
