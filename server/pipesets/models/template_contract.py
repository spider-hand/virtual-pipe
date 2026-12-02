from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field


class ContractError(ValueError):
    pass


def timestamp_value(value, zone):
    parsed = datetime.fromisoformat(value)
    if (zone is None) != (parsed.tzinfo is None):
        raise ContractError("Timestamp timezone settings do not match the bounds.")

    if zone is not None:
        if zone.startswith(("+", "-")):
            expected = datetime.fromisoformat("2000-01-01T00:00:00" + zone).utcoffset()
        else:
            expected = parsed.astimezone(ZoneInfo(zone)).utcoffset()

        if parsed.utcoffset() != expected:
            raise ContractError("Timestamp offset does not match its timezone.")

    return parsed


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Choices(Contract):
    kind: Literal["choices"]
    values: list[str]


class IntegerRange(Contract):
    kind: Literal["integer_range"]
    min: str
    max: str


class DecimalRange(Contract):
    kind: Literal["decimal_range"]
    min: str
    max: str
    scale: int


class DateRange(Contract):
    kind: Literal["date_range"]
    min: str
    max: str


class TimestampRange(Contract):
    kind: Literal["timestamp_range"]
    min: str
    max: str
    timezone: str | None


class Sequence(Contract):
    kind: Literal["sequence"]


class Faker(Contract):
    kind: Literal["faker"]
    provider: Literal["text", "name", "address", "company", "email", "phone"]
    locale: Literal["ja_JP", "en_US"]


class ForeignKey(Contract):
    kind: Literal["foreign_key"]
    filename: str
    column: str
    row_offset: int = Field(default_factory=lambda: 0, ge=0)


class BooleanRule(Contract):
    kind: Literal["boolean"]


class UUIDRule(Contract):
    kind: Literal["uuid"]


class GeometryRule(Contract):
    kind: Literal["geometry"]
    type: Literal["Point", "LineString", "MultiLineString", "Polygon"] | None
    encoding: Literal["wkt", "ewkt", "wkb", "hex_wkb", "geojson"] | None
    crs: str


class Column(Contract):
    name: str
    value_type: Literal[
        "string",
        "integer",
        "decimal",
        "boolean",
        "date",
        "timestamp",
        "geometry",
        "unknown",
        "null",
        "empty",
    ]
    nullable: bool
    rule: (
        Choices
        | IntegerRange
        | DecimalRange
        | DateRange
        | TimestampRange
        | Sequence
        | Faker
        | ForeignKey
        | BooleanRule
        | UUIDRule
        | GeometryRule
        | None
    )


class FileMetadata(Contract):
    geo: str | None = Field(
        description="GeoParquet metadata as a JSON string, without bbox."
    )


class InferredFile(Contract):
    filename: str
    columns: list[Column]
    primary_key: str | None
    metadata: FileMetadata | None = None


class Inference(Contract):
    files: list[InferredFile]


def validate_inference(inference, samples):
    if [f.filename for f in inference.files] != [s["filename"] for s in samples]:
        raise ContractError(
            "Analysis filenames must match the supplied files in order."
        )

    files = {f.filename: f for f in inference.files}
    dependencies = {name: set() for name in files}
    allowed = {
        "choices": {"string", "integer", "decimal", "boolean", "date", "timestamp"},
        "integer_range": {"integer"},
        "decimal_range": {"decimal"},
        "date_range": {"date"},
        "timestamp_range": {"timestamp"},
        "sequence": {"integer", "string"},
        "uuid": {"string"},
        "faker": {"string"},
        "boolean": {"boolean"},
        "geometry": {"geometry"},
    }

    for file, sample in zip(inference.files, samples, strict=True):
        columns = {c.name: c for c in file.columns}
        if [c.name for c in file.columns] != sample["column_names"]:
            raise ContractError(f"Column names or order do not match: {file.filename}.")

        geometry_columns = [c.name for c in file.columns if c.value_type == "geometry"]
        if len(geometry_columns) > 1:
            raise ContractError(
                f"Multiple geometry columns are unsupported for {file.filename}: "
                f"{', '.join(geometry_columns)}."
            )

        foreign_key_columns = [
            c.name for c in file.columns if isinstance(c.rule, ForeignKey)
        ]
        if file.primary_key is not None:
            key = columns.get(file.primary_key)
            if (
                key is None
                or key.value_type not in {"string", "integer"}
                or key.nullable is True
            ):
                raise ContractError(f"Invalid primary key: {file.filename}.")

        reference_offsets = {}
        reference_samples = {}

        for column in file.columns:
            location = f"{file.filename}: {column.name}"
            if column.value_type == "unknown":
                raise ContractError(f"Unresolved value_type for {location}.")

            rule = column.rule
            if column.value_type in {"null", "empty"}:
                if not column.nullable or rule is not None:
                    raise ContractError(
                        f"{column.value_type.title()} columns require nullable=true and rule=null for {location}."
                    )

                if "rows" in sample:
                    position = sample["column_names"].index(column.name)
                    values = [row[position] for row in sample["rows"]]
                    valid = (
                        all(value is None for value in values)
                        if column.value_type == "null"
                        else all(value in (None, "") for value in values)
                        and "" in values
                    )
                    if not valid:
                        raise ContractError(
                            f"{column.value_type.title()} columns do not match sampled values for {location}."
                        )

                continue

            if rule is None:
                raise ContractError(f"Unresolved rule for {location}.")

            if column.value_type == "geometry" and rule.kind != "geometry":
                raise ContractError(f"Geometry rule required for {location}.")

            if rule.kind == "geometry":
                for setting in ("type", "encoding", "crs"):
                    value = getattr(rule, setting)
                    if value is None or not value.strip():
                        raise ContractError(
                            f"Unresolved rule.{setting} for {location}."
                        )

            if rule.kind == "foreign_key":
                target_file = files.get(rule.filename)
                target = (
                    next(
                        (c for c in target_file.columns if c.name == rule.column), None
                    )
                    if target_file
                    else None
                )
                if (
                    target is None
                    or target_file.primary_key != rule.column
                    or target.value_type != column.value_type
                    or column.value_type not in {"string", "integer"}
                ):
                    raise ContractError(
                        "Foreign keys must reference a compatible primary key."
                    )

                dependencies[file.filename].add(rule.filename)

                offsets = reference_offsets.setdefault(rule.filename, [])
                if rule.row_offset not in offsets:
                    if rule.row_offset != len(offsets):
                        raise ContractError(
                            f"Foreign key row_offset must start at zero and be consecutive for {location}."
                        )

                    offsets.append(rule.row_offset)

                if "rows" in sample:
                    position = sample["column_names"].index(column.name)
                    values = [
                        None if row[position] in (None, "") else row[position]
                        for row in sample["rows"]
                    ]
                    groups = reference_samples.setdefault(rule.filename, [])
                    if values not in groups:
                        groups.append(values)

                    if rule.row_offset != groups.index(values):
                        raise ContractError(
                            f"Foreign key row_offset does not match sampled records for {location}."
                        )

                continue

            if column.value_type not in allowed[rule.kind]:
                raise ContractError(f"Incompatible rule for column: {column.name}.")

            if rule.kind == "choices" and not rule.values:
                raise ContractError("Choices must not be empty.")

            if rule.kind in {"integer_range", "decimal_range"}:
                lower, upper = Decimal(rule.min), Decimal(rule.max)
                if not lower.is_finite() or not upper.is_finite() or lower > upper:
                    raise ContractError("Invalid numeric range.")

                if rule.kind == "integer_range" and any(
                    v != v.to_integral_value() for v in (lower, upper)
                ):
                    raise ContractError("Integer bounds must be integers.")

                if rule.kind == "decimal_range" and (
                    rule.scale < 0
                    or any(-v.as_tuple().exponent > rule.scale for v in (lower, upper))
                ):
                    raise ContractError("Decimal bounds exceed the declared scale.")

            if rule.kind == "date_range" and date.fromisoformat(
                rule.min
            ) > date.fromisoformat(rule.max):
                raise ContractError("Invalid date range.")

            if rule.kind == "timestamp_range":
                lower = timestamp_value(rule.min, rule.timezone)
                upper = timestamp_value(rule.max, rule.timezone)
                if lower > upper:
                    raise ContractError("Invalid timestamp range.")

        if not geometry_columns and not foreign_key_columns:
            raise ContractError(
                f"A geometry column or foreign key column is required for {file.filename}."
            )

    pending = set(dependencies)
    while pending:
        ready = {name for name in pending if not dependencies[name] & pending}
        if not ready:
            raise ContractError("Cyclic foreign key dependencies are unsupported.")

        pending -= ready
