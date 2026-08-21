import os
import sys
import time
import threading
import logging
from django.conf import settings

logger = logging.getLogger(__name__)

_worker_thread = None
_stop_event = threading.Event()


def start_periodic_sync_worker():
    """
    Launches a daemon background thread that periodically checks all repositories
    and synchronizes their working repos to the main branch if any commit updates occurred.
    """
    global _worker_thread

    # In Django dev server (StatReloader), RUN_MAIN='true' is set in the active child worker.
    # We skip starting thread in the parent reloader process to avoid duplicate threads.
    if os.environ.get("RUN_MAIN") != "true" and "runserver" in sys.argv:
        return

    if _worker_thread is not None and _worker_thread.is_alive():
        return

    interval = getattr(settings, "REPO_SYNC_INTERVAL_SECONDS", 15)

    def worker_loop():
        from .services.git_service import GitService

        logger.info(f"Starting periodic Git repo sync worker (interval: {interval}s)")

        try:
            GitService.ensure_hooks_configured()
        except Exception:
            pass

        while not _stop_event.is_set():
            try:
                result = GitService.sync_all_repositories()
                if result.get("synced", 0) > 0:
                    logger.info(f"Periodic git sync completed: {result}")
            except Exception as e:
                logger.error(f"Error in periodic git sync worker: {e}")

            _stop_event.wait(interval)


    _worker_thread = threading.Thread(
        target=worker_loop,
        daemon=True,
        name="GitRepoSyncWorker"
    )
    _worker_thread.start()
