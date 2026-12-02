import base64
import csv
import io
import json
from pathlib import PurePosixPath

import pyarrow as pa
import pyarrow.parquet as pq
from django.conf import settings

from pipesets.geoparquet import geo_metadata
from pipesets.storage import storage_client

MAX_FILES = 20
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_TOTAL_BYTES = 100 * 1024 * 1024
MAX_INPUT_BYTES = 2 * 1024 * 1024
SAMPLE_ROWS = 100


class SampleError(ValueError):
    pass


def parse_csv(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp932")

    reader = csv.reader(
        io.StringIO(text, newline=""), strict=True, quoting=csv.QUOTE_NOTNULL
    )
    names = next(reader, [])
    rows = []
    count = 0
    for row in reader:
        if len(row) != len(names):
            raise SampleError("CSV rows must have the same width as the header.")

        count += 1
        if count <= SAMPLE_ROWS:
            rows.append(row)

    return names, rows, count, None


def serialize_parquet_value(scalar):
    if not scalar.is_valid:
        return None

    if (
        pa.types.is_binary(scalar.type)
        or pa.types.is_large_binary(scalar.type)
        or pa.types.is_fixed_size_binary(scalar.type)
    ):
        return {"encoding": "hex", "value": scalar.as_py().hex()}

    if pa.types.is_struct(scalar.type):
        return {
            field.name: serialize_parquet_value(scalar[field.name])
            for field in scalar.type
        }

    if (
        pa.types.is_list(scalar.type)
        or pa.types.is_large_list(scalar.type)
        or pa.types.is_fixed_size_list(scalar.type)
        or pa.types.is_map(scalar.type)
    ):
        return [serialize_parquet_value(value) for value in scalar.values]

    return scalar.cast(pa.string()).as_py()


def parse_parquet(data):
    parquet = pq.ParquetFile(pa.BufferReader(data))
    schema = parquet.schema_arrow
    geo = geo_metadata(schema)

    rows = []
    for batch in parquet.iter_batches(batch_size=SAMPLE_ROWS):
        for index in range(batch.num_rows):
            rows.append(
                [serialize_parquet_value(column[index]) for column in batch.columns]
            )
            if len(rows) == SAMPLE_ROWS:
                break

        if len(rows) == SAMPLE_ROWS:
            break

    source_schema = {
        "fields": [
            {"name": field.name, "type": str(field.type), "nullable": field.nullable}
            for field in schema
        ],
        "arrow_ipc_base64": base64.b64encode(
            pa.schema([field.with_metadata(None) for field in schema])
            .serialize()
            .to_pybytes()
        ).decode("ascii"),
        "metadata": [
            {
                "key_base64": base64.b64encode(key).decode("ascii"),
                "value_base64": base64.b64encode(value).decode("ascii"),
            }
            for key, value in (schema.metadata or {}).items()
        ],
    }
    if geo is not None:
        source_schema["geo"] = geo

    return schema.names, rows, parquet.metadata.num_rows, source_schema


def load_samples(template):
    client = storage_client()
    pages = client.get_paginator("list_objects_v2").paginate(
        Bucket=settings.STORAGE_BUCKET, Prefix=f"{template.id}/"
    )
    objects = [
        item
        for page in pages
        for item in page.get("Contents", [])
        if not item["Key"].endswith("/")
    ]
    if len(objects) != template.file_count or not 1 <= len(objects) <= MAX_FILES:
        raise SampleError("Stored file count does not match the template.")

    if sum(item["Size"] for item in objects) > MAX_TOTAL_BYTES:
        raise SampleError("Total uploaded size exceeds 100 MiB.")

    samples = []
    total = 0
    for item in sorted(objects, key=lambda item: item["Key"]):
        filename = item["Key"].removeprefix(f"{template.id}/")
        extension = PurePosixPath(filename).suffix.lower()
        if "/" in filename or "\\" in filename or extension not in {".csv", ".parquet"}:
            raise SampleError("Unsupported stored filename.")

        if item["Size"] > MAX_FILE_BYTES:
            raise SampleError(f"File exceeds 20 MiB: {filename}.")

        body = client.get_object(Bucket=settings.STORAGE_BUCKET, Key=item["Key"])[
            "Body"
        ]
        try:
            data = bytearray()
            while chunk := body.read(64 * 1024):
                data.extend(chunk)
                total += len(chunk)
                if len(data) > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
                    raise SampleError(f"Upload size limit exceeded: {filename}.")
        finally:
            body.close()

        try:
            names, rows, count, schema = (
                parse_csv if extension == ".csv" else parse_parquet
            )(bytes(data))
        except Exception as error:
            raise SampleError(f"Cannot parse sample file: {filename}.") from error

        if (
            not names
            or any(not name for name in names)
            or len(set(names)) != len(names)
        ):
            raise SampleError(f"Column names must be nonempty and unique: {filename}.")

        if count == 0:
            raise SampleError(
                f"Sample files must contain at least one row: {filename}."
            )

        samples.append(
            {
                "filename": filename,
                "format": extension[1:],
                "source_row_count": count,
                "source_schema": schema,
                "column_names": names,
                "rows": rows,
            }
        )
        if len(serialize_samples(samples).encode("utf-8")) > MAX_INPUT_BYTES:
            raise SampleError("Serialized sample input exceeds 2 MiB.")

    return samples


def serialize_samples(samples):
    return json.dumps(samples, ensure_ascii=False, separators=(",", ":"))
