import logging
import threading
from dataclasses import dataclass, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional, Union

from django.conf import settings
from django.utils import timezone
from git import InvalidGitRepositoryError, NoSuchPathError, Repo

logger = logging.getLogger("devlan.repo.sync")


class SyncStatus(str, Enum):
    SYNCED = "SYNCED"
    ALREADY_UP_TO_DATE = "ALREADY_UP_TO_DATE"
    PENDING_LOCAL_CHANGES = "PENDING_LOCAL_CHANGES"
    SYNC_FAILED = "SYNC_FAILED"
    REPOSITORY_NOT_FOUND = "REPOSITORY_NOT_FOUND"
    LOCKED = "LOCKED"


@dataclass
class SyncResult:
    repo_id: Optional[int]
    status: SyncStatus
    bare_commit: Optional[str] = None
    working_commit_before: Optional[str] = None
    working_commit_after: Optional[str] = None
    branch: Optional[str] = None
    error: Optional[str] = None
    timestamp: Optional[datetime] = None

    def to_dict(self) -> dict:
        data = asdict(self)
        if isinstance(self.status, SyncStatus):
            data["status"] = self.status.value
        if self.timestamp:
            data["timestamp"] = self.timestamp.isoformat()
        return data


class RepositoryLockManager:
    """
    Thread-safe, repository-level lock manager to prevent concurrent synchronization
    operations on the same working repository while allowing independent repositories
    to synchronize concurrently.
    """
    _locks: dict[int, threading.Lock] = {}
    _global_lock = threading.Lock()

    @classmethod
    def get_lock(cls, repo_id: int) -> threading.Lock:
        with cls._global_lock:
            if repo_id not in cls._locks:
                cls._locks[repo_id] = threading.Lock()
            return cls._locks[repo_id]

    @classmethod
    def is_locked(cls, repo_id: int) -> bool:
        with cls._global_lock:
            lock = cls._locks.get(repo_id)
            if lock is None:
                return False
            acquired = lock.acquire(blocking=False)
            if acquired:
                lock.release()
                return False
            return True


class RepositorySyncService:
    """
    Central synchronization service for DEVLAN Git repositories.
    Synchronizes working repositories with their authoritative bare repositories.
    """

    @staticmethod
    def get_bare_head_commit(bare_path: Union[str, Path], branch: Optional[str] = None) -> Optional[str]:
        """
        Get the latest commit hash for a specific branch (or default HEAD) from the bare repository.
        Uses direct ref reading for maximum speed, falling back to GitPython.
        """
        try:
            bare_path = Path(bare_path)
            if not bare_path.exists():
                return None

            if branch:
                ref_file = bare_path / "refs" / "heads" / branch
                if ref_file.exists():
                    content = ref_file.read_text(encoding="utf-8").strip()
                    if content:
                        return content

            # Fallback to GitPython
            repo = Repo(str(bare_path))
            if branch and branch in repo.heads:
                return repo.heads[branch].commit.hexsha
            if not repo.head.is_valid():
                return None
            return repo.head.commit.hexsha
        except Exception as e:
            logger.debug(f"Failed to read bare HEAD commit from {bare_path}: {e}")
            return None

    @staticmethod
    def get_working_head_commit(working_path: Union[str, Path]) -> Optional[str]:
        """
        Get the current HEAD commit hash from the working repository.
        """
        try:
            working_path = Path(working_path)
            if not working_path.exists():
                return None
            repo = Repo(str(working_path))
            if not repo.head.is_valid():
                return None
            return repo.head.commit.hexsha
        except Exception as e:
            logger.debug(f"Failed to read working HEAD commit from {working_path}: {e}")
            return None

    @staticmethod
    def get_bare_branches(bare_path: Union[str, Path]) -> list[str]:
        """
        Get all branch names existing in the bare repository.
        """
        try:
            bare_path = Path(bare_path)
            heads_dir = bare_path / "refs" / "heads"
            if heads_dir.exists():
                branches = [
                    p.relative_to(heads_dir).as_posix()
                    for p in heads_dir.rglob("*")
                    if p.is_file()
                ]
                if branches:
                    return sorted(branches)

            repo = Repo(str(bare_path))
            return sorted([h.name for h in repo.heads])
        except Exception:
            return []

    @staticmethod
    def is_working_tree_clean(repo: Repo) -> tuple[bool, str]:
        """
        Check if the working tree has active uncommitted changes, untracked files,
        or an ongoing merge/rebase. Returns (is_clean, reason_if_dirty).
        """
        try:
            # 1. Check for ongoing Git operations (merge, rebase, cherry-pick)
            git_dir = Path(repo.git_dir)
            if (git_dir / "MERGE_HEAD").exists():
                return False, "Ongoing merge in progress"
            if (git_dir / "rebase-merge").exists() or (git_dir / "rebase-apply").exists():
                return False, "Ongoing rebase in progress"
            if (git_dir / "CHERRY_PICK_HEAD").exists():
                return False, "Ongoing cherry-pick in progress"
            if (git_dir / "REVERT_HEAD").exists():
                return False, "Ongoing revert in progress"

            # 2. Check for modified or staged files
            if repo.is_dirty(index=True, working_tree=True, untracked_files=False):
                dirty_items = [item.a_path for item in repo.index.diff(None)]
                staged_items = [item.a_path for item in repo.index.diff("HEAD")]
                details = dirty_items + staged_items
                return False, f"Modified/staged files: {', '.join(details[:3])}"

            # 3. Check for untracked files
            untracked = repo.untracked_files
            if untracked:
                return False, f"Untracked files: {', '.join(untracked[:3])}"

            return True, ""
        except Exception as e:
            return False, f"Error checking working tree state: {e}"

    @classmethod
    def sync_working_repository(
        cls,
        repo_id_or_obj: Union[int, str, "Repository"],  # noqa: F821
        branch: Optional[str] = None,
        force: bool = False,
        lock_timeout: float = 10.0,
    ) -> SyncResult:
        """
        Synchronize a working repository with its bare repository.

        Args:
            repo_id_or_obj: Repository model instance or primary key ID.
            branch: Target branch to synchronize. If None, uses working active branch
                    or repository default_branch.
            force: If True, overwrites uncommitted local changes with git reset --hard.
                   If False (default), preserves uncommitted local changes and returns
                   PENDING_LOCAL_CHANGES.
            lock_timeout: Max seconds to wait to acquire repository lock.
        """
        from repo.models import Repository

        # 1. Resolve Repository instance
        if isinstance(repo_id_or_obj, Repository):
            repo_obj = repo_id_or_obj
        else:
            repo_obj = None
            for attempt in range(5):
                try:
                    repo_obj = Repository.objects.filter(id=repo_id_or_obj).first()
                    break
                except Exception as e:
                    if "locked" in str(e).lower() and attempt < 4:
                        import time
                        time.sleep(0.1 * (attempt + 1))
                        continue
                    logger.error(f"[RepositorySync] DB error finding repo {repo_id_or_obj}: {e}")
                    break

        if not repo_obj:
            logger.warning(f"[RepositorySync] Repository {repo_id_or_obj} not found in database.")
            return SyncResult(
                repo_id=repo_id_or_obj if isinstance(repo_id_or_obj, int) else None,
                status=SyncStatus.REPOSITORY_NOT_FOUND,
                error=f"Repository {repo_id_or_obj} not found in database.",
                timestamp=timezone.now(),
            )

        repo_id = repo_obj.id
        bare_path = Path(repo_obj.bare_path)
        working_path = Path(repo_obj.working_path)

        # 2. Validate bare repository exists on filesystem
        if not bare_path.exists():
            err = f"Bare repository path does not exist: {bare_path}"
            logger.error(f"[RepositorySync] repo={repo_id} {err}")
            cls._update_db_status(repo_obj, SyncStatus.REPOSITORY_NOT_FOUND, error=err)
            return SyncResult(
                repo_id=repo_id,
                status=SyncStatus.REPOSITORY_NOT_FOUND,
                error=err,
                timestamp=timezone.now(),
            )

        # 3. Acquire repository-level synchronization lock
        lock = RepositoryLockManager.get_lock(repo_id)
        acquired = lock.acquire(blocking=True, timeout=lock_timeout)
        if not acquired:
            logger.warning(f"[RepositorySync] repo={repo_id} lock contention: sync in progress by another task.")
            return SyncResult(
                repo_id=repo_id,
                status=SyncStatus.LOCKED,
                error="Repository synchronization is currently locked by another operation.",
                timestamp=timezone.now(),
            )

        logger.info(f"[RepositorySync] repo={repo_id} started (branch={branch}, force={force})")

        try:
            # 4. Validate or recreate working repository if missing
            working_repo = None
            recreated = False
            if not working_path.exists() or not (working_path / ".git").exists():
                logger.info(f"[RepositorySync] repo={repo_id} working repository missing at {working_path}. Re-cloning from bare repo.")
                working_path.mkdir(parents=True, exist_ok=True)
                try:
                    working_repo = Repo.clone_from(
                        str(bare_path.resolve()),
                        str(working_path.resolve())
                    )
                    recreated = True
                except Exception as clone_err:
                    err = f"Failed to re-clone working repository: {clone_err}"
                    logger.error(f"[RepositorySync] repo={repo_id} {err}")
                    cls._update_db_status(repo_obj, SyncStatus.SYNC_FAILED, error=err)
                    return SyncResult(
                        repo_id=repo_id,
                        status=SyncStatus.SYNC_FAILED,
                        error=err,
                        timestamp=timezone.now(),
                    )
            else:
                try:
                    working_repo = Repo(str(working_path))
                except (InvalidGitRepositoryError, NoSuchPathError) as repo_err:
                    err = f"Invalid working repository at {working_path}: {repo_err}"
                    logger.error(f"[RepositorySync] repo={repo_id} {err}")
                    cls._update_db_status(repo_obj, SyncStatus.SYNC_FAILED, error=err)
                    return SyncResult(
                        repo_id=repo_id,
                        status=SyncStatus.SYNC_FAILED,
                        error=err,
                        timestamp=timezone.now(),
                    )

            # Ensure origin remote is properly configured
            bare_str = str(bare_path.resolve())
            if "origin" not in [r.name for r in working_repo.remotes]:
                working_repo.create_remote("origin", bare_str)
            else:
                origin_urls = list(working_repo.remotes.origin.urls)
                if not origin_urls or origin_urls[0] != bare_str:
                    working_repo.remotes.origin.set_url(bare_str)

            # 5. Fetch updates from bare repository (pruning deleted remote branches)
            try:
                working_repo.remotes.origin.fetch(prune=True)
            except Exception as fetch_err:
                err = f"Git fetch failed from origin: {fetch_err}"
                logger.error(f"[RepositorySync] repo={repo_id} {err}")
                cls._update_db_status(repo_obj, SyncStatus.SYNC_FAILED, error=err)
                return SyncResult(
                    repo_id=repo_id,
                    status=SyncStatus.SYNC_FAILED,
                    error=err,
                    timestamp=timezone.now(),
                )

            # 6. Determine target branch
            bare_branches = cls.get_bare_branches(bare_path)
            default_branch = repo_obj.default_branch or "main"

            if branch:
                target_branch = branch
            else:
                try:
                    active_name = working_repo.active_branch.name
                    if active_name in bare_branches:
                        target_branch = active_name
                    elif default_branch in bare_branches:
                        target_branch = default_branch
                    elif bare_branches:
                        target_branch = bare_branches[0]
                    else:
                        target_branch = default_branch
                except Exception:
                    target_branch = default_branch

            # 7. Compare bare commit vs working commit
            bare_commit = cls.get_bare_head_commit(bare_path, target_branch)
            working_commit_before = cls.get_working_head_commit(working_path)

            logger.info(
                f"[RepositorySync] repo={repo_id} target_branch={target_branch} "
                f"bare_head={bare_commit[:8] if bare_commit else 'None'} "
                f"working_head={working_commit_before[:8] if working_commit_before else 'None'}"
            )

            # 8. Synchronize all non-active local branches with remote tracking branches
            try:
                for ref in working_repo.remotes.origin.refs:
                    b_name = ref.name.replace("origin/", "", 1)
                    if b_name == "HEAD":
                        continue
                    if b_name in working_repo.heads:
                        if not working_repo.head.is_detached and working_repo.active_branch.name == b_name:
                            continue
                        try:
                            working_repo.heads[b_name].set_commit(ref.commit)
                        except Exception:
                            pass
                    else:
                        try:
                            working_repo.create_head(b_name, ref.commit)
                        except Exception:
                            pass
            except Exception as ref_err:
                logger.debug(f"[RepositorySync] repo={repo_id} error updating non-active branch refs: {ref_err}")

            # 9. Handle checkout to target branch
            try:
                current_active = working_repo.active_branch.name if not working_repo.head.is_detached else None
            except Exception:
                current_active = None

            branch_changed = (current_active is not None and current_active != target_branch)

            if current_active != target_branch:
                is_clean, dirty_reason = cls.is_working_tree_clean(working_repo)
                if not is_clean and not force:
                    err = f"Cannot switch branch to {target_branch}: uncommitted local changes ({dirty_reason})"
                    logger.warning(f"[RepositorySync] repo={repo_id} {err}")
                    cls._update_db_status(
                        repo_obj,
                        SyncStatus.PENDING_LOCAL_CHANGES,
                        bare_commit=bare_commit,
                        working_commit=working_commit_before,
                        error=err,
                    )
                    return SyncResult(
                        repo_id=repo_id,
                        status=SyncStatus.PENDING_LOCAL_CHANGES,
                        bare_commit=bare_commit,
                        working_commit_before=working_commit_before,
                        branch=target_branch,
                        error=err,
                        timestamp=timezone.now(),
                    )

                local_names = [h.name for h in working_repo.heads]
                remote_tracking = f"origin/{target_branch}"
                if target_branch in local_names:
                    working_repo.git.checkout(target_branch)
                elif any(r.name == remote_tracking for r in working_repo.remotes.origin.refs):
                    working_repo.git.checkout("-b", target_branch, remote_tracking)
                else:
                    logger.warning(f"[RepositorySync] repo={repo_id} target branch '{target_branch}' not found in refs.")

            # Update working_commit_before after checkout
            working_commit_before = cls.get_working_head_commit(working_path)

            # 10. Check if already identical (only if branch was not changed and repo was not recreated)
            if not recreated and not branch_changed and bare_commit and working_commit_before and bare_commit == working_commit_before:
                is_clean, dirty_reason = cls.is_working_tree_clean(working_repo)
                if is_clean or force:
                    logger.info(f"[RepositorySync] repo={repo_id} ALREADY_UP_TO_DATE (commit: {bare_commit[:8]})")
                    cls._update_db_status(
                        repo_obj,
                        SyncStatus.ALREADY_UP_TO_DATE,
                        bare_commit=bare_commit,
                        working_commit=working_commit_before,
                        error=None,
                    )
                    return SyncResult(
                        repo_id=repo_id,
                        status=SyncStatus.ALREADY_UP_TO_DATE,
                        bare_commit=bare_commit,
                        working_commit_before=working_commit_before,
                        working_commit_after=working_commit_before,
                        branch=target_branch,
                        timestamp=timezone.now(),
                    )

            # 11. Protect uncommitted working tree changes
            is_clean, dirty_reason = cls.is_working_tree_clean(working_repo)
            if not is_clean and not force:
                logger.warning(
                    f"[RepositorySync] repo={repo_id} workspace contains uncommitted changes ({dirty_reason}). "
                    f"Skipping destructive reset to preserve user workspace."
                )
                cls._update_db_status(
                    repo_obj,
                    SyncStatus.PENDING_LOCAL_CHANGES,
                    bare_commit=bare_commit,
                    working_commit=working_commit_before,
                    error=f"Uncommitted workspace changes detected ({dirty_reason}). Sync withheld to prevent data loss.",
                )
                return SyncResult(
                    repo_id=repo_id,
                    status=SyncStatus.PENDING_LOCAL_CHANGES,
                    bare_commit=bare_commit,
                    working_commit_before=working_commit_before,
                    branch=target_branch,
                    error=dirty_reason,
                    timestamp=timezone.now(),
                )

            # 12. Perform safe reset of the working tree to target origin branch
            remote_target = f"origin/{target_branch}"
            working_repo.git.reset("--hard", remote_target)
            working_repo.git.clean("-fd")

            # 13. Integrity verification: Verify working HEAD matches expected bare commit
            working_commit_after = cls.get_working_head_commit(working_path)
            if bare_commit and working_commit_after != bare_commit:
                err = (
                    f"Integrity check failed: working HEAD ({working_commit_after}) "
                    f"does not match expected bare HEAD ({bare_commit})"
                )
                logger.error(f"[RepositorySync] repo={repo_id} {err}")
                cls._update_db_status(
                    repo_obj,
                    SyncStatus.SYNC_FAILED,
                    bare_commit=bare_commit,
                    working_commit=working_commit_after,
                    error=err,
                )
                return SyncResult(
                    repo_id=repo_id,
                    status=SyncStatus.SYNC_FAILED,
                    bare_commit=bare_commit,
                    working_commit_before=working_commit_before,
                    working_commit_after=working_commit_after,
                    branch=target_branch,
                    error=err,
                    timestamp=timezone.now(),
                )

            logger.info(
                f"[RepositorySync] repo={repo_id} synchronized successfully. "
                f"working_head={working_commit_after[:8] if working_commit_after else 'None'}"
            )

            cls._update_db_status(
                repo_obj,
                SyncStatus.SYNCED,
                bare_commit=bare_commit,
                working_commit=working_commit_after,
                error=None,
            )

            return SyncResult(
                repo_id=repo_id,
                status=SyncStatus.SYNCED,
                bare_commit=bare_commit,
                working_commit_before=working_commit_before,
                working_commit_after=working_commit_after,
                branch=target_branch,
                timestamp=timezone.now(),
            )

        except Exception as e:
            err = f"Unexpected error during synchronization: {e}"
            logger.exception(f"[RepositorySync] repo={repo_id} failed: {err}")
            cls._update_db_status(repo_obj, SyncStatus.SYNC_FAILED, error=err)
            return SyncResult(
                repo_id=repo_id,
                status=SyncStatus.SYNC_FAILED,
                error=err,
                timestamp=timezone.now(),
            )
        finally:
            if working_repo:
                try:
                    working_repo.close()
                except Exception:
                    pass
            lock.release()

    @classmethod
    def sync_all_repositories(cls, branch: Optional[str] = None, force: bool = False) -> dict:
        """
        Synchronize all active repositories registered in the database.
        Used by the periodic fallback worker and management commands.
        Skips repositories that are already verified to be up-to-date.
        """
        from repo.models import Repository

        synced = 0
        skipped = 0
        pending = 0
        errors = 0
        locked = 0

        try:
            repositories = list(Repository.objects.all())
        except Exception as e:
            logger.error(f"[RepositorySync] Failed to query repositories: {e}")
            return {"synced": 0, "skipped": 0, "pending": 0, "errors": 1, "locked": 0, "total": 0}

        for repo_obj in repositories:
            try:
                target_b = branch or repo_obj.default_branch or "main"
                bare_commit = cls.get_bare_head_commit(repo_obj.bare_path, target_b)
                working_commit = cls.get_working_head_commit(repo_obj.working_path)

                if (
                    bare_commit
                    and working_commit
                    and bare_commit == working_commit
                    and repo_obj.sync_status in (SyncStatus.SYNCED.value, SyncStatus.ALREADY_UP_TO_DATE.value)
                ):
                    skipped += 1
                    continue

                res = cls.sync_working_repository(repo_obj, branch=branch, force=force)
                if res.status == SyncStatus.SYNCED:
                    synced += 1
                elif res.status == SyncStatus.ALREADY_UP_TO_DATE:
                    skipped += 1
                elif res.status == SyncStatus.PENDING_LOCAL_CHANGES:
                    pending += 1
                elif res.status == SyncStatus.LOCKED:
                    locked += 1
                else:
                    errors += 1
            except Exception as e:
                logger.error(f"[RepositorySync] Error syncing repo {repo_obj.id}: {e}")
                errors += 1

        return {
            "total": len(repositories),
            "synced": synced,
            "skipped": skipped,
            "pending": pending,
            "locked": locked,
            "errors": errors,
        }

    @staticmethod
    def _update_db_status(
        repo_obj,
        status: SyncStatus,
        bare_commit: Optional[str] = None,
        working_commit: Optional[str] = None,
        error: Optional[str] = None,
    ):
        """Helper to safely persist synchronization status and metadata to the database."""
        try:
            status_value = status.value if isinstance(status, SyncStatus) else str(status)
            update_fields = ["sync_status"]
            repo_obj.sync_status = status_value

            if bare_commit is not None:
                repo_obj.last_sync_bare_commit = bare_commit
                update_fields.append("last_sync_bare_commit")

            if working_commit is not None:
                repo_obj.last_sync_working_commit = working_commit
                update_fields.append("last_sync_working_commit")

            if status in (SyncStatus.SYNCED, SyncStatus.ALREADY_UP_TO_DATE):
                now = timezone.now()
                repo_obj.last_synced_at = now
                repo_obj.sync_error = None
                update_fields.extend(["last_synced_at", "sync_error"])
            elif error is not None:
                repo_obj.sync_error = error
                update_fields.append("sync_error")

            for attempt in range(5):
                try:
                    repo_obj.save(update_fields=update_fields)
                    break
                except Exception as save_err:
                    if "locked" in str(save_err).lower() and attempt < 4:
                        import time
                        time.sleep(0.1 * (attempt + 1))
                        continue
                    logger.debug(f"Failed to update sync status in DB for repo {getattr(repo_obj, 'id', None)}: {save_err}")
                    break
        except Exception as e:
            logger.debug(f"Failed to update sync status in DB for repo {getattr(repo_obj, 'id', None)}: {e}")
