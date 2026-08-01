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
        Initialize a bare Git repository and save its metadata.
        """
        repo_name = serializer.validated_data["name"]

        # Ensure the repositories root exists
        settings.REPOSITORIES_ROOT.mkdir(parents=True, exist_ok=True)

        # Generate the repository path automatically
        repo_path = settings.REPOSITORIES_ROOT / f"{repo_name}.git"

        GitService.init_repository(str(repo_path))

        serializer.save(
            owner=self.request.user,
            path=str(repo_path)
        )

    @action(detail=True, methods=["get"])
    def status(self, request, pk=None):
        """
        Get the current Git status. (Note: mostly for working trees, barely useful for bare repos)
        """
        repository = self.get_object()

        # A bare repo doesn't have a working tree, so status will fail.
        # Returning a placeholder.
        data = {
            "branch": "main",
            "is_dirty": False,
            "untracked_files": [],
        }

        return Response(data)

    @action(detail=True, methods=["get"])
    def branches(self, request, pk=None):
        """
        Get all local branches.
        """
        repository = self.get_object()

        data = GitService.get_branches(repository.path)

        return Response(data)

    @action(detail=True, methods=["get"])
    def commits(self, request, pk=None):
        """
        Get recent commit history.
        """
        repository = self.get_object()

        data = GitService.get_recent_commits(repository.path)

        return Response(data)

    @action(detail=True, methods=["get"])
    def current_branch(self, request, pk=None):
        """
        Get the currently checked out branch.
        """
        repository = self.get_object()

        try:
            branch = GitService.get_current_branch(repository.path)
        except Exception:
            branch = repository.default_branch

        data = {
            "branch": branch
        }

        return Response(data)

    @action(detail=True, methods=["get"])
    def tree(self, request, pk=None):
        """
        Get the repository file tree for a given branch and path.
        """
        repository = self.get_object()
        branch = request.query_params.get("branch", repository.default_branch)
        folder_path = request.query_params.get("path", "")

        data = GitService.get_tree(repository.path, branch, folder_path)
        return Response(data)