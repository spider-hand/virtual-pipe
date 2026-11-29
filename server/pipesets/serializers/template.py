from pathlib import PurePosixPath

from rest_framework import serializers

from pipesets.models.template import Template
from pipesets.serializers.pipeset import TextField


class TemplateCreateSerializer(serializers.Serializer):
    name = TextField(max_length=255)
    filenames = serializers.ListField(
        child=TextField(max_length=255, trim_whitespace=False),
        min_length=1,
        max_length=20,
    )

    def validate_filenames(self, filenames):
        for filename in filenames:
            if (
                "/" in filename
                or "\\" in filename
                or any(ord(c) < 32 or ord(c) == 127 for c in filename)
                or PurePosixPath(filename).suffix.lower() not in {".csv", ".parquet"}
            ):
                raise serializers.ValidationError(
                    "Use CSV or Parquet filenames without paths or control characters."
                )

        if len(set(filenames)) != len(filenames):
            raise serializers.ValidationError("Filenames must be unique.")

        return filenames


class TemplateUploadSerializer(serializers.Serializer):
    filename = serializers.CharField()
    url = serializers.URLField()


class TemplateCreatedSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    status = serializers.ChoiceField(choices=Template.Status.choices)
    file_count = serializers.IntegerField()
    expires_in = serializers.IntegerField(help_text="Upload URL lifetime in seconds.")
    uploads = TemplateUploadSerializer(many=True)


class TemplateStatusSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.ChoiceField(choices=Template.Status.choices)
    failure_reason = serializers.CharField(required=False)


class TemplateListQuerySerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Template.Status.choices, required=False)


class TemplateSerializer(TemplateStatusSerializer):
    name = serializers.CharField()
    file_count = serializers.IntegerField()
    definition = serializers.JSONField(allow_null=True)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not data.get("failure_reason"):
            data.pop("failure_reason", None)

        return data
