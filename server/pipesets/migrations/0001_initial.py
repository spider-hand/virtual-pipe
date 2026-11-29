import uuid
from pathlib import Path

import django.contrib.gis.db.models.fields
import django.core.validators
import django.db.models.deletion
from django.db import migrations, models

import pipesets.models.generation

# Keep this SQL fixed so the initial migration remains reproducible.
entity_mvt_sql = Path(__file__).resolve().parents[1] / "functions" / "entity_mvt.sql"


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Template",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("name", models.CharField(max_length=255)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("uploading", "Uploading"),
                            ("queued", "Queued"),
                            ("analyzing", "Analyzing"),
                            ("succeeded", "Succeeded"),
                            ("failed", "Failed"),
                        ],
                        default="uploading",
                        max_length=16,
                    ),
                ),
                ("file_count", models.PositiveIntegerField()),
                ("definition", models.JSONField(null=True, blank=True)),
                ("analysis_metadata", models.JSONField(default=dict, blank=True)),
                ("failure_reason", models.TextField(blank=True)),
            ],
        ),
        migrations.CreateModel(
            name="RoadDataSetup",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("region", models.CharField(max_length=8)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("queued", "Queued"),
                            ("downloading", "Downloading"),
                            ("importing", "Importing"),
                            ("succeeded", "Succeeded"),
                            ("failed", "Failed"),
                        ],
                        default="queued",
                        max_length=11,
                    ),
                ),
                (
                    "failure",
                    models.CharField(
                        choices=[
                            ("queue", "Queue"),
                            ("download", "Download"),
                            ("import", "Import"),
                        ],
                        max_length=8,
                        null=True,
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        models.Value(1),
                        condition=models.Q(
                            ("status__in", ["queued", "downloading", "importing"])
                        ),
                        name="only_one_active_road_data_setup",
                    )
                ],
            },
        ),
        migrations.RunSQL(
            "CREATE EXTENSION IF NOT EXISTS postgis;", migrations.RunSQL.noop
        ),
        migrations.CreateModel(
            name="Generation",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                (
                    "name",
                    models.CharField(
                        max_length=100,
                        validators=[
                            pipesets.models.generation.validate_generation_name
                        ],
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("queued", "Queued"),
                            ("generating", "Generating"),
                            ("succeeded", "Succeeded"),
                            ("failed", "Failed"),
                        ],
                        default="queued",
                        max_length=16,
                    ),
                ),
                ("failure_reason", models.TextField(blank=True)),
                (
                    "district_id",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=5,
                        validators=[
                            django.core.validators.RegexValidator(r"\A[0-9]{5}\Z")
                        ],
                    ),
                ),
                (
                    "prefecture_id",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=2,
                        validators=[
                            django.core.validators.RegexValidator(r"\A[0-9]{2}\Z")
                        ],
                    ),
                ),
                (
                    "template",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        to="pipesets.template",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="Entity",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "geometry",
                    django.contrib.gis.db.models.fields.GeometryField(
                        blank=True, null=True, srid=4326
                    ),
                ),
                ("attributes", models.JSONField(blank=True, default=dict)),
                ("file", models.CharField(max_length=255)),
                (
                    "generation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        to="pipesets.generation",
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=["generation", "file"], name="entity_generation_file_idx"
                    )
                ],
            },
        ),
        migrations.RunSQL(
            sql=entity_mvt_sql.read_text(encoding="utf-8"),
            reverse_sql="DROP FUNCTION public.entity_mvt(integer, integer, integer, json);",
        ),
    ]
