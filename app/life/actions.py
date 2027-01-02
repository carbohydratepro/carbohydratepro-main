"""Authenticated commands from the app bar and the home cards."""

from django import forms
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpRequest, JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.http import require_GET, require_POST

from app.expenses.models import Category, PaymentMethod
from app.memo.models import Memo
from app.panels import private_data
from project.request_types import signed_in_user

from .delivery import deliver, session_scope
from .entries import batch, mark, save_entry
from .presets import templates
from .responses import INVALID, error
from .search import search


@login_required
@private_data
@require_POST
@transaction.atomic
def action(request: HttpRequest) -> JsonResponse:
    """ホームからの操作を種類ごとの処理に振り分ける。"""
    if request.POST.get("owner") != str(request.user.pk):
        return error("アカウントを確認して再読み込みしてください。", 409)
    op = request.POST.get("op")
    if op == "batch":
        return deliver(request, batch)
    if op in ("templates", "template_save", "template_delete", "template_pin", "template_up"):
        return templates(request, op)
    if op == "create":
        return deliver(request, save_entry) if "submission" in request.POST else save_entry(request)
    handler = {"preview": _preview, "search": search, "options": _options, "mark": mark}.get(
        op or ""
    )
    return handler(request) if handler else error(INVALID)


def _preview(request: HttpRequest) -> JsonResponse:
    try:
        pk = forms.IntegerField(min_value=1, max_value=2**63 - 1).clean(request.POST.get("id"))
    except forms.ValidationError:
        return error(INVALID)
    row = Memo.objects.filter(user=request.user, pk=pk).values("title", "content").first()
    return JsonResponse(row) if row else error(INVALID, 404)


def _options(request: HttpRequest) -> JsonResponse:
    return JsonResponse(
        {
            "categories": list(
                Category.objects.filter(user=request.user, hidden=False).values_list("pk", "name")
            ),
            "payments": list(
                PaymentMethod.objects.filter(user=request.user, hidden=False).values_list(
                    "pk", "name"
                )
            ),
        }
    )


@login_required
@private_data
@require_GET
def reconnect(request: HttpRequest) -> JsonResponse:
    """Only disclose the destination of offline drafts to the same-origin shell."""
    if (
        request.headers.get("X-Life-Resume") != "1"
        or request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
    ):
        return JsonResponse({"error": "再接続してください。"}, status=403)
    return JsonResponse(
        {
            "owner": str(request.user.pk),
            "name": signed_in_user(request).username,
            "binding": session_scope(request, "binding"),
            "csrf": get_token(request),
            "categories": list(
                Category.objects.filter(user=request.user, hidden=False).values_list("pk", "name")
            ),
            "payments": list(
                PaymentMethod.objects.filter(user=request.user, hidden=False).values_list(
                    "pk", "name"
                )
            ),
        }
    )
