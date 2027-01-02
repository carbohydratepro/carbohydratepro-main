"""所有者単位で階層操作を直列化し、循環・上書き・部分コピーを防ぐ。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction

from .directories import descendants, folder_path
from .models import Memo, MemoFolder

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser


@dataclass(frozen=True, slots=True, kw_only=True)
class DirectoryChange:
    """検証済みフォームから受け取るフォルダー操作の指定。"""

    kind: str
    object_id: int | None
    action: str
    name: str
    destination_id: str

    def validate(self) -> None:
        """対象と操作の組み合わせを検証する。"""
        if self.kind not in ("folder", "memo") or self.action not in ("create", "edit", "copy"):
            raise ValidationError("未対応の操作です。")
        if self.action == "create":
            if self.kind != "folder" or self.object_id is not None:
                raise ValidationError("未対応の操作です。")
        elif self.object_id is None:
            raise ValidationError("対象が見つかりません。")


@transaction.atomic
def change_directory(user: AbstractBaseUser, change: DirectoryChange) -> Memo | MemoFolder:
    """移動または複製の前に所有者と階層の制約を検証する。"""
    change.validate()
    action, name = change.action, change.name
    get_user_model().objects.select_for_update().get(pk=user.pk)
    folders = list(MemoFolder.objects.filter(user=user))
    destination = next((item for item in folders if str(item.pk) == change.destination_id), None)
    if change.destination_id and destination is None:
        raise ValidationError("保存先が見つかりません。")
    model = MemoFolder if change.kind == "folder" else Memo
    source = model.objects.get(pk=change.object_id, user=user) if change.object_id else None
    subtree = descendants(source, folders) if isinstance(source, MemoFolder) else []
    if destination and any(item.pk == destination.pk for item in subtree):
        raise ValidationError("自分自身や配下のフォルダーには移動・複製できません。")
    if change.kind == "folder":
        siblings = MemoFolder.objects.filter(user=user, parent=destination, name=name)
        if action == "edit" and source:
            siblings = siblings.exclude(pk=source.pk)
        if siblings.exists():
            raise ValidationError(
                "保存先に同じ名前のフォルダーがあります。名前を変更してください。"
            )
        depth = len(folder_path(destination, folders)) if destination else 0
        height = max((len(folder_path(item, subtree)) for item in subtree), default=1)
        if depth + height > 32:
            raise ValidationError("フォルダーは32階層まで作成できます。")
    if action == "create":
        return MemoFolder.objects.create(user=user, name=name, parent=destination)
    if source is None:
        raise ValidationError("対象が見つかりません。")
    if action == "edit":
        if isinstance(source, MemoFolder):
            source.name, source.parent = name, destination
        else:
            source.title, source.folder = name, destination
        source.save()
        return source
    if isinstance(source, Memo):
        return Memo.objects.create(
            user=user,
            title=name,
            folder=destination,
            memo_type=source.memo_type,
            content=source.content,
            is_favorite=source.is_favorite,
        )
    return _copy_tree(user, source, subtree, destination, name)


def _copy_tree(
    user: AbstractBaseUser,
    source: MemoFolder,
    subtree: list[MemoFolder],
    destination: MemoFolder | None,
    name: str,
) -> MemoFolder:
    """親から順に複製し、新しい親のIDにメモを割り当てる。"""
    copied: dict[int, MemoFolder] = {}
    for folder in subtree:
        parent = destination
        if folder.pk != source.pk:
            if folder.parent_id is None or folder.parent_id not in copied:
                raise ValidationError("コピー元の階層を確認できません。")
            parent = copied[folder.parent_id]
        copied[folder.pk] = MemoFolder.objects.create(
            user=user,
            name=name if folder.pk == source.pk else folder.name,
            parent=parent,
        )
    for memo in Memo.objects.filter(user=user, folder_id__in=copied).iterator():
        if memo.folder_id is None:
            raise ValidationError("メモのコピー元を確認できません。")
        Memo.objects.create(
            user=user,
            title=memo.title,
            folder=copied[memo.folder_id],
            memo_type_id=memo.memo_type_id,
            content=memo.content,
            is_favorite=memo.is_favorite,
        )
    return copied[source.pk]
