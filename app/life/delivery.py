"""登録の再送と二重処理の防止。"""

from collections.abc import Callable
from datetime import timedelta
from uuid import UUID

from django.http import HttpRequest, JsonResponse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from app.models import DeliveryReceipt
from project.request_types import signed_in_user


def session_scope(request: HttpRequest, use: str) -> str:
    """登録の用途とセッションを区別する。"""
    if not request.user.is_authenticated or not request.session.session_key:
        return ""
    value = f"{request.user.pk}:{request.session.session_key}"
    return salted_hmac("life.quick." + use, value, algorithm="sha256").hexdigest()


def recovery_scope(request: HttpRequest, use: str) -> str:
    """Allow only the logged-in owner to reopen encrypted drafts on this browser."""
    if not request.user.is_authenticated or not request.session.session_key:
        return ""
    identity = f"{request.user.pk}:{signed_in_user(request).created_at}"
    return salted_hmac("life.recovery.v1." + use, identity, algorithm="sha256").hexdigest()


def deliver(request: HttpRequest, write: Callable[[HttpRequest], JsonResponse]) -> JsonResponse:
    # The caller wraps the receipt and the insert in one atomic transaction.
    """同じ送信の再試行による重複登録を防ぐ。"""
    scope = session_scope(request, "binding")
    if not scope or not constant_time_compare(scope, request.POST.get("binding", "")):
        return JsonResponse(
            {"error": "ログイン状態が変わりました。再読み込みしてください。"}, status=409
        )
    try:
        key = UUID(request.POST.get("submission", ""))
    except ValueError:
        return JsonResponse({"error": "送信番号を確認してください。"}, status=400)
    receipts = DeliveryReceipt.objects.filter(user=request.user)
    receipt, created = receipts.get_or_create(key=key, defaults={"user": request.user})
    if not created:
        return JsonResponse({"saved": True, "replayed": True})
    result = write(request)
    if result.status_code != 200:
        receipt.delete()
    else:
        receipts.filter(created__lt=timezone.now() - timedelta(days=30)).delete()
    return result
