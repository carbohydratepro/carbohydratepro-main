"""フォルダー階層の取得。所有者で絞った一括取得から経路を組み立てる。"""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING

from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse

from .models import MemoFolder

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser


def owned_folder(user: AbstractBaseUser, value: str) -> MemoFolder:
    """本人の所有範囲で指定フォルダーを取得する。"""
    if not value.isascii() or not value.isdecimal() or len(value) > 18:
        raise Http404
    return get_object_or_404(MemoFolder, pk=int(value), user=user)


def descendants(folder: MemoFolder, folders: list[MemoFolder]) -> list[MemoFolder]:
    """選択した親から順に配下のフォルダーを列挙する。"""
    children: dict[int | None, list[MemoFolder]] = {}
    for item in folders:
        children.setdefault(item.parent_id, []).append(item)
    queue = deque([folder])
    result: list[MemoFolder] = []
    seen: set[int] = set()
    while queue:
        item = queue.popleft()
        if item.pk in seen:
            continue
        seen.add(item.pk)
        result.append(item)
        queue.extend(children.get(item.pk, []))
    return result


def folder_path(folder: MemoFolder | None, folders: list[MemoFolder]) -> list[MemoFolder]:
    """ルートから現在地までの階層を組み立てる。"""
    by_id = {item.pk: item for item in folders}
    path: list[MemoFolder] = []
    seen: set[int] = set()
    while folder and folder.pk not in seen:
        seen.add(folder.pk)
        path.append(folder)
        folder = by_id.get(folder.parent_id)
    return list(reversed(path))


def folder_choices(folders: list[MemoFolder]) -> list[tuple[str, str]]:
    """階層を区別できる移動先の選択肢を作る。"""
    return [
        ("", "メモ（ルート）"),
        *sorted(
            [
                (str(item.pk), " / ".join(part.name for part in folder_path(item, folders)))
                for item in folders
            ],
            key=lambda pair: pair[1],
        ),
    ]


def folder_url(folder_id: int | None) -> str:
    """現在地を保持する一覧URLを作る。"""
    return reverse("memo_list") + (f"?folder={folder_id}" if folder_id else "")
