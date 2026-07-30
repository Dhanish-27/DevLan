from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from django.conf import settings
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
        repo_name = serializer.validated_data["name"]

        # Ensure the repositories root exists
        settings.REPOSITORIES_ROOT.mkdir(parents=True, exist_ok=True)

        # Generate the repository path automatically
        local_path = settings.REPOSITORIES_ROOT / repo_name

        # Initialize the Git repository
        GitService.init_repository(str(local_path))

        # Save the repository metadata
        serializer.save(
            owner=self.request.user,
            local_path=str(local_path)
        )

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