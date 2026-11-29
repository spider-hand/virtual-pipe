import uuid

from django.core.validators import RegexValidator
from django.db import models


class Generation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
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
