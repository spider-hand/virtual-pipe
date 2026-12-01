from django.core.exceptions import ValidationError
from rest_framework import serializers

from pipesets.models import Generation, Template
from pipesets.serializers.district import DistrictSerializer
from pipesets.serializers.fields import TextField


class GenerationCreateSerializer(serializers.Serializer):
    name = TextField(
        max_length=100,
        help_text="Dataset name used as the ZIP filename (at most 240 UTF-8 bytes).",
    )
    template_id = serializers.PrimaryKeyRelatedField(
        pk_field=serializers.UUIDField(),
        queryset=Template.objects.filter(status=Template.Status.SUCCEEDED).exclude(
            definition=None
        ),
    )
    district_id = TextField(
        required=False, allow_blank=True, max_length=5, trim_whitespace=False
    )
    prefecture_id = TextField(
        required=False, allow_blank=True, max_length=2, trim_whitespace=False
    )

    def validate_template_id(self, template):
        if not template.definition:
            raise serializers.ValidationError("The template has no saved definition.")

        return template

    def validate(self, attrs):
        if bool(attrs.get("district_id")) == bool(attrs.get("prefecture_id")):
            raise serializers.ValidationError(
                "Select exactly one district or prefecture."
            )

        generation = Generation(
            name=attrs["name"],
            template=attrs["template_id"],
            district_id=attrs.get("district_id", ""),
            prefecture_id=attrs.get("prefecture_id", ""),
        )

        try:
            generation.full_clean()
        except ValidationError as error:
            raise serializers.ValidationError(error.message_dict) from error

        return attrs


class GenerationStatusSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.ChoiceField(choices=Generation.Status.choices)
    failure_reason = serializers.CharField(required=False)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not data.get("failure_reason"):
            data.pop("failure_reason", None)

        return data


class GenerationListSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    created_at = serializers.DateTimeField()
    district_id = serializers.CharField(allow_blank=True)
    prefecture_id = serializers.CharField(allow_blank=True)
    area = DistrictSerializer(allow_null=True)
    files = serializers.ListField(child=serializers.CharField())


class GenerationPreviewColumnSerializer(serializers.Serializer):
    name = serializers.CharField()
    value_type = serializers.CharField()


class GenerationPreviewFileSerializer(serializers.Serializer):
    filename = serializers.CharField()
    columns = GenerationPreviewColumnSerializer(many=True)
    rows = serializers.ListField(
        child=serializers.ListField(
            child=serializers.CharField(allow_null=True, allow_blank=True)
        )
    )


class GenerationPreviewSerializer(serializers.Serializer):
    files = GenerationPreviewFileSerializer(many=True)
