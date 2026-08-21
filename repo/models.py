from django.conf import settings
from django.db import models


class Repository(models.Model):
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)

    # Absolute path to the bare Git repository on the server
    bare_path = models.CharField(max_length=500, unique=True)
    working_path = models.CharField(max_length=500, unique=True)

    # Default branch (main/master)
    default_branch = models.CharField(max_length=100, default="main")

    # Owner of the repository
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="repositories"
    )

    # UI related
    is_favorite = models.BooleanField(default=False)

    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "Repository"
        verbose_name_plural = "Repositories"

    def __str__(self):
        return self.name