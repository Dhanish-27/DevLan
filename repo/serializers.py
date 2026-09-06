from django.conf import settings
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
            "bare_path",
            "working_path",
            "clone_url",
            "default_branch",
            "owner",
            "is_favorite",
            "sync_status",
            "last_sync_bare_commit",
            "last_sync_working_commit",
            "last_synced_at",
            "sync_error",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "owner",
            "sync_status",
            "last_sync_bare_commit",
            "last_sync_working_commit",
            "last_synced_at",
            "sync_error",
            "created_at",
            "updated_at",
        ]

    def get_clone_url(self, obj):
        host = getattr(settings, "DEVLAN_HOST", None)
        if not host:
            request = self.context.get("request")
            if request:
                host = request.get_host().split(":")[0]
                if host in ["127.0.0.1", "localhost", "0.0.0.0"]:
                    host = getattr(settings, "DEVLAN_LAN_IP", "127.0.0.1")
            else:
                host = getattr(settings, "DEVLAN_LAN_IP", "127.0.0.1")
        port = getattr(settings, "DEVLAN_PORT", "8000")
        return f"http://{host}:{port}/git/{obj.name}.git"


class RepositoryCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Repository
        fields = [
            "name",
            "description",
            "default_branch",
        ]