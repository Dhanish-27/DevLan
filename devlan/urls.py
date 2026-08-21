"""
URL configuration for devlan project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path,include
from repo.views_git_http import git_http_backend

urlpatterns = [
    path('admin/', admin.site.urls),
    path("api/accounts/",include("accounts.urls")),
    path("api/repositories/", include("repo.urls")),
    path("api/files/", include("files.urls")),
    # Git Smart HTTP routes
    path("git/<str:repo_name>.git/<path:path>", git_http_backend),
    path("git/<str:repo_name>.git", git_http_backend, kwargs={"path": ""}),
    path("git/<str:username>/<str:repo_name>.git/<path:path>", git_http_backend),
    path("git/<str:username>/<str:repo_name>.git", git_http_backend, kwargs={"path": ""}),
]
