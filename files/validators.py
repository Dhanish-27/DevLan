import re
from pathlib import PurePath

from rest_framework import serializers


INVALID_FILENAME_CHARS = r'[<>:"/\\|?*\x00-\x1F]'


def validate_filename(filename: str) -> str:
    """
    Validate a file or folder name.
    """

    filename = filename.strip()

    if not filename:
        raise serializers.ValidationError("Filename cannot be empty.")

    if filename in {".", ".."}:
        raise serializers.ValidationError("Invalid filename.")

    if re.search(INVALID_FILENAME_CHARS, filename):
        raise serializers.ValidationError(
            "Filename contains invalid characters."
        )

    return filename


def validate_relative_path(path: str) -> str:
    """
    Validate that the path is relative and does not
    contain directory traversal.
    """

    path = path.strip()

    pure_path = PurePath(path)

    if pure_path.is_absolute():
        raise serializers.ValidationError(
            "Absolute paths are not allowed."
        )

    if ".." in pure_path.parts:
        raise serializers.ValidationError(
            "Directory traversal is not allowed."
        )

    return path


def validate_file_extension(filename: str, allowed_extensions=None) -> str:
    """
    Validate file extension.
    """

    if allowed_extensions is None:
        return filename

    extension = "." + filename.split(".")[-1] if "." in filename else ""

    if extension.lower() not in allowed_extensions:
        raise serializers.ValidationError(
            f"Allowed extensions: {', '.join(allowed_extensions)}"
        )

    return filename