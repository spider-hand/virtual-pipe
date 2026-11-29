import uuid

from django.core.validators import RegexValidator
from django.db import models


class Generation(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued"
        GENERATING = "generating"
        SUCCEEDED = "succeeded"
        FAILED = "failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.QUEUED
    )
    failure_reason = models.TextField(blank=True)
    template = models.ForeignKey("Template", on_delete=models.CASCADE)
    district_id = models.CharField(
        max_length=5,
        blank=True,
        default="",
        validators=[RegexValidator(r"\A[0-9]{5}\Z")],
    )
    prefecture_id = models.CharField(
        max_length=2,
        blank=True,
        default="",
        validators=[RegexValidator(r"\A[0-9]{2}\Z")],
    )
