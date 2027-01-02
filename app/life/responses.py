"""共通の入力エラー応答。"""

from django.http import JsonResponse

INVALID = "対象が見つかりません。画面を更新してください。"


def error(message: str, status: int = 400) -> JsonResponse:
    """入力の問題を画面に返す。"""
    return JsonResponse({"error": message}, status=status)
