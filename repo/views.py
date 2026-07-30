from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Repository
from .serializers import (
    RepositoryCreateSerializer,
    RepositorySerializer,
)
from .services.git_service import GitService


class RepositoryViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Repository.objects.filter(
            owner=self.request.user
        ).order_by("-updated_at")

    def get_serializer_class(self):
        if self.action == "create":
            return RepositoryCreateSerializer
        return RepositorySerializer

    def perform_create(self, serializer):
        """
        Initialize a Git repository and save its metadata.
        """
        local_path = serializer.validated_data["local_path"]

        GitService.init_repository(local_path)

        serializer.save(owner=self.request.user)

    @action(detail=True, methods=["get"])
    def status(self, request, pk=None):
        """
        Get the current Git status.
        """
        repository = self.get_object()

        data = GitService.get_status(repository.local_path)

        return Response(data)

    @action(detail=True, methods=["get"])
    def branches(self, request, pk=None):
        """
        Get all local branches.
        """
        repository = self.get_object()

        data = GitService.get_branches(repository.local_path)

        return Response(data)

    @action(detail=True, methods=["get"])
    def commits(self, request, pk=None):
        """
        Get recent commit history.
        """
        repository = self.get_object()

        data = GitService.get_recent_commits(repository.local_path)

        return Response(data)

    @action(detail=True, methods=["get"])
    def current_branch(self, request, pk=None):
        """
        Get the currently checked out branch.
        """
        repository = self.get_object()

        data = {
            "branch": GitService.get_current_branch(
                repository.local_path
            )
        }

        return Response(data)