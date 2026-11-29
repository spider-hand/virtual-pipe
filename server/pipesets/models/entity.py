from django.contrib.gis.db import models
from django.core.exceptions import ValidationError


class Entity(models.Model):
    geometry = models.GeometryField(srid=4326, null=True, blank=True)
    attributes = models.JSONField(default=dict, blank=True)
    file = models.CharField(max_length=255)
    generation = models.ForeignKey("Generation", on_delete=models.CASCADE)

    def clean(self):
        super().clean()

        if not isinstance(self.attributes, dict) or any(
            not isinstance(key, str)
            or not isinstance(value, (str, int, float, bool, type(None)))
            for key, value in self.attributes.items()
        ):
            raise ValidationError(
                {
                    "attributes": "Attributes must be a flat JSON object of scalar values or null."
                }
            )

    class Meta:
        indexes = [
            models.Index(
                fields=["generation", "file"], name="entity_generation_file_idx"
            )
        ]
