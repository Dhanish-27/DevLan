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

        bare_path, working_path = GitService.create_repository(
            repo_name=serializer.validated_data["name"],
            repositories_root=settings.REPOSITORIES_ROOT
        )

        serializer.save(
            owner=self.request.user,
            bare_path=bare_path,
            working_path=working_path,
        )

    def perform_destroy(self, instance):
        """
        Deletes all filesystem representations of the repository (bare, working, worktrees)
        and then removes the database record.
        """
        GitService.delete_repository(instance)

    @action(detail=True, methods=["get"])
    def status(self, request, pk=None):
        """
        Get the current Git status from the working repository.
        """
        repository = self.get_object()

        data = GitService.get_status(repository.working_path)

        return Response(data)

    @action(detail=True, methods=["get"])
    def branches(self, request, pk=None):
        """
        Get all local branches.
        """
        repository = self.get_object()

        data = GitService.get_branches(repository.working_path)

        return Response(data)

    @action(detail=True, methods=["get"])
    def commits(self, request, pk=None):
        """
        Get recent commit history.
        """
        repository = self.get_object()

        data = GitService.get_recent_commits(repository.working_path)

        return Response(data)

    @action(detail=True, methods=["get"])
    def current_branch(self, request, pk=None):
        """
        Get the currently checked out branch.
        """
        repository = self.get_object()

        try:
            branch = GitService.get_current_branch(repository.working_path)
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

        data = GitService.get_tree(repository.working_path, branch, folder_path)
        return Response(data)

    @action(detail=True, methods=["post"])
    def sync(self, request, pk=None):
        """
        Trigger an explicit synchronization of the working repository with the bare repository.
        Supports optional 'branch' and 'force' parameters.
        """
        from .services.sync_service import RepositorySyncService, SyncStatus

        repository = self.get_object()
        branch = request.data.get("branch") or request.query_params.get("branch")
        force_raw = request.data.get("force", False) or request.query_params.get("force", False)
        force = force_raw is True or str(force_raw).lower() in ("true", "1")

        result = RepositorySyncService.sync_working_repository(
            repository.id,
            branch=branch,
            force=force,
        )

        response_status = status.HTTP_200_OK
        if result.status == SyncStatus.PENDING_LOCAL_CHANGES:
            response_status = status.HTTP_409_CONFLICT
        elif result.status in (SyncStatus.SYNC_FAILED, SyncStatus.REPOSITORY_NOT_FOUND):
            response_status = status.HTTP_400_BAD_REQUEST
        elif result.status == SyncStatus.LOCKED:
            response_status = status.HTTP_423_LOCKED

        return Response(result.to_dict(), status=response_status)

    @action(detail=True, methods=["get"])
    def sync_status(self, request, pk=None):
        """
        Retrieve current synchronization status and compare commit states between bare and working repo.
        """
        from .services.sync_service import RepositorySyncService

        repository = self.get_object()
        target_branch = request.query_params.get("branch", repository.default_branch or "main")
        bare_commit = RepositorySyncService.get_bare_head_commit(repository.bare_path, target_branch)
        working_commit = RepositorySyncService.get_working_head_commit(repository.working_path)

        data = {
            "repository_id": repository.id,
            "target_branch": target_branch,
            "bare_head_commit": bare_commit,
            "working_head_commit": working_commit,
            "is_up_to_date": (bare_commit == working_commit) if (bare_commit and working_commit) else False,
            "last_synced_at": repository.last_synced_at,
            "sync_status": repository.sync_status,
            "last_sync_bare_commit": repository.last_sync_bare_commit,
            "last_sync_working_commit": repository.last_sync_working_commit,
            "sync_error": repository.sync_error,
        }
        return Response(data)