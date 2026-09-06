import os
import sys
import threading
import logging
from django.conf import settings

logger = logging.getLogger("devlan.repo.sync_worker")

_worker_thread = None
_stop_event = threading.Event()


def run_sync_worker_pass() -> dict:
    """
    Executes a single periodic synchronization pass across all repositories.
    Can be called directly by background threads, management commands, or tests.
    """
    from .services.sync_service import RepositorySyncService

    try:
        result = RepositorySyncService.sync_all_repositories()
        if result.get("synced", 0) > 0 or result.get("pending", 0) > 0:
            logger.info(f"Periodic git sync pass completed: {result}")
        return result
    except Exception as e:
        logger.error(f"Error in periodic git sync pass: {e}", exc_info=True)
        return {"total": 0, "synced": 0, "skipped": 0, "pending": 0, "locked": 0, "errors": 1}


def start_periodic_sync_worker():
    """
    Launches a daemon background thread that periodically checks all repositories
    and synchronizes their working repos with bare repos if any updates occurred.
    """
    global _worker_thread, _stop_event

    # In Django dev server (StatReloader), RUN_MAIN='true' is set in the active child worker.
    # We skip starting thread in the parent reloader process to avoid duplicate threads.
    if os.environ.get("RUN_MAIN") != "true" and "runserver" in sys.argv:
        return

    if _worker_thread is not None and _worker_thread.is_alive():
        return

    _stop_event.clear()
    interval = getattr(
        settings,
        "REPOSITORY_SYNC_INTERVAL",
        getattr(settings, "REPO_SYNC_INTERVAL_SECONDS", 30)
    )

    def worker_loop():
        logger.info(f"Starting periodic Git repository sync worker (interval: {interval}s)")

        while not _stop_event.is_set():
            run_sync_worker_pass()
            _stop_event.wait(interval)

        logger.info("Periodic Git repository sync worker stopped.")

    _worker_thread = threading.Thread(
        target=worker_loop,
        daemon=True,
        name="GitRepoSyncWorker"
    )
    _worker_thread.start()


def stop_periodic_sync_worker(timeout: float = 5.0):
    """
    Signals the periodic sync worker thread to stop and optionally waits for termination.
    """
    global _worker_thread, _stop_event
    _stop_event.set()
    if _worker_thread is not None and _worker_thread.is_alive():
        _worker_thread.join(timeout=timeout)
        _worker_thread = None


def is_sync_worker_running() -> bool:
    """Returns True if the periodic sync worker is actively running."""
    return _worker_thread is not None and _worker_thread.is_alive()
