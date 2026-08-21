from django.core.management.base import BaseCommand
from repo.services.git_service import GitService


class Command(BaseCommand):
    help = "Synchronizes all working repositories on the backend with their bare repositories main branch."

    def add_arguments(self, parser):
        parser.add_argument(
            "--branch",
            type=str,
            default="main",
            help="Target branch to synchronize and checkout (default: main)",
        )

    def handle(self, *args, **options):
        branch = options["branch"]
        self.stdout.write(self.style.NOTICE(f"Synchronizing working repositories to branch '{branch}'..."))

        result = GitService.sync_all_repositories(branch=branch)

        self.stdout.write(
            self.style.SUCCESS(
                f"Sync complete: {result['synced']} synced, {result['skipped']} skipped (already up-to-date), {result['errors']} errors."
            )
        )
