"""フォルダー階層の取得。所有者で絞った一括取得から経路を組み立てる。"""
from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING
from django.http import Http404
from django.shortcuts import get_object_or_404

from .models import MemoFolder

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser


def owned_folder(user: AbstractBaseUser, value: str) -> MemoFolder:
    if not value.isascii() or not value.isdecimal() or len(value) > 18:
        raise Http404
    return get_object_or_404(MemoFolder, pk=int(value), user=user)


def descendants(folder: MemoFolder, folders: list[MemoFolder]) -> list[MemoFolder]:
    children: dict[int | None, list[MemoFolder]] = {}
    for item in folders:
        children.setdefault(item.parent_id, []).append(item)
    queue = deque([folder])
    result = []
    seen = set()
    while queue:
        item = queue.popleft()
        if item.pk in seen:
            continue
        seen.add(item.pk)
        result.append(item)
        queue.extend(children.get(item.pk, []))
    return result


def folder_path(folder: MemoFolder | None, folders: list[MemoFolder]) -> list[MemoFolder]:
    by_id = {item.pk: item for item in folders}
    path = []
    seen = set()
    while folder and folder.pk not in seen:
        seen.add(folder.pk)
        path.append(folder)
        folder = by_id.get(folder.parent_id)
    return list(reversed(path))


def folder_choices(folders: list[MemoFolder]) -> list[tuple[str, str]]:
    return [('', 'メモ（ルート）')] + sorted(
        [(str(item.pk), ' / '.join(part.name for part in folder_path(item, folders))) for item in folders],
        key=lambda pair: pair[1],
    )
