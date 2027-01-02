"""ユーザーごとの横断検索と検索状態の復元。"""

import secrets
from collections.abc import Callable
from datetime import date
from urllib.parse import urlencode

from django.db.models import Model, Q, QuerySet
from django.http import HttpRequest, JsonResponse
from django.urls import reverse
from django.utils import timezone

from app.cooking.models import CookingDish
from app.diagrams.models import Diagram
from app.expenses.models import Transaction
from app.habit.models import Habit
from app.memo.models import Memo
from app.models import JournalEntry, MealPlan
from app.shopping.models import ShoppingItem
from app.task.models import Task, TempTaskItem
from project.json_types import is_json_object

from .responses import error


def search(request: HttpRequest) -> JsonResponse:
    """本人が閲覧できるデータを機能横断で検索する。"""
    restored = request.POST.get("restore")
    params = _parameters(request, restored)
    if params is None:
        return JsonResponse({"expired": True})
    term = params["q"]
    focus = request.POST.get("more") or params["group"]
    folder = params["folder"]
    day: date | str = params["day"]
    try:
        offset = int(request.POST.get("offset") or 0)
        if not 0 <= offset <= 1000000 or len(focus) > 20:
            raise ValueError
        if folder and not 0 < int(folder) < 2**63:
            raise ValueError
        if day:
            day = date.strptime(day, "%Y-%m-%d")
            if not 1900 <= day.year <= 9998:
                raise ValueError
    except ValueError, OverflowError:
        return error("絞り込み条件を確認してください。")
    more: list[str] = []
    if not 1 <= len(term) <= 80 or "\x00" in term:
        return error("検索語は1〜80文字で入力してください。")
    user = request.user
    results: list[dict[str, str]] = []

    def add[Row: Model](
        group: str,
        rows: QuerySet[Row],
        link: Callable[[Row], str],
        text: Callable[[Row], str] | None = None,
    ) -> None:
        if focus and focus != group:
            return
        if folder and group != "メモ":
            return
        if folder:
            rows = rows.filter(folder_id=folder, folder__user=user)
        if day:
            key = {
                "予定": "start_date__date",
                "家計簿": "date__date",
                "献立": "day",
                "振り返り": "day",
                "メモ": "updated_date__date",
                "買い物": "updated_date__date",
                "習慣": "created_at__date",
            }.get(group, "updated_at__date")
            rows = rows.filter(**{key: day})
        ordering = rows.query.order_by or rows.model._meta.ordering or ()
        items = list(rows.order_by(*ordering, "-pk")[offset : offset + 6])
        if len(items) > 5:
            more.append(group)
        for obj in items[:5]:
            results.append(
                {
                    "group": group,
                    "title": text(obj) if text else str(getattr(obj, "title", "")),
                    "url": link(obj),
                }
            )

    title = Q(title__icontains=term)
    add(
        "メモ",
        Memo.objects.filter(title | Q(content__icontains=term), user=user).only("title"),
        lambda m: reverse("memo_detail", args=[m.pk]),
    )
    add(
        "予定",
        Task.objects.filter(title, user=user)
        .exclude(start_date=None)
        .order_by("-start_date")
        .only("title", "start_date"),
        lambda t: (
            reverse("task_list")
            + "?view_mode=day&target_date="
            + timezone.localdate(t.start_date).isoformat()
            + f"#hit-task-{t.pk}"
        ),
        lambda t: f"{timezone.localdate(t.start_date):%Y/%m/%d}  {t.title}",
    )
    add(
        "ToDo",
        TempTaskItem.objects.filter(title, user=user).select_related("task_set"),
        lambda t: (
            reverse("temp_task_board")
            + "?"
            + urlencode({"set": t.task_set_id or ""})
            + f"#hit-todo-{t.pk}"
        ),
    )
    add(
        "家計簿",
        Transaction.objects.filter(user=user, purpose__icontains=term)
        .order_by("-date")
        .only("purpose", "amount", "date"),
        lambda t: (
            reverse("expense_list")
            + "?"
            + urlencode(
                {
                    "view_mode": "month",
                    "target_date": timezone.localdate(t.date).strftime("%Y-%m"),
                    "focus": t.pk,
                }
            )
            + f"#hit-bill-{t.pk}"
        ),
        lambda t: f"{timezone.localdate(t.date):%Y/%m/%d}  {t.purpose}  {t.amount:,.0f}円",
    )
    add(
        "買い物",
        ShoppingItem.objects.filter(title, user=user),
        lambda s: reverse("shopping_list") + f"#hit-shop-{s.pk}",
    )
    add(
        "習慣",
        Habit.objects.filter(title, user=user, is_active=True),
        lambda h: reverse("habit_list") + f"#hit-habit-{h.pk}",
    )
    add(
        "料理",
        CookingDish.objects.filter(title, user=user).only("title"),
        lambda d: reverse("cooking_detail", args=[d.pk]),
    )
    add(
        "Workspace",
        Diagram.objects.filter(title, user=user).only("title", "public_id"),
        lambda d: reverse("workspace_edit", args=[d.public_id]),
    )
    add(
        "振り返り",
        JournalEntry.objects.filter(user=user, note__icontains=term).order_by("-day").only("day"),
        lambda j: reverse("life_journal") + f"?day={j.day}#hit-note-{j.pk}",
        lambda j: f"{j.day:%Y/%m/%d} の記録",
    )
    add(
        "献立",
        MealPlan.objects.filter(user=user, dish__user=user, dish__title__icontains=term)
        .select_related("dish")
        .only("day", "slot", "dish__title")
        .order_by("-day"),
        lambda m: reverse("life_meals") + f"?day={m.day}#hit-meal-{m.pk}",
        lambda m: f"{m.day:%Y/%m/%d} {m.get_slot_display()}  {m.dish.title}",
    )
    token = restored or secrets.token_urlsafe(18)
    if not restored:
        request.session["life_search"] = {
            "user": user.pk,
            "token": token,
            "params": params,
            "until": int(timezone.now().timestamp()) + 600,
        }
    return JsonResponse({"results": results, "more": more, "token": token, "params": params})


def _parameters(request: HttpRequest, restored: str | None) -> dict[str, str] | None:
    keys = ("q", "group", "day", "folder")
    if not restored:
        return {key: request.POST.get(key, "").strip() for key in keys}
    saved: object = request.session.get("life_search")
    if not is_json_object(saved):
        return None
    until = saved.get("until")
    if (
        saved.get("token") != restored
        or saved.get("user") != request.user.pk
        or not isinstance(until, int)
        or until < timezone.now().timestamp()
    ):
        return None
    raw = saved.get("params")
    if not is_json_object(raw):
        return None
    params: dict[str, str] = {}
    for key in keys:
        value = raw.get(key)
        if not isinstance(value, str):
            return None
        params[key] = value
    return params
