"""料理と調理履歴の画面処理。"""

from __future__ import annotations

from datetime import date
from typing import TypedDict

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import QuerySet, Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from app.deletion import archive_and_delete
from project.request_types import signed_in_user

from . import selectors, services
from .forms import BaseCookingStepFormSet, CookingDishForm, CookingHistoryForm, CookingStepFormSet
from .models import CookingDish, CookingHistory, CookingStep
from .quantities import scaled_lines, servings


class DishContext(TypedDict):
    """料理の編集に必要なフォームと表示情報。"""

    dish: CookingDish
    steps: QuerySet[CookingStep]
    histories: QuerySet[CookingHistory]
    total_count: int
    last_cooked_on: date | None
    history_form: CookingHistoryForm


def _detail_context(
    dish: CookingDish,
    history_form: CookingHistoryForm | None = None,
) -> DishContext:
    histories = dish.histories.all()
    latest = histories.first()
    total_count = histories.aggregate(total=Sum("count"))["total"] or 0
    return {
        "dish": dish,
        "steps": dish.steps.all(),
        "histories": histories,
        "total_count": total_count,
        "last_cooked_on": latest.cooked_on if latest is not None else None,
        "history_form": history_form
        or CookingHistoryForm(initial={"cooked_on": timezone.localdate(), "count": 1}),
    }


@login_required
def cooking_list(request: HttpRequest) -> HttpResponse:
    """検索結果とページ情報を表示する。"""
    search = request.GET.get("search", "").strip()
    sort = request.GET.get("sort", "recent")
    if sort not in selectors.SORT_OPTIONS:
        sort = "recent"
    dishes = selectors.get_cooking_dishes(signed_in_user(request), search, sort)
    page_obj = Paginator(dishes, 12).get_page(request.GET.get("page"))
    return render(
        request,
        "app/cooking/list.html",
        {"page_obj": page_obj, "search_query": search, "sort": sort},
    )


@login_required
def cooking_detail(request: HttpRequest, dish_id: int) -> HttpResponse:
    """料理の詳細と調理履歴を表示する。"""
    dish = get_object_or_404(CookingDish, pk=dish_id, user=request.user)
    people = servings(request)
    return render(
        request,
        "app/cooking/detail.html",
        {
            **_detail_context(dish),
            "people": people,
            "portions": range(1, 100),
            "adjusted": "\n".join(scaled_lines(dish, people)) if people else "",
        },
    )


def _dish_form_response(
    request: HttpRequest,
    dish: CookingDish,
    *,
    is_create: bool,
) -> HttpResponse:
    previous_file_names: set[str] = set() if is_create else services.get_image_names(dish)
    if request.method == "POST":
        form = CookingDishForm(request.POST, request.FILES, instance=dish)
        step_formset = CookingStepFormSet(
            request.POST,
            request.FILES,
            instance=dish,
            prefix="steps",
        )
        if not isinstance(step_formset, BaseCookingStepFormSet):
            raise TypeError("料理の手順フォームの設定が不正です。")
        form_is_valid = form.is_valid()
        steps_are_valid = step_formset.is_valid()
        if form_is_valid and steps_are_valid:
            saved_dish = services.save_cooking_dish(
                form,
                step_formset,
                signed_in_user(request),
                previous_file_names=previous_file_names,
            )
            messages.success(
                request, "料理を登録しました。" if is_create else "料理を更新しました。"
            )
            return redirect("cooking_detail", dish_id=saved_dish.pk)
    else:
        form = CookingDishForm(instance=dish)
        step_formset = CookingStepFormSet(instance=dish, prefix="steps")

    return render(
        request,
        "app/cooking/form.html",
        {"form": form, "step_formset": step_formset, "dish": dish, "is_create": is_create},
    )


@login_required
def cooking_create(request: HttpRequest) -> HttpResponse:
    """料理と手順を一緒に登録する。"""
    return _dish_form_response(request, CookingDish(user=request.user), is_create=True)


@login_required
def cooking_edit(request: HttpRequest, dish_id: int) -> HttpResponse:
    """指定した料理と手順の変更を受け付ける。"""
    dish = get_object_or_404(CookingDish, pk=dish_id, user=request.user)
    return _dish_form_response(request, dish, is_create=False)


@login_required
@require_POST
def cooking_delete(request: HttpRequest, dish_id: int) -> HttpResponse:
    """復元用の履歴を残して料理を削除する。"""
    owner = signed_in_user(request)

    dish = get_object_or_404(CookingDish, pk=dish_id, user=owner)
    archive_and_delete(dish, owner)
    messages.success(request, "料理を削除しました。ごみ箱から元に戻せます。")
    return redirect("cooking_list")


@login_required
@require_POST
def cooking_record_today(request: HttpRequest, dish_id: int) -> HttpResponse:
    """当日の調理回数に一回加える。"""
    dish = get_object_or_404(CookingDish, pk=dish_id, user=request.user)
    try:
        services.record_cooked_today(dish, timezone.localdate())
    except ValidationError as exc:
        messages.error(request, exc.message)
    else:
        messages.success(request, "今日作った回数を記録しました。")
    return redirect("cooking_detail", dish_id=dish.pk)


@login_required
@require_POST
def cooking_history_add(request: HttpRequest, dish_id: int) -> HttpResponse:
    """指定日の調理履歴を作成する。"""
    dish = get_object_or_404(CookingDish, pk=dish_id, user=request.user)
    form = CookingHistoryForm(request.POST, instance=CookingHistory(dish=dish))
    if form.is_valid():
        try:
            with transaction.atomic():
                form.save()
        except IntegrityError:
            form.add_error(
                "cooked_on", "この日付の記録は既にあります。既存の行を編集してください。"
            )
        else:
            messages.success(request, "作成履歴を追加しました。")
            return redirect("cooking_detail", dish_id=dish.pk)
    return render(request, "app/cooking/detail.html", _detail_context(dish, form))


@login_required
@require_POST
def cooking_history_update(request: HttpRequest, dish_id: int, history_id: int) -> HttpResponse:
    """本人の調理履歴の日付と回数を更新する。"""
    dish = get_object_or_404(CookingDish, pk=dish_id, user=request.user)
    history = get_object_or_404(CookingHistory, pk=history_id, dish=dish)
    form = CookingHistoryForm(request.POST, instance=history)
    if form.is_valid():
        try:
            with transaction.atomic():
                form.save()
        except IntegrityError:
            messages.error(request, "この日付の記録は既にあります。")
        else:
            messages.success(request, "作成履歴を更新しました。")
    else:
        messages.error(request, "作成履歴を更新できませんでした。日付と回数を確認してください。")
    return redirect("cooking_detail", dish_id=dish.pk)


@login_required
@require_POST
def cooking_history_delete(request: HttpRequest, dish_id: int, history_id: int) -> HttpResponse:
    """選択した調理履歴を料理から取り除く。"""
    dish = get_object_or_404(CookingDish, pk=dish_id, user=request.user)
    history = get_object_or_404(CookingHistory, pk=history_id, dish=dish)
    history.delete()
    messages.success(request, "作成履歴を削除しました。")
    return redirect("cooking_detail", dish_id=dish.pk)
