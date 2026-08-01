from django.urls import path

from .views import (
    FileTreeView,
    FileContentView,
    SaveFileView,
    CreateFileView,
    CreateFolderView,
    RenameView,
    DeleteView,
)

app_name = "files"

urlpatterns = [
    # Directory Tree
    path("tree/", FileTreeView.as_view(), name="tree"),

    # File Content
    path("content/", FileContentView.as_view(), name="content"),
    path("save/", SaveFileView.as_view(), name="save"),

    # File & Folder Operations
    path("create-file/", CreateFileView.as_view(), name="create-file"),
    path("create-folder/", CreateFolderView.as_view(), name="create-folder"),
    path("rename/", RenameView.as_view(), name="rename"),
    path("delete/", DeleteView.as_view(), name="delete"),
]