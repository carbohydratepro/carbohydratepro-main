"""メモとフォルダーの混在選択を、所有者単位・重複なしで削除する。"""

import json

from django.contrib.auth import get_user_model
from django.db import transaction
from django.http import HttpRequest, JsonResponse

from app.deletion import archive_and_delete
from project.json_types import is_json_array, is_json_object
from project.request_types import signed_in_user

from .directories import descendants
from .models import Memo, MemoFolder


def _selected_ids(body: bytes) -> tuple[set[int], set[int]]:
    """メモとフォルダーのIDを振り分け、重複を取り除く。"""
    payload: object = json.loads(body)
    ids = payload.get("ids") if is_json_object(payload) else None
    if not is_json_array(ids) or len(ids) > 1000:
        raise ValueError
    memo_ids: set[int] = set()
    folder_ids: set[int] = set()
    for value in ids:
        value = str(value)
        is_folder = value.startswith("folder:")
        number = value[7:] if is_folder else value
        if not number.isascii() or not number.isdecimal() or len(number) > 18:
            raise ValueError
        (folder_ids if is_folder else memo_ids).add(int(number))
    return memo_ids, folder_ids


def bulk_delete_entries(request: HttpRequest) -> JsonResponse:
    """重複して選択した親子を一度だけ削除する。"""
    owner = signed_in_user(request)
    if request.method != "POST":
        return JsonResponse({"success": False}, status=405)
    try:
        memo_ids, folder_ids = _selected_ids(request.body)
    except ValueError, TypeError:
        return JsonResponse({"success": False, "error": "invalid_ids"}, status=400)
    with transaction.atomic():
        # 同じユーザーの移動・削除と直列化し、親子の二重アーカイブを避ける。
        get_user_model().objects.select_for_update().get(pk=owner.pk)
        folders = list(MemoFolder.objects.filter(user=owner))
        selected = [folder for folder in folders if folder.pk in folder_ids]
        covered = {
            child.pk
            for folder in selected
            for child in descendants(folder, folders)
            if child.pk != folder.pk
        }
        roots = [folder for folder in selected if folder.pk not in covered]
        deleted = 0
        for folder in roots:
            archive_and_delete(folder, owner)
            deleted += 1
        for memo in Memo.objects.filter(user=owner, pk__in=memo_ids):
            archive_and_delete(memo, owner)
            deleted += 1
    return JsonResponse({"success": True, "deleted": deleted})
