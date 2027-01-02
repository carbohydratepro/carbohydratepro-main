"""統合ダッシュボード（ログイン後のホーム画面）"""

from __future__ import annotations

from calendar import monthrange
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.utils.timezone import get_current_timezone, make_aware

from app.expenses.summary import monthly_balance
from app.life.preferences import settings_for
from app.panels import panel
from app.task.models import TempTaskItem
from project.request_types import signed_in_user

from .expenses import selectors as expense_selectors
from .expenses.models import Transaction
from .habit import selectors as habit_selectors
from .memo.models import Memo
from .shopping.models import ShoppingItem
from .task import selectors as task_selectors

DASHBOARD_TASK_LIMIT = 6
DASHBOARD_SHOPPING_LIMIT = 5
DASHBOARD_MEMO_LIMIT = 3

TODAY_NOTES = {
    (1, 1): "元日",
    (2, 11): "建国記念の日",
    (3, 3): "ひな祭り",
    (4, 29): "昭和の日",
    (5, 5): "こどもの日",
    (7, 7): "七夕",
    (8, 11): "山の日",
    (9, 1): "防災の日",
    (11, 3): "文化の日",
    (12, 31): "大晦日",
}


def build_dashboard_context(user: AbstractBaseUser) -> dict[str, object]:
    """ダッシュボード表示用のコンテキストを構築する。"""
    today = timezone.localdate()
    # 今日の習慣
    habit_status = habit_selectors.get_today_status(user, today)
    habits_completed = sum(1 for habit in habit_status if habit["completed"])

    # 最近のメモ
    recent_memos = list(
        Memo.objects.filter(user=user)
        .select_related("memo_type")
        .defer("content")
        .order_by("-updated_date")[:DASHBOARD_MEMO_LIMIT]
    )

    days_remaining_in_month = monthrange(today.year, today.month)[1] - today.day
    today_note = TODAY_NOTES.get(
        (today.month, today.day),
        f"今年の{today.timetuple().tm_yday}日目です",
    )

    return {
        "today": today,
        "next_habit": next((h for h in habit_status if not h["completed"]), None),
        **_schedule(user, today),
        "habit_status": habit_status,
        "habits_completed": habits_completed,
        "habits_total": len(habit_status),
        **_budget(user, today),
        **_shopping(user),
        "recent_memos": recent_memos,
        "today_note": today_note,
        "days_remaining_in_month": days_remaining_in_month,
        "today_reference_url": f"https://ja.wikipedia.org/wiki/{today.month}月{today.day}日",
    }


def _schedule(user: AbstractBaseUser, today: date) -> dict[str, object]:
    day_start = make_aware(datetime.combine(today, time.min))
    day_end = make_aware(datetime.combine(today, time.max))

    # 今日のタスク（外部カレンダーのイベントもマージ）
    today_tasks_qs = task_selectors.get_day_view_tasks(user, day_start, day_end).order_by(
        "-all_day", "start_date"
    )
    today_externals = task_selectors.get_external_events(user, day_start, day_end)
    today_items = task_selectors.merge_tasks_and_external_events(
        list(today_tasks_qs),
        today_externals,
    )
    today_tasks_count = len(today_items)
    today_tasks = today_items[:DASHBOARD_TASK_LIMIT]

    return {
        "next_task": next(
            (
                t
                for t in today_items
                if t.status != "completed"
                and (
                    t.all_day
                    or ((end := t.end_date or t.start_date) is not None and end >= timezone.now())
                )
            ),
            None,
        ),
        "today_tasks": today_tasks,
        "today_tasks_count": today_tasks_count,
    }


def _budget(user: AbstractBaseUser, today: date) -> dict[str, object]:
    # 今月の収支
    month_start = datetime(today.year, today.month, 1, tzinfo=get_current_timezone())
    next_month = (month_start + timedelta(days=32)).replace(day=1)
    month_transactions = Transaction.objects.filter(
        user=user,
        date__gte=month_start,
        date__lt=next_month,
    )
    totals = month_transactions.aggregate(
        income=Sum("amount", filter=Q(transaction_type="income")),
        expense=Sum("amount", filter=Q(transaction_type="expense")),
    )
    income_total = totals["income"] or Decimal("0")
    expense_total = totals["expense"] or Decimal("0")

    # 今月の予算消化（全体予算が設定されている場合のみカード表示）

    budget_overview = expense_selectors.build_budget_overview(user, today.year, today.month)

    return {
        **monthly_balance(today, income_total, expense_total),
        "budget_overall": budget_overview["overall"],
        "budget_over_count": budget_overview["over_count"],
    }


def _shopping(user: AbstractBaseUser) -> dict[str, object]:
    # 買い物リスト（未購入）
    shopping_qs = ShoppingItem.objects.filter(user=user, is_checked=False)
    counts = shopping_qs.aggregate(
        total=Count("pk"),
        insufficient=Count("pk", filter=Q(status="insufficient")),
    )
    shopping_count = counts["total"]
    shopping_insufficient_count = counts["insufficient"]
    shopping_items = list(shopping_qs[:DASHBOARD_SHOPPING_LIMIT])

    return {
        "shopping_items": shopping_items,
        "shopping_count": shopping_count,
        "shopping_insufficient_count": shopping_insufficient_count,
    }


@login_required
@panel
def dashboard(request: HttpRequest) -> HttpResponse:
    """統合ダッシュボードを表示する。"""
    owner = signed_in_user(request)
    context = build_dashboard_context(owner)

    if "todos" in settings_for(request)["summary"]:
        context["next_todo"] = (
            TempTaskItem.objects.filter(user=owner)
            .exclude(status="done")
            .only("title", "status")
            .first()
        )
    return render(request, "app/dashboard.html", context)
