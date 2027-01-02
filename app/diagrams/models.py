"""図面と読み込み回数の保存形式。"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import TYPE_CHECKING, ClassVar
from uuid import UUID

from django.conf import settings
from django.db import models

if TYPE_CHECKING:
    from auth_app.models import CustomUser


class Diagram(models.Model):
    """利用者の図面と保存した版。"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int

    # ごみ箱は他の機能と同じ数値主キーを使用。URLには公開用UUIDだけを使用する。
    public_id: models.UUIDField[str | UUID, UUID] = models.UUIDField(
        default=uuid.uuid4, unique=True, editable=False
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="diagrams"
    )
    title: models.CharField[str, str] = models.CharField(max_length=100)
    document: models.JSONField[dict[str, object], dict[str, object]] = models.JSONField()
    revision: models.PositiveBigIntegerField[int, int] = models.PositiveBigIntegerField(default=1)
    created_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        auto_now_add=True
    )
    updated_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(auto_now=True)

    class Meta:
        ordering: ClassVar[list[str]] = ["-updated_at", "-pk"]
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["user", "-updated_at"], name="workspace_recent")
        ]

    def __str__(self) -> str:
        return self.title


class DiagramImportWindow(models.Model):
    """利用者別に読み込み回数を集計する時間枠。"""

    if TYPE_CHECKING:
        user: models.OneToOneField[CustomUser, CustomUser]
        user_id: int

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    started_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField()
    attempts: models.PositiveSmallIntegerField[int, int] = models.PositiveSmallIntegerField(
        default=0
    )

    def __str__(self) -> str:
        return f"取込枠 #{self.pk}"
