from rest_framework import serializers

from .models import Repository


class RepositorySerializer(serializers.ModelSerializer):
    owner = serializers.ReadOnlyField(source="owner.username")

    class Meta:
        model = Repository
        fields = [
            "id",
            "name",
            "description",
            "local_path",
            "default_branch",
            "owner",
            "is_favorite",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "owner",
            "created_at",
            "updated_at",
        ]


class RepositoryCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Repository
        fields = [
            "name",
            "description",
            "local_path",
            "default_branch",
        ]