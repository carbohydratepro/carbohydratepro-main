"""登録、一括登録、ホームからの状態更新。"""

from datetime import datetime, time, timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.http import HttpRequest, JsonResponse
from django.utils import timezone

from app.expenses.models import Category, PaymentMethod, Transaction
from app.habit.models import Habit, HabitRecord
from app.memo.models import Memo, MemoType
from app.memo.services import ensure_default_memo_types
from app.shopping.models import ShoppingItem
from app.task.models import Task, TaskLabel, TempTaskItem, TempTaskSet
from app.task.selectors import get_day_view_tasks
from app.task.services import get_or_create_default_set
from auth_app.models import CustomUser
from project.request_types import signed_in_user

from .forms import EntryForm
from .responses import INVALID, error


def batch(request: HttpRequest) -> JsonResponse:
    """複数項目をまとめて登録する。"""
    user = signed_in_user(request)
    kind = request.POST.get("kind")
    raw = request.POST.get("lines", "")
    if kind not in ("todo", "shopping") or len(raw) > 6100 or "\x00" in raw:
        return error("入力内容を確認してください。")
    lines = [s.strip() for s in raw.splitlines() if s.strip()]
    if not 1 <= len(lines) <= 30 or any(len(s) > 200 for s in lines):
        return error("1行200文字以内で、1〜30件を入力してください。")
    get_user_model().objects.select_for_update().only("pk").get(pk=user.pk)
    target = None
    if kind == "todo":
        selected = request.POST.get("set", "")
        if selected:
            if not selected.isascii() or not selected.isdigit() or len(selected) > 18:
                return error(INVALID)
            target = TempTaskSet.objects.filter(user=user, pk=selected).first()
            if not target:
                return error(INVALID, 404)
        else:
            target = get_or_create_default_set(user)
        rows = TempTaskItem.objects.filter(user=user, task_set=target).exclude(status="done")
    else:
        rows = ShoppingItem.objects.filter(user=user, is_checked=False)
    seen = set(rows.filter(title__in=lines).values_list("title", flat=True))
    fresh = [s for s in dict.fromkeys(lines) if s not in seen]
    if target is not None:
        TempTaskItem.objects.bulk_create(
            [TempTaskItem(user=user, task_set=target, title=s) for s in fresh]
        )
    else:
        ShoppingItem.objects.bulk_create(
            [ShoppingItem(user=user, frequency="one_time", title=s) for s in fresh]
        )
    return JsonResponse({"saved": True, "added": len(fresh), "skipped": len(lines) - len(fresh)})


def save_entry(request: HttpRequest) -> JsonResponse:
    """入力の種類に応じて登録先を選ぶ。"""
    form = EntryForm(request.POST)
    if not form.is_valid():
        return error("タイトル・金額・日付の入力内容を確認してください。")
    data = form.cleaned_data
    user, kind, title = signed_in_user(request), data["kind"], data["title"]
    day = data["day"] or timezone.localdate()
    if not 1900 <= day.year <= 9998:
        return error("日付を確認してください。")
    if kind == "todo":
        task_set = get_or_create_default_set(user)
        TempTaskItem.objects.create(user=user, title=title, task_set=task_set)
    elif kind == "memo":
        ensure_default_memo_types()
        # Shared defaults have no user owner.
        memo_type = MemoType.objects.filter(user__isnull=True, name="メモ").first()
        Memo.objects.create(user=user, title=title, content=data["content"], memo_type=memo_type)
    elif kind == "shopping":
        ShoppingItem.objects.create(user=user, title=title, frequency="one_time")
    elif kind == "task":
        start = timezone.make_aware(datetime.combine(day, data["start"] or time.min))
        label = TaskLabel.objects.filter(user=user, is_default=True).first()
        Task.objects.create(
            user=user,
            title=title,
            start_date=start,
            label=label,
            all_day=not data["start"],
            end_date=start + timedelta(hours=1)
            if data["start"]
            else start.replace(hour=23, minute=59),
        )
    else:
        if not data["amount"] or len(title) > 100:
            return error("用途は100文字以内、金額は1〜99,999,999円で入力してください。")
        category = Category.objects.filter(user=user, hidden=False, pk=data["category"]).first()
        payment = PaymentMethod.objects.filter(user=user, hidden=False, pk=data["payment"]).first()
        if not category or not payment:
            return error("家計簿の設定でカテゴリと支払方法を登録してください。")
        Transaction.objects.create(
            user=user,
            amount=data["amount"],
            category=category,
            payment_method=payment,
            transaction_type=kind,
            purpose=title,
            major_category="variable",
            date=timezone.make_aware(datetime.combine(day, time(12))),
        )
    return JsonResponse({"saved": True})


def mark(request: HttpRequest) -> JsonResponse:
    """対象項目を指定された完了状態にする。"""
    data, user = request.POST, signed_in_user(request)
    form = forms.IntegerField(min_value=1, max_value=2**63 - 1)
    try:
        pk = form.clean(data.get("id"))
    except forms.ValidationError:
        return error(INVALID)
    if data.get("day") != timezone.localdate().isoformat():
        return error("日付が変わりました。ホームを更新してください。", 409)
    if data.get("done") not in ("0", "1"):
        return error(INVALID)
    done, kind = data["done"] == "1", data.get("kind")
    if kind in ("todo", "task"):
        return _mark_scheduled(request, user, pk, done, kind)
    return _mark_personal(user, pk, done, kind)


def _mark_personal(user: CustomUser, pk: int, done: bool, kind: str | None) -> JsonResponse:
    if kind == "habit":
        habit = Habit.objects.select_for_update().filter(user=user, pk=pk, is_active=True).first()
        if not habit:
            return error(INVALID, 404)
        if done:
            HabitRecord.objects.get_or_create(habit=habit, date=timezone.localdate())
        else:
            HabitRecord.objects.filter(habit=habit, date=timezone.localdate()).delete()
    elif kind == "shopping":
        if not ShoppingItem.objects.filter(pk=pk, user=user).update(is_checked=done):
            return error(INVALID, 404)
    else:
        return error(INVALID)
    return JsonResponse({"done": done})


def _mark_scheduled(
    request: HttpRequest, user: CustomUser, pk: int, done: bool, kind: str
) -> JsonResponse:
    if kind == "todo":
        row = TempTaskItem.objects.select_for_update().filter(user=user, pk=pk).first()
        if not row:
            return error(INVALID, 404)
        restore = request.POST.get("restore")
        if restore not in {v for v, _ in TempTaskItem.STATUS_CHOICES} - {"done"}:
            return error(INVALID)
        row.status = "done" if done else restore
        row.save(update_fields=["status", "updated_at"])
    else:
        start = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
        task = (
            get_day_view_tasks(
                user, start, start.replace(hour=23, minute=59, second=59, microsecond=999999)
            )
            .select_related(None)
            .select_for_update()
            .filter(pk=pk)
            .first()
        )
        if not task:
            return error(INVALID, 404)
        restore = "in_progress" if request.POST.get("restore") == "in_progress" else "not_started"
        task.status = "completed" if done else restore
        task.save(update_fields=["status"])
    return JsonResponse({"done": done})
