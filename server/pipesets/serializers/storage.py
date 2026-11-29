from rest_framework import serializers

from pipesets.serializers.pipeset import TextField


class StorageBucketSerializer(serializers.Serializer):
    name = TextField()


class StorageObjectSerializer(serializers.Serializer):
    key = TextField(trim_whitespace=False)


class StorageEventObjectSerializer(serializers.Serializer):
    bucket = StorageBucketSerializer()
    object = StorageObjectSerializer()


class StorageEventRecordSerializer(serializers.Serializer):
    eventName = TextField()
    s3 = StorageEventObjectSerializer()


class StorageEventSerializer(serializers.Serializer):
    Records = StorageEventRecordSerializer(many=True, allow_empty=False)
