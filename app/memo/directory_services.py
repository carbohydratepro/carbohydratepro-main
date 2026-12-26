"""所有者単位で階層操作を直列化し、循環・上書き・部分コピーを防ぐ。"""
from __future__ import annotations

from typing import TYPE_CHECKING
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction

from .directories import descendants, folder_path
from .models import Memo, MemoFolder

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser


@transaction.atomic
def change_directory(
    user: AbstractBaseUser, *, kind: str, object_id: int | None,
    action: str, name: str, destination_id: str,
) -> Memo | MemoFolder:
    if kind not in ('folder', 'memo') or action not in ('create', 'edit', 'copy'):
        raise ValidationError('未対応の操作です。')
    if action == 'create' and kind != 'folder':
        raise ValidationError('未対応の操作です。')
    get_user_model().objects.select_for_update().get(pk=user.pk)
    folders = list(MemoFolder.objects.filter(user=user))
    destination = next((item for item in folders if str(item.pk) == destination_id), None)
    if destination_id and destination is None:
        raise ValidationError('保存先が見つかりません。')
    model = MemoFolder if kind == 'folder' else Memo
    source = model.objects.get(pk=object_id, user=user) if object_id else None
    if action != 'create' and source is None:
        raise ValidationError('対象が見つかりません。')
    subtree = descendants(source, folders) if kind == 'folder' and source else []
    if destination and any(item.pk == destination.pk for item in subtree):
        raise ValidationError('自分自身や配下のフォルダーには移動・複製できません。')
    if kind == 'folder':
        siblings = MemoFolder.objects.filter(user=user, parent=destination, name=name)
        if action == 'edit' and source:
            siblings = siblings.exclude(pk=source.pk)
        if siblings.exists():
            raise ValidationError('保存先に同じ名前のフォルダーがあります。名前を変更してください。')
        depth = len(folder_path(destination, folders)) if destination else 0
        height = max((len(folder_path(item, subtree)) for item in subtree), default=1)
        if depth + height > 32:
            raise ValidationError('フォルダーは32階層まで作成できます。')
    if action == 'create':
        return MemoFolder.objects.create(user=user, name=name, parent=destination)
    if action == 'edit':
        if kind == 'folder':
            source.name, source.parent = name, destination
        else:
            source.title, source.folder = name, destination
        source.save()
        return source
    if kind == 'memo':
        return Memo.objects.create(user=user, title=name, folder=destination, memo_type=source.memo_type,
                                   content=source.content, is_favorite=source.is_favorite)
    copied = {}
    for folder in subtree:
        copied[folder.pk] = MemoFolder.objects.create(
            user=user, name=name if folder.pk == source.pk else folder.name,
            parent=destination if folder.pk == source.pk else copied[folder.parent_id],
        )
    for memo in Memo.objects.filter(user=user, folder_id__in=copied).iterator():
        Memo.objects.create(user=user, title=memo.title, folder=copied[memo.folder_id],
                            memo_type_id=memo.memo_type_id, content=memo.content, is_favorite=memo.is_favorite)
    return copied[source.pk]
