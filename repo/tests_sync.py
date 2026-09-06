import os
import shutil
import tempfile
import threading
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from git import Repo

from repo.models import Repository
from repo.services.git_service import GitService
from repo.services.sync_service import RepositorySyncService, SyncStatus, RepositoryLockManager
from repo.sync_worker import run_sync_worker_pass
from files.services import FileService

User = get_user_model()


class GitRepositorySyncTests(TransactionTestCase):
    reset_sequences = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.temp_dir = tempfile.mkdtemp(prefix="devlan_test_repos_")
        cls.temp_path = Path(cls.temp_dir)

    @classmethod
    def tearDownClass(cls):
        import gc
        gc.collect()
        shutil.rmtree(cls.temp_dir, onerror=GitService._remove_readonly)
        super().tearDownClass()

    def setUp(self):
        self.user = User.objects.create_user(
            email="developer@devlan.local",
            username="developer",
            password="securepassword123",
        )
        self.repo_name = f"test_repo_{self._testMethodName}"
        self.bare_path, self.working_path = GitService.create_repository(
            repo_name=self.repo_name,
            repositories_root=self.temp_path,
        )
        self.repository = Repository.objects.create(
            name=self.repo_name,
            bare_path=self.bare_path,
            working_path=self.working_path,
            default_branch="main",
            owner=self.user,
        )

        # Set up a client clone explicitly on main branch
        self.client_dir = tempfile.mkdtemp(prefix="devlan_client_")
        self.client_repo = Repo.clone_from(self.bare_path, self.client_dir, branch="main")

    def tearDown(self):
        if hasattr(self, "client_repo"):
            try:
                self.client_repo.close()
            except Exception:
                pass
        import gc
        gc.collect()
        shutil.rmtree(self.client_dir, onerror=GitService._remove_readonly)
        shutil.rmtree(self.bare_path, onerror=GitService._remove_readonly)
        shutil.rmtree(self.working_path, onerror=GitService._remove_readonly)
        super().tearDown()

    def test_01_push_synchronization(self):
        """
        Test 1: Push synchronization
        Push a new commit into bare repository.
        Trigger synchronization.
        Verify working repository contains the new commit and files.
        """
        new_file_path = Path(self.client_dir) / "feature.txt"
        new_file_path.write_text("Hello from pushed feature!", encoding="utf-8")
        self.client_repo.index.add(["feature.txt"])
        new_commit = self.client_repo.index.commit("Add feature.txt")
        self.client_repo.git.push("origin", "main")

        bare_head = RepositorySyncService.get_bare_head_commit(self.bare_path, "main")
        self.assertEqual(bare_head, new_commit.hexsha)

        working_file = Path(self.working_path) / "feature.txt"
        self.assertFalse(working_file.exists())

        result = RepositorySyncService.sync_working_repository(self.repository.id, branch="main")

        self.assertEqual(result.status, SyncStatus.SYNCED)
        self.assertEqual(result.working_commit_after, new_commit.hexsha)
        self.assertTrue(working_file.exists())
        self.assertEqual(working_file.read_text(encoding="utf-8"), "Hello from pushed feature!")

        self.repository.refresh_from_db()
        self.assertEqual(self.repository.sync_status, SyncStatus.SYNCED.value)
        self.assertEqual(self.repository.last_sync_working_commit, new_commit.hexsha)
        self.assertIsNotNone(self.repository.last_synced_at)

    def test_02_file_update_synchronization(self):
        """
        Test 2: File update synchronization
        Push a modification to an existing file.
        Verify working repository contains updated content.
        """
        readme_path = Path(self.client_dir) / "README.md"
        updated_text = "# Updated DEVLAN Repo\nEnhanced content from developer."
        readme_path.write_text(updated_text, encoding="utf-8")
        self.client_repo.index.add(["README.md"])
        commit = self.client_repo.index.commit("Update README.md")
        self.client_repo.git.push("origin", "main")

        result = RepositorySyncService.sync_working_repository(self.repository.id, branch="main")

        self.assertEqual(result.status, SyncStatus.SYNCED)
        working_readme = Path(self.working_path) / "README.md"
        self.assertEqual(working_readme.read_text(encoding="utf-8"), updated_text)

    def test_03_file_deletion_synchronization(self):
        """
        Test 3: File deletion synchronization
        Delete a file and push the commit.
        Verify the file disappears from the working repository.
        """
        working_readme = Path(self.working_path) / "README.md"
        self.assertTrue(working_readme.exists())

        client_readme = Path(self.client_dir) / "README.md"
        self.assertTrue(client_readme.exists())
        os.remove(client_readme)
        self.client_repo.index.remove(["README.md"])
        self.client_repo.index.commit("Remove README.md")
        self.client_repo.git.push("origin", "main")

        result = RepositorySyncService.sync_working_repository(self.repository.id, branch="main")

        self.assertEqual(result.status, SyncStatus.SYNCED)
        self.assertFalse(working_readme.exists())

    def test_04_new_branch_synchronization(self):
        """
        Test 4: New branch
        Push a new branch.
        Verify working repository fetches and recognizes the branch.
        """
        self.client_repo.git.checkout("-b", "feature-login")
        login_file = Path(self.client_dir) / "login.py"
        login_file.write_text("def login(): pass\n", encoding="utf-8")
        self.client_repo.index.add(["login.py"])
        commit = self.client_repo.index.commit("Add login feature")
        self.client_repo.git.push("-u", "origin", "feature-login")

        result = RepositorySyncService.sync_working_repository(self.repository.id, branch="feature-login")

        self.assertEqual(result.status, SyncStatus.SYNCED)
        working_repo = Repo(self.working_path)
        try:
            self.assertIn("feature-login", [b.name for b in working_repo.heads])
            self.assertEqual(working_repo.active_branch.name, "feature-login")
            self.assertTrue((Path(self.working_path) / "login.py").exists())
            self.assertEqual(result.working_commit_after, commit.hexsha)
        finally:
            working_repo.close()

    def test_05_already_synchronized(self):
        """
        Test 5: Already synchronized
        Run synchronization when both repositories are already identical.
        Verify no unnecessary destructive operation occurs.
        """
        res1 = RepositorySyncService.sync_working_repository(self.repository.id, branch="main")
        self.assertIn(res1.status, (SyncStatus.SYNCED, SyncStatus.ALREADY_UP_TO_DATE))

        res2 = RepositorySyncService.sync_working_repository(self.repository.id, branch="main")
        self.assertEqual(res2.status, SyncStatus.ALREADY_UP_TO_DATE)
        self.assertEqual(res2.bare_commit, res2.working_commit_before)

    def test_06_local_uncommitted_changes_preserved(self):
        """
        Test 6: Local uncommitted changes
        Add uncommitted changes to the working repository.
        Trigger synchronization.
        Verify those changes are not silently destroyed.
        Verify the repository receives the PENDING_LOCAL_CHANGES status.
        """
        user_draft = Path(self.working_path) / "user_draft.py"
        user_draft.write_text("# Active in-progress user edits in IDE", encoding="utf-8")

        remote_file = Path(self.client_dir) / "remote.txt"
        remote_file.write_text("Remote update", encoding="utf-8")
        self.client_repo.index.add(["remote.txt"])
        self.client_repo.index.commit("Add remote.txt")
        self.client_repo.git.push("origin", "main")

        result = RepositorySyncService.sync_working_repository(self.repository.id, branch="main", force=False)

        self.assertEqual(result.status, SyncStatus.PENDING_LOCAL_CHANGES)
        self.assertTrue(user_draft.exists())
        self.assertEqual(user_draft.read_text(encoding="utf-8"), "# Active in-progress user edits in IDE")

        self.repository.refresh_from_db()
        self.assertEqual(self.repository.sync_status, SyncStatus.PENDING_LOCAL_CHANGES.value)
        self.assertIsNotNone(self.repository.sync_error)

        force_result = RepositorySyncService.sync_working_repository(self.repository.id, branch="main", force=True)
        self.assertEqual(force_result.status, SyncStatus.SYNCED)
        self.assertTrue((Path(self.working_path) / "remote.txt").exists())

    def test_07_concurrent_synchronization(self):
        """
        Test 7: Concurrent synchronization
        Trigger multiple synchronization requests for the same repository concurrently.
        Verify locking prevents corruption.
        """
        results = []
        errors = []

        def sync_worker():
            from django.db import close_old_connections
            close_old_connections()
            try:
                res = RepositorySyncService.sync_working_repository(self.repository.id, branch="main")
                results.append(res)
            except Exception as exc:
                errors.append(exc)
            finally:
                close_old_connections()

        threads = [threading.Thread(target=sync_worker) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(len(errors), 0)
        self.assertEqual(len(results), 6)

        valid_statuses = {SyncStatus.SYNCED, SyncStatus.ALREADY_UP_TO_DATE, SyncStatus.LOCKED}
        for r in results:
            self.assertIn(r.status, valid_statuses)

        working_repo = Repo(self.working_path)
        try:
            self.assertTrue(working_repo.head.is_valid())
        finally:
            working_repo.close()

    def test_08_periodic_fallback(self):
        """
        Test 8: Periodic fallback
        Modify bare repository through a path that does not directly call immediate sync.
        Run the periodic fallback worker pass.
        Verify working repository eventually becomes synchronized.
        """
        periodic_file = Path(self.client_dir) / "periodic_test.txt"
        periodic_file.write_text("Discovered by periodic background worker", encoding="utf-8")
        self.client_repo.index.add(["periodic_test.txt"])
        new_commit = self.client_repo.index.commit("Periodic commit")
        self.client_repo.git.push("origin", "main")

        self.assertFalse((Path(self.working_path) / "periodic_test.txt").exists())

        stats = run_sync_worker_pass()

        self.assertGreaterEqual(stats.get("synced", 0), 1)
        self.assertTrue((Path(self.working_path) / "periodic_test.txt").exists())
        self.assertEqual(
            (Path(self.working_path) / "periodic_test.txt").read_text(encoding="utf-8"),
            "Discovered by periodic background worker"
        )

    def test_09_file_api_consistency(self):
        """
        Test 9: File API consistency
        Verify FileService.get_tree and FileService.read_file immediately reflect
        synced files.
        """
        app_js = Path(self.client_dir) / "app.js"
        app_js.write_text("console.log('DEVLAN Online');\n", encoding="utf-8")
        self.client_repo.index.add(["app.js"])
        self.client_repo.index.commit("Add app.js")
        self.client_repo.git.push("origin", "main")

        RepositorySyncService.sync_working_repository(self.repository.id, branch="main")

        tree = FileService.get_tree(self.repository.id)
        file_names = [child["name"] for child in tree.get("children", [])]
        self.assertIn("app.js", file_names)

        content = FileService.read_file(self.repository.id, "app.js")
        self.assertEqual(content, "console.log('DEVLAN Online');\n")

    def test_10_missing_working_repository_recreated(self):
        """
        Test 10: Missing working repository auto-recovery
        If the working repository folder is missing or deleted,
        RepositorySyncService safely re-clones from the bare repository.
        """
        # Close any open repo and clean out working directory
        import gc
        gc.collect()
        shutil.rmtree(self.working_path, onerror=GitService._remove_readonly)
        
        # If folder still partially exists due to Windows OS latency, clear out files inside
        working_p = Path(self.working_path)
        if working_p.exists():
            for item in working_p.iterdir():
                if item.is_dir():
                    shutil.rmtree(item, onerror=GitService._remove_readonly)
                else:
                    item.unlink(missing_ok=True)
            try:
                working_p.rmdir()
            except Exception:
                pass

        # Verify .git is gone
        self.assertFalse((working_p / ".git").exists())

        # Trigger sync
        result = RepositorySyncService.sync_working_repository(self.repository.id, branch="main")

        self.assertEqual(result.status, SyncStatus.SYNCED)
        self.assertTrue(Path(self.working_path).exists())
        self.assertTrue((Path(self.working_path) / ".git").exists())
        self.assertTrue((Path(self.working_path) / "README.md").exists())

    def test_11_api_sync_endpoints(self):
        """
        Test 11: REST API sync and sync_status endpoints
        Verify POST /api/repositories/<id>/sync/ and GET /api/repositories/<id>/sync_status/
        """
        from rest_framework.test import APIClient
        client = APIClient()
        client.force_authenticate(user=self.user)

        # 1. Test sync_status endpoint
        status_url = f"/api/repositories/{self.repository.id}/sync_status/"
        resp = client.get(status_url)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("bare_head_commit", resp.data)
        self.assertIn("working_head_commit", resp.data)
        self.assertIn("is_up_to_date", resp.data)

        # 2. Push a new commit from client
        api_file = Path(self.client_dir) / "api_test.txt"
        api_file.write_text("API triggered sync", encoding="utf-8")
        self.client_repo.index.add(["api_test.txt"])
        self.client_repo.index.commit("Commit for API sync")
        self.client_repo.git.push("origin", "main")

        # 3. Test POST sync endpoint
        sync_url = f"/api/repositories/{self.repository.id}/sync/"
        sync_resp = client.post(sync_url, data={"branch": "main", "force": False}, format="json")
        self.assertEqual(sync_resp.status_code, 200)
        self.assertEqual(sync_resp.data["status"], SyncStatus.SYNCED.value)
        self.assertTrue((Path(self.working_path) / "api_test.txt").exists())

    def test_12_git_http_backend_triggers_sync(self):
        """
        Test 12: Git HTTP backend automatically triggers synchronization on push.
        """
        from django.test import RequestFactory
        from repo.views_git_http import git_http_backend
        from unittest.mock import patch, MagicMock

        # Push commit to bare repo
        http_file = Path(self.client_dir) / "http_sync.txt"
        http_file.write_text("HTTP Push sync", encoding="utf-8")
        self.client_repo.index.add(["http_sync.txt"])
        new_commit = self.client_repo.index.commit("HTTP push commit")
        self.client_repo.git.push("origin", "main")

        # Working repo does not have file yet
        self.assertFalse((Path(self.working_path) / "http_sync.txt").exists())

        factory = RequestFactory()
        request = factory.post(
            f"/git/{self.repo_name}.git/git-receive-pack",
            data=b"",
            content_type="application/x-git-receive-pack-request",
        )
        request.user = self.user

        # Mock subprocess Popen in views_git_http to simulate successful git-receive-pack execution
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.communicate.return_value = (b"Status: 200 OK\r\n\r\n0000", b"")

        with self.settings(REPOSITORIES_ROOT=self.temp_path):
            with patch("subprocess.Popen", return_value=mock_proc):
                response = git_http_backend(request, repo_name=self.repo_name, path="git-receive-pack")

            self.assertEqual(response.status_code, 200)
            # Working repo was automatically synchronized!
            self.assertTrue((Path(self.working_path) / "http_sync.txt").exists())
            self.assertEqual(
                (Path(self.working_path) / "http_sync.txt").read_text(encoding="utf-8"),
                "HTTP Push sync"
            )
