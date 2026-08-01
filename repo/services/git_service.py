from pathlib import Path

from git import InvalidGitRepositoryError, Repo


class GitService:
    """Service class for handling Git operations."""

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
    def get_tree(path: str, branch: str = "main", folder_path: str = "") -> list[dict]:
        """
        Get the directory listing for a specific branch and folder path.
        """
        repo = GitService.open_repository(path)
        try:
            tree = repo.tree(branch)
        except Exception:
            # Branch might not exist yet (empty repo)
            return []

        # Traverse to the subfolder if specified
        if folder_path:
            parts = folder_path.strip("/").split("/")
            for part in parts:
                if part:
                    try:
                        tree = tree / part
                    except KeyError:
                        return [] # Folder not found
        
        items = []
        for item in tree:
            items.append({
                "name": item.name,
                "path": item.path,
                "type": "blob" if item.type == "blob" else "tree",
                "size": item.size if item.type == "blob" else 0,
            })
        
        # Sort so directories come first
        items.sort(key=lambda x: (0 if x["type"] == "tree" else 1, x["name"]))
        return items
