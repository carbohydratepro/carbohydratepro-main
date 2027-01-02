"""メモ本体と保存先のデータ構造。"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from django.conf import settings
from django.db import models

from app.dated_content import DatedContent

if TYPE_CHECKING:
    from auth_app.models import CustomUser


class MemoType(models.Model):
    """共通または個人用のメモ分類。"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser | None, CustomUser | None]
        user_id: int | None
        id: int
        memos: models.Manager[Memo]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="memo_types",
        null=True,
        blank=True,
    )
    name: models.CharField[str, str] = models.CharField(max_length=50)
    color: models.CharField[str, str] = models.CharField(max_length=7, default="#6c757d")

    class Meta:
        unique_together = ("user", "name")
        ordering: ClassVar[list[str]] = ["name"]

    def __str__(self) -> str:
        return self.name


class MemoFolder(models.Model):
    """メモの保存先と親子関係。"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int
        parent: models.ForeignKey[MemoFolder | None, MemoFolder | None]
        parent_id: int | None

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memo_folders"
    )
    name: models.CharField[str, str] = models.CharField(max_length=100, verbose_name="フォルダー名")
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.CASCADE, related_name="children"
    )

    class Meta:
        ordering: ClassVar[list[str]] = ["name", "pk"]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(
                fields=["user", "parent", "name"], name="memo_folder_sibling_name"
            ),
            models.UniqueConstraint(
                fields=["user", "name"],
                condition=models.Q(parent__isnull=True),
                name="memo_folder_root_name",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class Memo(DatedContent):
    """本文と分類を持つ利用者のメモ。"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int
        folder: models.ForeignKey[MemoFolder | None, MemoFolder | None]
        folder_id: int | None
        memo_type: models.ForeignKey[MemoType, MemoType]
        memo_type_id: int
        id: int
        unchanged: bool

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memos"
    )
    title: models.CharField[str, str] = models.CharField(max_length=200, verbose_name="タイトル")
    folder = models.ForeignKey(
        MemoFolder,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="memos",
        verbose_name="フォルダー",
    )
    memo_type = models.ForeignKey(
        MemoType, on_delete=models.PROTECT, related_name="memos", verbose_name="種別"
    )
    content: models.TextField[str, str] = models.TextField(verbose_name="詳細", blank=True)
    is_favorite: models.BooleanField[bool, bool] = models.BooleanField(
        default=False, verbose_name="お気に入り"
    )

    class Meta(DatedContent.Meta):
        ordering: ClassVar[list[str]] = ["-is_favorite", "-updated_date"]

    def __str__(self) -> str:
        return f"{self.title} - {self.memo_type.name}"
