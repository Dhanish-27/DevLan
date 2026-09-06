from django.core.management.base import BaseCommand
from repo.services.sync_service import RepositorySyncService, SyncStatus


class Command(BaseCommand):
    help = "Synchronizes working repositories on the backend with their authoritative bare repositories."

    def add_arguments(self, parser):
        parser.add_argument(
            "--branch",
            type=str,
            default=None,
            help="Target branch to synchronize and checkout (default: active/default branch)",
        )
        parser.add_argument(
            "--repo-id",
            type=int,
            default=None,
            help="Optional specific repository ID to synchronize",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Force sync by overwriting uncommitted workspace changes",
        )

    def handle(self, *args, **options):
        branch = options["branch"]
        repo_id = options["repo_id"]
        force = options["force"]

        if repo_id:
            self.stdout.write(self.style.NOTICE(f"Synchronizing repository {repo_id} (branch={branch}, force={force})..."))
            result = RepositorySyncService.sync_working_repository(repo_id, branch=branch, force=force)
            if result.status in (SyncStatus.SYNCED, SyncStatus.ALREADY_UP_TO_DATE):
                self.stdout.write(self.style.SUCCESS(f"Repository {repo_id} sync result: {result.status.value}"))
            elif result.status == SyncStatus.PENDING_LOCAL_CHANGES:
                self.stdout.write(self.style.WARNING(f"Repository {repo_id} has uncommitted changes: {result.error}"))
            else:
                self.stdout.write(self.style.ERROR(f"Repository {repo_id} sync failed: {result.error}"))
        else:
            self.stdout.write(self.style.NOTICE(f"Synchronizing all working repositories (branch={branch}, force={force})..."))
            result = RepositorySyncService.sync_all_repositories(branch=branch, force=force)
            self.stdout.write(
                self.style.SUCCESS(
                    f"Sync complete: {result['synced']} synced, {result['skipped']} skipped, "
                    f"{result['pending']} pending local changes, {result['locked']} locked, {result['errors']} errors."
                )
            )
