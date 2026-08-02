from rest_framework import serializers

from .models import Repository


class RepositorySerializer(serializers.ModelSerializer):
    owner = serializers.ReadOnlyField(source="owner.username")
    clone_url = serializers.SerializerMethodField()

    class Meta:
        model = Repository
        fields = [
            "id",
            "name",
            "description",
            "path",
            "clone_url",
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

    def get_clone_url(self, obj):
        path = obj.path.replace('\\', '/')
        if not path.startswith('/'):
            path = '/' + path
        return f"file://{path}"


class RepositoryCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Repository
        fields = [
            "name",
            "description",
            "default_branch",
        ]