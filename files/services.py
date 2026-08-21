from pathlib import Path
import shutil

from django.shortcuts import get_object_or_404

from repo.models import Repository


class FileService:

    @staticmethod
    def get_repository_path(repository_id):
        repository = get_object_or_404(Repository, id=repository_id)
        return Path(repository.working_path)

    @staticmethod
    def get_absolute_path(repository_id, relative_path=""):
        root = FileService.get_repository_path(repository_id)
        absolute_path = (root / relative_path).resolve()

        # Prevent directory traversal
        if root.resolve() not in absolute_path.parents and absolute_path != root.resolve():
            raise ValueError("Invalid path.")

        return absolute_path

    @staticmethod
    def get_tree(repository_id):
        root = FileService.get_repository_path(repository_id)

        def build_tree(path):
            node = {
                "name": path.name,
                "type": "folder" if path.is_dir() else "file",
            }

            if path.is_dir():
                children = sorted(
                    [child for child in path.iterdir() if child.name != '.git'],
                    key=lambda x: (x.is_file(), x.name.lower())
                )
                node["children"] = [build_tree(child) for child in children]

            return node

        return build_tree(root)

    @staticmethod
    def read_file(repository_id, relative_path):
        file_path = FileService.get_absolute_path(repository_id, relative_path)

        if not file_path.exists():
            raise FileNotFoundError("File not found.")

        if not file_path.is_file():
            raise IsADirectoryError("Path is not a file.")

        return file_path.read_text(encoding="utf-8")

    @staticmethod
    def save_file(repository_id, relative_path, content):
        file_path = FileService.get_absolute_path(repository_id, relative_path)

        if not file_path.exists():
            raise FileNotFoundError("File not found.")

        file_path.write_text(content, encoding="utf-8")

    @staticmethod
    def create_file(repository_id, directory, filename):
        folder = FileService.get_absolute_path(repository_id, directory)
        folder.mkdir(parents=True, exist_ok=True)

        file_path = folder / filename

        if file_path.exists():
            raise FileExistsError("File already exists.")

        file_path.touch()

    @staticmethod
    def create_folder(repository_id, directory, folder_name):
        folder = FileService.get_absolute_path(repository_id, directory)
        new_folder = folder / folder_name

        if new_folder.exists():
            raise FileExistsError("Folder already exists.")

        new_folder.mkdir(parents=True)

    @staticmethod
    def rename(repository_id, old_path, new_name):
        path = FileService.get_absolute_path(repository_id, old_path)

        if not path.exists():
            raise FileNotFoundError("Path not found.")

        path.rename(path.parent / new_name)

    @staticmethod
    def delete(repository_id, relative_path):
        path = FileService.get_absolute_path(repository_id, relative_path)

        if not path.exists():
            raise FileNotFoundError("Path not found.")

        if path.is_file():
            path.unlink()
        else:
            shutil.rmtree(path)