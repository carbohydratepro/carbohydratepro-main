"""Bounded edit history with owner-only, non-destructive recovery."""

import json
from datetime import datetime, timedelta
from uuid import UUID

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from app.diagrams.services import create_diagram, lock_owner
from app.diagrams.validation import Invalid, validate
from app.models import Diagram, EditHistory, Memo
from app.panels import private_data
from project.json_types import is_json_array, is_json_object
from project.request_types import signed_in_user

COUNT = 20
CAP = 5 * 1024 * 1024
DAYS = 30


def since() -> datetime:
    """履歴を保持する期間の開始点を求める。"""
    return timezone.now() - timedelta(days=DAYS)


def payload(obj: Memo | Diagram) -> dict[str, object]:
    """選択した版の表示用データを組み立てる。"""
    if isinstance(obj, Memo):
        return {"title": obj.title, "content": obj.content}
    return obj.document


def remember(obj: Memo | Diagram, before: dict[str, object]) -> None:
    """Call under the parent row lock. Do not retain unrelated metadata."""
    if before == payload(obj):
        return
    scope = {"memo": obj} if isinstance(obj, Memo) else {"diagram": obj}
    size = len(json.dumps(before, ensure_ascii=False).encode())
    if size > CAP:
        return
    rows = EditHistory.objects.filter(**scope)
    rows.create(**scope, data=before, size=size)
    keep: list[int] = []
    total = 0
    for pk, length in rows.filter(saved__gte=since()).values_list("pk", "size")[:COUNT]:
        if total + length > CAP:
            break
        total += length
        keep.append(pk)
    rows.exclude(pk__in=keep).delete()


def _items(version: dict[str, object]) -> dict[str, dict[str, object]]:
    items = version.get("items")
    if not is_json_array(items):
        return {}
    return {
        key: item
        for item in items
        if is_json_object(item) and isinstance(key := item.get("id"), str)
    }


def _summary(memo: bool, previous: object, current: dict[str, object]) -> str:
    summary = ""
    if is_json_object(previous) and previous:
        if memo:
            old_text, new_text = previous.get("content"), current.get("content")
            if not isinstance(old_text, str) or not isinstance(new_text, str):
                return ""
            summary = f"本文 {len(old_text):,}文字 → {len(new_text):,}文字"
        else:
            old = _items(previous)
            new = _items(current)
            changed = sum(old[k] != new[k] for k in old.keys() & new.keys())
            summary = (
                f"追加 {len(new.keys() - old.keys())} ・ "
                f"変更 {changed} ・ 削除 {len(old.keys() - new.keys())}"
            )
    return summary


def _restore(request: HttpRequest, obj: Memo | Diagram, entry: EditHistory | None) -> HttpResponse:
    """検証済みの履歴を別のデータとして保存し、現在の内容を維持する。"""
    user = signed_in_user(request)
    if entry is None:
        raise Http404
    data = entry.data
    if isinstance(obj, Memo):
        if not is_json_object(data):
            return HttpResponse("メモの内容を確認してください。", status=409)
        title = data.get("title")
        content = data.get("content")
        if not isinstance(title, str) or not isinstance(content, str):
            return HttpResponse("メモの内容を確認してください。", status=409)
        copy = Memo.objects.create(
            user=user,
            title=title[:195] + "（復元）",
            content=content,
            memo_type_id=obj.memo_type_id,
            folder_id=obj.folder_id,
        )
        target = reverse("memo_detail", args=[copy.pk])
    else:
        try:
            validate(data)
            copy = create_diagram(user, dict(data, title=data["title"][:95] + "（復元）"))
        except Invalid:
            return HttpResponse("図の内容または保存できる件数を確認してください。", status=409)
        target = reverse("workspace_edit", args=[copy.public_id])
    messages.success(request, "以前の版を別のコピーに復元しました。")
    return redirect(target)


@login_required
@private_data
@require_http_methods(["GET", "POST"])
@transaction.atomic
def history(request: HttpRequest, kind: str, source: int | UUID) -> HttpResponse:
    """本人が閲覧できる過去の版を一覧にする。"""
    user = signed_in_user(request)
    if kind not in ("memo", "diagram") or (
        kind == "memo" and (not isinstance(source, int) or source > 2**63 - 1)
    ):
        raise Http404
    memo = kind == "memo"
    records = Memo.objects if memo else Diagram.objects
    if request.method == "POST":
        if request.POST.get("owner") != str(user.pk):
            return HttpResponse("アカウントを確認してください。", status=409)
        lock_owner(user)
        records = records.select_for_update()
    identity = {"pk": source} if memo else {"public_id": source}
    obj = get_object_or_404(records, user=user, **identity)
    rows = EditHistory.objects.filter(saved__gte=since(), **{kind: obj})
    key = (
        request.POST.get("version", "")
        if request.method == "POST"
        else request.GET.get("version", "")
    )
    if key or request.method == "POST":
        if not key.isascii() or not key.isdigit() or len(key) > 18:
            raise Http404
        entry = get_object_or_404(rows, pk=key)
    else:
        entry = rows.first()
    if request.method == "POST":
        return _restore(request, obj, entry)
    current = payload(obj)
    previous = entry.data if entry else None
    summary = _summary(memo, previous, current)
    template = "app/life/history.html" if memo else "app/diagrams/history.html"
    return render(
        request,
        template,
        {
            "memo": memo,
            "current": current,
            "previous": previous,
            "entry": entry,
            "summary": summary,
            "versions": rows.only("pk", "saved")[:COUNT],
            "back": reverse("memo_detail", args=[obj.pk]) if memo else reverse("workspace_list"),
        },
    )
