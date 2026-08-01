from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import (
    FileTreeSerializer,
    FileContentSerializer,
    SaveFileSerializer,
    CreateFileSerializer,
    CreateFolderSerializer,
    RenameSerializer,
    DeleteSerializer,
)
from .services import FileService


class FileTreeView(APIView):
    def get(self, request):
        serializer = FileTreeSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)

        tree = FileService.get_tree(
            serializer.validated_data["repository_id"]
        )

        return Response(tree, status=status.HTTP_200_OK)


class FileContentView(APIView):
    def get(self, request):
        serializer = FileContentSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)

        content = FileService.read_file(
            serializer.validated_data["repository_id"],
            serializer.validated_data["path"],
        )

        return Response(
            {
                "path": serializer.validated_data["path"],
                "content": content,
            },
            status=status.HTTP_200_OK,
        )


class SaveFileView(APIView):
    def put(self, request):
        serializer = SaveFileSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        FileService.save_file(
            serializer.validated_data["repository_id"],
            serializer.validated_data["path"],
            serializer.validated_data["content"],
        )

        return Response(
            {"message": "File saved successfully."},
            status=status.HTTP_200_OK,
        )


class CreateFileView(APIView):
    def post(self, request):
        serializer = CreateFileSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        FileService.create_file(
            serializer.validated_data["repository_id"],
            serializer.validated_data["directory"],
            serializer.validated_data["name"],
        )

        return Response(
            {"message": "File created successfully."},
            status=status.HTTP_201_CREATED,
        )


class CreateFolderView(APIView):
    def post(self, request):
        serializer = CreateFolderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        FileService.create_folder(
            serializer.validated_data["repository_id"],
            serializer.validated_data["directory"],
            serializer.validated_data["name"],
        )

        return Response(
            {"message": "Folder created successfully."},
            status=status.HTTP_201_CREATED,
        )


class RenameView(APIView):
    def put(self, request):
        serializer = RenameSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        FileService.rename(
            serializer.validated_data["repository_id"],
            serializer.validated_data["old_path"],
            serializer.validated_data["new_name"],
        )

        return Response(
            {"message": "Renamed successfully."},
            status=status.HTTP_200_OK,
        )


class DeleteView(APIView):
    def delete(self, request):
        serializer = DeleteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        FileService.delete(
            serializer.validated_data["repository_id"],
            serializer.validated_data["path"],
        )

        return Response(
            {"message": "Deleted successfully."},
            status=status.HTTP_200_OK,
        )