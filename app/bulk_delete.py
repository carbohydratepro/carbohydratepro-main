"""一括削除の共通ヘルパー。

各一覧画面の「選択モード → まとめて削除」から呼ばれる。
POST の JSON ボディ {"ids": [1, 2, 3]} を受け取り、ログインユーザーが所有する
対象だけを削除して件数を返す。
"""

from __future__ import annotations

import json

from django.db.models import Model
from django.http import HttpRequest, JsonResponse

from project.json_types import is_json_array, is_json_object
from project.request_types import signed_in_user

from .deletion import archive_and_delete_queryset


def _parse_ids(raw_ids: object) -> list[int] | None:
    """複数選択を一括で検証し、一件でも不正な場合は全体を拒否する。"""
    if not is_json_array(raw_ids):
        return None
    ids: list[int] = []
    for item in raw_ids:
        if isinstance(item, str) and item.isascii() and item.isdigit() and len(item) <= 19:
            item = int(item)
        if isinstance(item, bool) or not isinstance(item, int) or not 1 <= item <= 2**63 - 1:
            return None
        ids.append(item)
    return ids


def bulk_delete_response(request: HttpRequest, model: type[Model]) -> JsonResponse:
    """指定モデルの複数レコードを、所有者チェック付きで一括削除する。"""
    owner = signed_in_user(request)
    if request.method != "POST":
        return JsonResponse({"success": False, "error": "method_not_allowed"}, status=405)

    try:
        payload = json.loads(request.body or "{}")
        if not is_json_object(payload):
            raise ValueError("Expected an object")
    except ValueError, RecursionError:
        return JsonResponse({"success": False, "error": "invalid_json"}, status=400)

    ids = _parse_ids(payload.get("ids", []))
    if ids is None:
        return JsonResponse({"success": False, "error": "invalid_ids"}, status=400)
    if not ids:
        return JsonResponse({"success": True, "deleted": 0})

    queryset = model.objects.filter(user=owner, id__in=ids)
    deleted_count = archive_and_delete_queryset(queryset, owner)
    return JsonResponse({"success": True, "deleted": deleted_count})
