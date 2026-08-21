from pathlib import Path

from git import InvalidGitRepositoryError, Repo
import shutil

class GitService:
    """Service class for handling Git operations."""
    @staticmethod
    def create_repository(repo_name: str, repositories_root: Path):
        """
        Creates:
            repositories/
                Project.git    (Bare Repository)
                Project/       (Working Repository)

        Returns:
            (bare_path, working_path)
        """

        repositories_root.mkdir(parents=True, exist_ok=True)

        bare_path = repositories_root / f"{repo_name}.git"
        working_path = repositories_root / repo_name

        if bare_path.exists():
            raise FileExistsError(f"Repository '{repo_name}' already exists.")

        if working_path.exists():
            raise FileExistsError(f"Working repository '{repo_name}' already exists.")

        try:
            # ----------------------------
            # 1. Create Bare Repository
            # ----------------------------
            bare_repo = Repo.init(bare_path, bare=True)
            with bare_repo.config_writer() as cw:
                cw.set_value("http", "receivepack", "true")

            # ----------------------------
            # 2. Create Working Repository
            # ----------------------------
            repo = Repo.init(working_path)

            # ----------------------------
            # 3. Add Remote
            # ----------------------------
            repo.create_remote(
                "origin",
                str(bare_path.resolve())
            )

            # ----------------------------
            # 4. Create README
            # ----------------------------
            readme = working_path / "README.md"
            readme.write_text(
                f"# {repo_name}\n\nCreated by DEVLAN.\n",
                encoding="utf-8"
            )

            # ----------------------------
            # 5. Initial Commit
            # ----------------------------
            repo.git.add(A=True)

            repo.index.commit("Initial commit")

            # ----------------------------
            # 6. Rename branch to main
            # ----------------------------
            repo.git.branch("-M", "main")

            # ----------------------------
            # 7. Push to Bare Repository
            # ----------------------------
            repo.git.push(
                "--set-upstream",
                "origin",
                "main"
            )

            # ----------------------------
            # 8. Setup Post-Receive Hook
            # ----------------------------
            GitService.setup_post_receive_hook(bare_path, working_path)

            return str(bare_path), str(working_path)

        except Exception:

            if bare_path.exists():
                shutil.rmtree(bare_path, ignore_errors=True)

            if working_path.exists():
                shutil.rmtree(working_path, ignore_errors=True)

            raise

    @staticmethod
    def setup_post_receive_hook(bare_path: str | Path, working_path: str | Path):
        """
        Setup post-receive Git hook inside the bare repository so that
        any push/commit automatically pulls and hard resets the working repository to main.
        """
        try:
            bare_path = Path(bare_path)
            working_path = Path(working_path)
            hooks_dir = bare_path / "hooks"
            hooks_dir.mkdir(parents=True, exist_ok=True)

            post_receive_sh = hooks_dir / "post-receive"
            post_receive_cmd = hooks_dir / "post-receive.cmd"

            target_posix = working_path.as_posix()
            sh_content = (
                "#!/bin/sh\n"
                "unset GIT_DIR\n"
                "unset GIT_WORK_TREE\n"
                f'cd "{target_posix}" || exit\n'
                "git fetch origin\n"
                "git checkout main 2>/dev/null || git checkout -b main origin/main\n"
                "git reset --hard origin/main\n"
                "git clean -fd\n"
            )
            post_receive_sh.write_text(sh_content, encoding="utf-8")

            try:
                import os
                os.chmod(post_receive_sh, 0o755)
            except Exception:
                pass

            cmd_content = (
                "@echo off\n"
                "set GIT_DIR=\n"
                "set GIT_WORK_TREE=\n"
                f'cd /d "{working_path.resolve()}"\n'
                "git fetch origin\n"
                "git checkout main\n"
                "git reset --hard origin/main\n"
                "git clean -fd\n"
            )
            post_receive_cmd.write_text(cmd_content, encoding="utf-8")
        except Exception:
            pass

    @staticmethod
    def get_bare_head_commit(bare_path: str, branch: str = "main") -> str | None:
        """
        Get the latest commit hash for a branch from the bare repository.
        Uses direct ref reading for maximum speed.
        """
        try:
            ref_file = Path(bare_path) / "refs" / "heads" / branch
            if ref_file.exists():
                return ref_file.read_text(encoding="utf-8").strip()
            repo = GitService.open_repository(bare_path)
            if branch in repo.heads:
                return repo.heads[branch].commit.hexsha
            return repo.head.commit.hexsha
        except Exception:
            return None

    @staticmethod
    def get_working_head_commit(working_path: str) -> str | None:
        """
        Get current HEAD commit hash from working repository.
        """
        try:
            repo = GitService.open_repository(working_path)
            return repo.head.commit.hexsha
        except Exception:
            return None

    @staticmethod
    def init_repository(path: str) -> Repo:
        """
        Initialize a new bare Git repository.

        Args:
            path: Absolute path where the bare repository should be created.

        Returns:
            Repo instance.
        """
        path = Path(path)
        path.mkdir(parents=True, exist_ok=True)

        repo = Repo.init(path, bare=True)
        # Enable git push over HTTP
        with repo.config_writer() as cw:
            cw.set_value("http", "receivepack", "true")
        return repo

    @staticmethod
    def open_repository(path: str) -> Repo:
        """
        Open an existing Git repository.
        """
        try:
            return Repo(path)
        except InvalidGitRepositoryError:
            raise ValueError("Invalid Git repository.")

    @staticmethod
    def is_git_repository(path: str) -> bool:
        """
        Check whether the given path is a Git repository.
        """
        try:
            Repo(path)
            return True
        except Exception:
            return False

    @staticmethod
    def get_status(path: str) -> dict:
        """
        Get the current repository status.
        """
        repo = GitService.open_repository(path)

        return {
            "branch": repo.active_branch.name,
            "is_dirty": repo.is_dirty(),
            "untracked_files": repo.untracked_files,
        }

    @staticmethod
    def get_branches(path: str) -> list[str]:
        """
        Get all local branches.
        """
        repo = GitService.open_repository(path)

        return [branch.name for branch in repo.branches]

    @staticmethod
    def get_current_branch(path: str) -> str:
        """
        Get the currently checked out branch.
        """
        repo = GitService.open_repository(path)

        return repo.active_branch.name

    @staticmethod
    def get_recent_commits(path: str, limit: int = 10) -> list[dict]:
        """
        Get recent commit history.
        """
        repo = GitService.open_repository(path)

        commits = []

        for commit in repo.iter_commits(max_count=limit):
            commits.append(
                {
                    "hash": commit.hexsha,
                    "message": commit.message.strip(),
                    "author": commit.author.name,
                    "date": commit.committed_datetime,
                }
            )

        return commits

    @staticmethod
    def sync_working_repository(bare_path: str, working_path: str, branch: str = "main"):
        """
        Synchronize the working repository with the latest state of the bare repository
        and ensure it is checked out to the main branch.
        """
        try:
            repo = GitService.open_repository(working_path)
            repo.remotes.origin.fetch()

            local_branches = [b.name for b in repo.branches]
            if branch in local_branches:
                if repo.active_branch.name != branch:
                    repo.git.checkout(branch)
            else:
                try:
                    repo.git.checkout("-b", branch, f"origin/{branch}")
                except Exception:
                    if repo.active_branch.name != branch:
                        repo.git.checkout(branch)

            repo.git.reset("--hard", f"origin/{branch}")
            repo.git.clean("-fd")
        except Exception:
            pass

    @staticmethod
    def sync_all_repositories(branch: str = "main") -> dict:
        """
        Synchronize all repositories registered in the database.
        Uses fast commit hash comparison (bare vs working HEAD) to bypass up-to-date repositories.
        """
        try:
            from repo.models import Repository
        except ImportError:
            return {"synced": 0, "skipped": 0, "errors": 0}

        synced = 0
        skipped = 0
        errors = 0

        try:
            repos = list(Repository.objects.all())
        except Exception:
            return {"synced": 0, "skipped": 0, "errors": 0}

        for repo_obj in repos:
            try:
                bare_hash = GitService.get_bare_head_commit(repo_obj.bare_path, branch)
                working_hash = GitService.get_working_head_commit(repo_obj.working_path)

                if bare_hash and working_hash and bare_hash == working_hash:
                    skipped += 1
                    continue

                GitService.sync_working_repository(repo_obj.bare_path, repo_obj.working_path, branch)
                synced += 1
            except Exception:
                errors += 1

        return {"synced": synced, "skipped": skipped, "errors": errors}

    @staticmethod
    def enable_http_receivepack(bare_path: str | Path):
        """
        Enable http.receivepack on a bare repository config so git push over HTTP succeeds.
        """
        try:
            bare_repo = Repo(str(bare_path))
            with bare_repo.config_writer() as cw:
                cw.set_value("http", "receivepack", "true")
        except Exception:
            pass

    @staticmethod
    def ensure_hooks_configured():
        """
        Ensures post-receive hook and http.receivepack are set up for all existing repositories.
        """
        try:
            from repo.models import Repository
            repos = list(Repository.objects.all())
            for repo_obj in repos:
                GitService.setup_post_receive_hook(repo_obj.bare_path, repo_obj.working_path)
                GitService.enable_http_receivepack(repo_obj.bare_path)
        except Exception:
            pass

    @staticmethod
    def get_tree(path: str, branch: str = "main", folder_path: str = "") -> list[dict]:
        """
        Get the directory listing for a specific folder path directly from the filesystem.
        """
        if not path:
            return []

        import os
        try:
            base_dir = Path(path)
            if folder_path:
                target_dir = base_dir / folder_path
            else:
                target_dir = base_dir
            target_dir = target_dir.resolve()
            base_dir = base_dir.resolve()
            if not target_dir.is_relative_to(base_dir):
                return []
        except Exception:
            return []

        if not target_dir.exists() or not target_dir.is_dir():
            return []

        items = []
        try:
            for entry in os.scandir(target_dir):
                if entry.name == ".git":
                    continue

                is_dir = entry.is_dir()
                rel_path = str(Path(entry.path).relative_to(base_dir)).replace("\\", "/")
                
                size = 0
                if not is_dir:
                    try:
                        size = entry.stat().st_size
                    except Exception:
                        size = 0

                items.append({
                    "name": entry.name,
                    "path": rel_path,
                    "type": "tree" if is_dir else "blob",
                    "size": size,
                })
        except Exception:
            pass

        # Sort so directories come first
        items.sort(key=lambda x: (0 if x["type"] == "tree" else 1, x["name"]))
        return items

    @staticmethod
    def _remove_readonly(func, path, excinfo):
        """Helper to handle read-only file permissions when removing git files on Windows."""
        import os
        import stat
        try:
            os.chmod(path, stat.S_IWRITE)
            func(path)
        except Exception:
            pass

    @staticmethod
    def is_safe_deletion_path(path: Path, repositories_root: Path, worktrees_root: Path | None = None) -> bool:
        """
        Verify that a path to be deleted is strictly a sub-directory within REPOSITORIES_ROOT or WORKTREES_ROOT,
        and is NOT equal to the root directory itself or parent directories.
        """
        try:
            resolved_path = path.resolve()
            resolved_repos = repositories_root.resolve()

            if resolved_path == resolved_repos:
                return False

            if worktrees_root:
                resolved_wt = worktrees_root.resolve()
                if resolved_path == resolved_wt:
                    return False

            is_under_repos = False
            try:
                is_under_repos = resolved_path.is_relative_to(resolved_repos)
            except AttributeError:
                is_under_repos = str(resolved_path).startswith(str(resolved_repos))

            is_under_worktrees = False
            if worktrees_root and worktrees_root.exists():
                resolved_wt = worktrees_root.resolve()
                try:
                    is_under_worktrees = resolved_path.is_relative_to(resolved_wt)
                except AttributeError:
                    is_under_worktrees = str(resolved_path).startswith(str(resolved_wt))

            return is_under_repos or is_under_worktrees
        except Exception:
            return False

    @staticmethod
    def delete_repository(repo_obj):
        """
        Deletes all filesystem representations of a repository (working directory, worktrees, bare repo)
        safely and cleanly, and then deletes the database record.
        """
        from django.conf import settings
        import shutil

        repositories_root = Path(settings.REPOSITORIES_ROOT).resolve()
        worktrees_root = getattr(settings, 'WORKTREES_ROOT', repositories_root.parent / "worktrees").resolve()

        # Resolve paths to clean up
        bare_path = Path(repo_obj.bare_path).resolve() if repo_obj.bare_path else (repositories_root / f"{repo_obj.name}.git").resolve()
        working_path = Path(repo_obj.working_path).resolve() if repo_obj.working_path else (repositories_root / repo_obj.name).resolve()
        worktree_path = (worktrees_root / repo_obj.name).resolve()

        fallback_bare = (repositories_root / f"{repo_obj.name}.git").resolve()
        fallback_working = (repositories_root / repo_obj.name).resolve()

        # Delete in order: working directory -> worktree -> bare repository -> fallback paths
        paths_to_clean = [working_path, fallback_working, worktree_path, bare_path, fallback_bare]

        seen = set()
        unique_paths = []
        for p in paths_to_clean:
            p_str = str(p)
            if p_str not in seen:
                seen.add(p_str)
                unique_paths.append(p)

        for path in unique_paths:
            try:
                if path.exists() and GitService.is_safe_deletion_path(path, repositories_root, worktrees_root):
                    # Close any active GitPython Repo handles to release Windows file locks
                    try:
                        repo_handle = Repo(str(path))
                        repo_handle.close()
                    except Exception:
                        pass

                    import gc
                    gc.collect()

                    shutil.rmtree(path, onerror=GitService._remove_readonly)
            except Exception:
                try:
                    shutil.rmtree(path, ignore_errors=True)
                except Exception:
                    pass

        # Delete database record last
        repo_obj.delete()
