import os
import subprocess
from django.conf import settings
from django.http import HttpResponse, StreamingHttpResponse
from django.views.decorators.csrf import csrf_exempt

@csrf_exempt
def git_http_backend(request, repo_name, path="", username=None):
    """
    A Django view that wraps git-http-backend to serve Git over HTTP.
    This enables `git clone`, `git push`, and `git pull` from the terminal.
    """
    # Prevent path traversal attacks
    if ".." in repo_name or "/" in repo_name or "\\" in repo_name:
        return HttpResponse("Invalid repository name", status=400)

    # Ensure repository is within REPOSITORIES_ROOT
    repositories_root = settings.REPOSITORIES_ROOT.resolve()
    repo_dir = (settings.REPOSITORIES_ROOT / f"{repo_name}.git").resolve()

    try:
        if not repo_dir.is_relative_to(repositories_root):
            return HttpResponse("Access denied", status=403)
    except AttributeError:
        if not str(repo_dir).startswith(str(repositories_root)):
            return HttpResponse("Access denied", status=403)

    if not repo_dir.exists():
        return HttpResponse("Repository not found", status=404)

    # Ensure http.receivepack=true is configured on the bare repo
    try:
        from .services.git_service import GitService
        GitService.enable_http_receivepack(repo_dir)
    except Exception:
        pass

    # Set up environment variables required by git-http-backend
    env = os.environ.copy()
    env["GIT_PROJECT_ROOT"] = str(settings.REPOSITORIES_ROOT)
    env["GIT_HTTP_EXPORT_ALL"] = "1"
    env["REQUEST_METHOD"] = request.method
    env["PATH_INFO"] = f"/{repo_name}.git/{path}" if path else f"/{repo_name}.git"
    if request.META.get("QUERY_STRING"):
        env["QUERY_STRING"] = request.META["QUERY_STRING"]
    env["CONTENT_TYPE"] = request.META.get("CONTENT_TYPE", "")
    env["REMOTE_ADDR"] = request.META.get("REMOTE_ADDR", "127.0.0.1")
    env["REMOTE_USER"] = request.user.username if (hasattr(request, "user") and request.user.is_authenticated) else "devlan"
    if "HTTP_GIT_PROTOCOL" in request.META:
        env["GIT_PROTOCOL"] = request.META["HTTP_GIT_PROTOCOL"]

    # We run the git-http-backend command
    try:
        proc = subprocess.Popen(
            ["git", "http-backend"],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except FileNotFoundError:
        return HttpResponse("Git is not installed or not in PATH", status=500)

    # Write request body to process stdin
    stdout_data, stderr_data = proc.communicate(input=request.body)

    if proc.returncode != 0:
        return HttpResponse(f"Git error: {stderr_data.decode()}", status=500)

    # git-http-backend returns HTTP headers followed by a blank line, then the body.
    if b"\r\n\r\n" in stdout_data:
        head, body = stdout_data.split(b"\r\n\r\n", 1)
    elif b"\n\n" in stdout_data:
        head, body = stdout_data.split(b"\n\n", 1)
    else:
        head, body = stdout_data, b""
    
    headers = head.decode(errors="replace").splitlines()
    response = HttpResponse(body)
    
    # Apply headers returned by Git
    for header in headers:
        if ":" in header:
            key, val = header.split(":", 1)
            key_clean = key.strip()
            val_clean = val.strip()
            if key_clean.lower() == "status":
                try:
                    response.status_code = int(val_clean.split()[0])
                except (ValueError, IndexError):
                    pass
            else:
                response[key_clean] = val_clean

    # Sync working repository if a successful push occurred
    is_push = request.method == "POST" and ("git-receive-pack" in path or request.META.get("QUERY_STRING", "").find("git-receive-pack") != -1)
    if proc.returncode == 0 and response.status_code < 400 and is_push:
        from .models import Repository
        from .services.sync_service import RepositorySyncService
        import logging

        logger = logging.getLogger("devlan.repo.git_http")
        try:
            # 1. Resolve repo by exact bare_path first
            repo_obj = Repository.objects.filter(bare_path=str(repo_dir)).first()
            if not repo_obj:
                repo_obj = Repository.objects.filter(bare_path__iexact=str(repo_dir)).first()

            # 2. Fallback to name and username/owner
            if not repo_obj:
                if username:
                    repo_obj = Repository.objects.filter(name=repo_name, owner__username=username).first()
                if not repo_obj:
                    repo_obj = Repository.objects.filter(name=repo_name).first()

            if repo_obj:
                logger.info(f"[GitHTTP] Push completed successfully for repo {repo_obj.name} (id={repo_obj.id}). Triggering immediate synchronization.")
                sync_result = RepositorySyncService.sync_working_repository(repo_obj.id)
                logger.info(f"[GitHTTP] Sync result for repo {repo_obj.id}: {sync_result.status}")
            else:
                logger.warning(f"[GitHTTP] Push succeeded but repository record not found for {repo_name} at {repo_dir}")
        except Exception as e:
            logger.error(f"[GitHTTP] Error during post-push synchronization for {repo_name}: {e}", exc_info=True)

    return response
