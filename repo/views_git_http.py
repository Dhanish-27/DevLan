import os
import subprocess
from django.conf import settings
from django.http import HttpResponse, StreamingHttpResponse
from django.views.decorators.csrf import csrf_exempt

@csrf_exempt
def git_http_backend(request, username, repo_name, path):
    """
    A Django view that wraps git-http-backend to serve Git over HTTP.
    This enables `git clone`, `git push`, and `git pull` from the terminal.
    """
    # The actual repo path on the server
    # Expected format on server: repositories/RepoName.git
    repo_dir = settings.REPOSITORIES_ROOT / f"{repo_name}.git"

    if not repo_dir.exists():
        return HttpResponse("Repository not found", status=404)

    # Set up environment variables required by git-http-backend
    env = os.environ.copy()
    env["GIT_PROJECT_ROOT"] = str(settings.REPOSITORIES_ROOT)
    env["GIT_HTTP_EXPORT_ALL"] = "1"
    env["REQUEST_METHOD"] = request.method
    env["PATH_INFO"] = f"/{repo_name}.git/{path}"
    if request.META.get("QUERY_STRING"):
        env["QUERY_STRING"] = request.META["QUERY_STRING"]
    env["CONTENT_TYPE"] = request.META.get("CONTENT_TYPE", "")
    
    # We run the git-http-backend command
    # git http-backend is usually available in the PATH if git is installed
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
    # We need to parse this to construct a Django response.
    # Note: On Windows, lines might end with \r\n
    head, body = stdout_data.split(b"\r\n\r\n", 1) if b"\r\n\r\n" in stdout_data else stdout_data.split(b"\n\n", 1)
    
    headers = head.decode().splitlines()
    response = HttpResponse(body)
    
    # Apply headers returned by Git
    for header in headers:
        if ":" in header:
            key, val = header.split(":", 1)
            response[key.strip()] = val.strip()

    return response
