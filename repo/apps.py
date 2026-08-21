from django.apps import AppConfig


class RepoConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "repo"

    def ready(self):
        # Start periodic background worker when Django is ready
        from .sync_worker import start_periodic_sync_worker

        start_periodic_sync_worker()


