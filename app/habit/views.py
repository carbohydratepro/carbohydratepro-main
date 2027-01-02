"""習慣の表示と達成操作。"""

import json
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from app.panels import panel, private_data
from project.request_types import signed_in_user

from ..deletion import archive_and_delete
from . import selectors
from .forms import HabitForm
from .models import Habit, HabitRecord


def _heatmap_year(raw: str | None) -> int | None:
    """日付として扱える年のみ受け付け、未指定や範囲外は直近365日を使う。"""
    if not raw or len(raw) > 4 or not raw.isascii() or not raw.isdecimal():
        return None
    return int(raw) or None


@login_required
@panel
def habit_dashboard(request: HttpRequest) -> HttpResponse:
    """選択日の達成状況と週・年の推移を表示する。"""
    owner = signed_in_user(request)
    today = timezone.localdate()
    min_date = today - timedelta(days=6)

    # 日ビュー: 過去7日以内の日付を選択可能
    date_str = request.GET.get("date", today.isoformat())
    try:
        selected_date = date.fromisoformat(date_str)
        if selected_date > today or selected_date < min_date:
            selected_date = today
    except ValueError:
        selected_date = today

    # 年ビュー: 直近365日 or 指定年
    selected_year = _heatmap_year(request.GET.get("year"))

    habits = selectors.get_habits(owner)
    today_status = selectors.get_today_status(owner, selected_date)

    if selected_year:
        heatmap_data = selectors.get_heatmap_data(owner, year=selected_year)
    else:
        heatmap_data = selectors.get_heatmap_data(owner, end_date=today)

    # 週次ビュー
    dow = today.weekday()
    week_start = today - timedelta(days=dow)
    week_data = selectors.get_week_data(owner, week_start)
    week_dates = [week_start + timedelta(days=i) for i in range(7)]

    # 年選択肢（今年 + 過去2年）
    year_choices = [today.year - i for i in range(3)]

    return render(
        request,
        "app/habit/dashboard.html",
        {
            "habits": habits,
            "today_status": today_status,
            "heatmap_data_json": json.dumps(heatmap_data),
            "today": today.isoformat(),
            "min_date": min_date.isoformat(),
            "selected_date": selected_date.isoformat(),
            "selected_year": selected_year,
            "year_choices": year_choices,
            "form": HabitForm(),
            "week_data": week_data,
            "week_dates": [d.isoformat() for d in week_dates],
            "week_dates_display": [f"{d.month}/{d.day}" for d in week_dates],
            "week_header_data": [
                {"display": f"{d.month}/{d.day}", "date": d.isoformat()} for d in week_dates
            ],
        },
    )


@login_required
def create_habit(request: HttpRequest) -> HttpResponse:
    """ログイン中の利用者の習慣を追加する。"""
    if request.method == "POST":
        form = HabitForm(request.POST)
        if form.is_valid():
            habit = form.save(commit=False)
            habit.user = signed_in_user(request)
            habit.save()
    return redirect("habit_dashboard")


@login_required
def edit_habit(request: HttpRequest, habit_id: int) -> HttpResponse:
    """本人が登録した習慣の条件を更新する。"""
    habit = get_object_or_404(Habit, id=habit_id, user=request.user)
    if request.method == "POST":
        form = HabitForm(request.POST, instance=habit)
        if form.is_valid():
            form.save()
    return redirect("habit_dashboard")


@login_required
@require_POST
def delete_habit(request: HttpRequest, habit_id: int) -> HttpResponse:
    """対象の習慣と記録を削除履歴に残す。"""
    owner = signed_in_user(request)

    habit = get_object_or_404(Habit, id=habit_id, user=owner)
    archive_and_delete(habit, owner)
    messages.success(request, "習慣を削除しました。ごみ箱から元に戻せます。")
    return redirect("habit_dashboard")


@login_required
@require_POST
def toggle_habit(request: HttpRequest) -> JsonResponse:
    """本人の習慣に限り、今日を含む直近7日間の達成記録を切り替える。"""
    today = timezone.localdate()
    coefficient = request.POST.get("coefficient", "")
    try:
        habit_id = int(request.POST.get("habit_id", "0"))
        target = date.fromisoformat(request.POST.get("date", today.isoformat()))
        override = max(1, min(10, int(coefficient))) if coefficient.isdigit() else None
    except ValueError, OverflowError:
        return JsonResponse({"error": "入力内容を確認してください。"}, status=400)
    if not 1 <= habit_id <= 2**63 - 1:
        return JsonResponse({"error": "対象の習慣を確認してください。"}, status=400)
    if not today - timedelta(days=6) <= target <= today:
        return JsonResponse({"error": "invalid date"}, status=400)

    # 同じ習慣への並行操作を直列化し、二重登録を防ぐ。
    with transaction.atomic():
        habit = Habit.objects.select_for_update().filter(pk=habit_id, user=request.user).first()
        if habit is None:
            return JsonResponse({"error": "対象の習慣を確認してください。"}, status=400)
        record, completed = HabitRecord.objects.get_or_create(
            habit=habit, date=target, defaults={"coefficient": override}
        )
        delta = record.effective_signed_coefficient
        if not completed:
            record.delete()
            delta = -delta
    return JsonResponse({"completed": completed, "score_delta": delta})


@login_required
@private_data
def habit_status_json(request: HttpRequest) -> JsonResponse:
    """週・年ビューの詳細に必要な過去の日付を含め、習慣の状態を返す。"""
    today = timezone.localdate()
    date_str = request.GET.get("date", today.isoformat())
    try:
        target_date = date.fromisoformat(date_str)
        if target_date > today:
            return JsonResponse({"error": "invalid date"}, status=400)
    except ValueError:
        return JsonResponse({"error": "invalid date"}, status=400)

    status = selectors.get_today_status(signed_in_user(request), target_date)
    return JsonResponse({"status": status, "date": date_str})


@login_required
def habit_list(request: HttpRequest) -> HttpResponse:
    """習慣管理一覧ページ。"""
    habits = selectors.get_habits(signed_in_user(request))
    return render(
        request,
        "app/habit/list.html",
        {
            "habits": habits,
            "form": HabitForm(),
        },
    )


@login_required
@private_data
def habit_heatmap_json(request: HttpRequest) -> JsonResponse:
    """年指定のヒートマップデータを返す AJAX エンドポイント。"""
    owner = signed_in_user(request)
    today = timezone.localdate()
    year = _heatmap_year(request.GET.get("year"))
    data = selectors.get_heatmap_data(owner, year=year, end_date=today)
    return JsonResponse(data)
