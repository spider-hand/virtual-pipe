import re
import unicodedata
import uuid

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models


def validate_generation_name(value):
    if (
        not value.strip()
        or len(value.encode("utf-8")) > 240
        or any(
            character in '<>:"/\\|?*' or unicodedata.category(character) == "Cc"
            for character in value
        )
        or value.endswith(".")
        or re.fullmatch(
            r"CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]",
            value.split(".")[0].rstrip(),
            re.IGNORECASE,
        )
    ):
        raise ValidationError(
            "Enter a name that can be used as a ZIP filename (at most 240 UTF-8 bytes)."
        )


class Generation(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued"
        GENERATING = "generating"
        SUCCEEDED = "succeeded"
        FAILED = "failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, validators=[validate_generation_name])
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
