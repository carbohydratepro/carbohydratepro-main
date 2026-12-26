import uuid

from django.conf import settings
from django.db import models


class Diagram(models.Model):
    # ごみ箱は他の機能と同じ数値主キーを使用。URLには公開用UUIDだけを使用する。
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="diagrams")
    title = models.CharField(max_length=100)
    document = models.JSONField()
    revision = models.PositiveBigIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-pk"]
        indexes = [models.Index(fields=["user", "-updated_at"], name="workspace_recent")]


class DiagramImportWindow(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    started_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
