from rest_framework import serializers


class FileTreeSerializer(serializers.Serializer):
    repository_id = serializers.IntegerField()


class FileContentSerializer(serializers.Serializer):
    repository_id = serializers.IntegerField()
    path = serializers.CharField(max_length=500)


class SaveFileSerializer(serializers.Serializer):
    repository_id = serializers.IntegerField()
    path = serializers.CharField(max_length=500)
    content = serializers.CharField()


class CreateFileSerializer(serializers.Serializer):
    repository_id = serializers.IntegerField()
    directory = serializers.CharField(
        max_length=500,
        required=False,
        allow_blank=True,
        default=""
    )
    name = serializers.CharField(max_length=255)


class CreateFolderSerializer(serializers.Serializer):
    repository_id = serializers.IntegerField()
    directory = serializers.CharField(
        max_length=500,
        required=False,
        allow_blank=True,
        default=""
    )
    name = serializers.CharField(max_length=255)


class RenameSerializer(serializers.Serializer):
    repository_id = serializers.IntegerField()
    old_path = serializers.CharField(max_length=500)
    new_name = serializers.CharField(max_length=255)


class DeleteSerializer(serializers.Serializer):
    repository_id = serializers.IntegerField()
    path = serializers.CharField(max_length=500)




from rest_framework import serializers
from .validators import validate_filename, validate_relative_path


class CreateFileSerializer(serializers.Serializer):
    repository_id = serializers.IntegerField()
    directory = serializers.CharField(
        validators=[validate_relative_path],
        required=False,
        allow_blank=True,
        default=""
    )
    name = serializers.CharField(
        max_length=255,
        validators=[validate_filename]
    )