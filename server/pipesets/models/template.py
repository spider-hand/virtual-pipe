import uuid

from django.db import models


class Template(models.Model):
    class Status(models.TextChoices):
        UPLOADING = "uploading"
        QUEUED = "queued"
        ANALYZING = "analyzing"
        SUCCEEDED = "succeeded"
        FAILED = "failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.UPLOADING
    )
    file_count = models.PositiveIntegerField()
    failure_reason = models.TextField(blank=True)
    definition = models.JSONField(null=True, blank=True)
    analysis_metadata = models.JSONField(default=dict, blank=True)
