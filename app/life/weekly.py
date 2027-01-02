"""A weekly shopping preview built exclusively from the current owner's meal plan."""

from datetime import date, timedelta
from decimal import Decimal
from typing import TypedDict

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.http import require_http_methods

from app.cooking.quantities import display, ingredient, servings
from app.models import MealPlan, ShoppingItem
from app.panels import private_data
from project.request_types import signed_in_user

from .overview import selected_day, target


class IngredientTotal(TypedDict):
    """同一食材・単位でまとめた分量と使用予定。"""

    qty: Decimal
    uses: list[str]


class BasketRow(TypedDict):
    """買い物リストに転記する前の表示行。"""

    title: str
    mixed: bool
    sources: list[str]
    times: int
    measured: bool


def preview(
    user: AbstractBaseUser, monday: date, people: int | None = None
) -> tuple[list[BasketRow], int, int]:
    """対象週に含まれる予定を抽出する。"""
    plans = (
        MealPlan.objects.filter(
            user=user, dish__user=user, day__gte=monday, day__lt=monday + timedelta(days=7)
        )
        .select_related("dish")
        .only("day", "slot", "dish__title", "dish__ingredients", "dish__servings")
    )
    combined: dict[tuple[str, str], IngredientTotal] = {}
    units: dict[str, set[str]] = {}
    skipped = 0
    for meal in plans:
        for raw in meal.dish.ingredients.splitlines():
            if not raw.strip():
                continue
            if len(raw) > 200:
                skipped += 1
                continue
            name, unit, amount = ingredient(raw, people, meal.dish.servings)
            units.setdefault(name, set()).add(unit)
            if (name, unit) not in combined and len(combined) >= 300:
                skipped += 1
                continue
            row = combined.setdefault((name, unit), {"qty": Decimal(0), "uses": []})
            row["qty"] += amount
            row["uses"].append(f"{meal.day:%m/%d} {meal.get_slot_display()}・{meal.dish.title}")
    rows, skipped = _basket_rows(combined, units, skipped)
    present = set(
        ShoppingItem.objects.filter(
            user=user, is_checked=False, title__in=[r["title"] for r in rows]
        ).values_list("title", flat=True)
    )
    return [r for r in rows if r["title"] not in present], len(present), skipped


def _basket_rows(
    combined: dict[tuple[str, str], IngredientTotal], units: dict[str, set[str]], skipped: int
) -> tuple[list[BasketRow], int]:
    rows: list[BasketRow] = []
    for (name, unit), item in combined.items():
        title = display(name, unit, item["qty"])
        if len(title) > 200:
            skipped += 1
            continue
        sources = list(dict.fromkeys(item["uses"]))
        rows.append(
            {
                "title": title,
                "mixed": len(units[name]) > 1,
                "sources": sources,
                "times": len(item["uses"]),
                "measured": bool(unit),
            }
        )
    return rows, skipped


@login_required
@private_data
@require_http_methods(["GET", "POST"])
@transaction.atomic
def weekly_list(request: HttpRequest) -> HttpResponse:
    """週単位の一覧を表示する。"""
    day = selected_day(request)
    first = day - timedelta(days=day.weekday())
    user = signed_in_user(request)
    if request.method == "POST":
        if request.POST.get("owner") != str(user.pk):
            return HttpResponse("アカウントを確認してください。", status=409)
        get_user_model().objects.select_for_update().only("pk").get(pk=user.pk)
    people = servings(request)
    rows, existing, skipped = preview(user, first, people)
    # A changed list must never silently remap a selected row to a different product.
    revision = salted_hmac(
        "meal.weekly.v1", repr((user.pk, first, people, rows)), algorithm="sha256"
    ).hexdigest()
    error = ""
    if request.method == "POST":
        chosen = set(request.POST.getlist("items"))
        if not constant_time_compare(revision, request.POST.get("version", "")):
            error = "献立や買い物リストが変わりました。最新の一覧から選び直してください。"
        elif not chosen or not chosen.issubset({str(i) for i in range(len(rows))}):
            error = "追加する材料を選択してください。"
        else:
            ShoppingItem.objects.bulk_create(
                [
                    ShoppingItem(
                        user=user,
                        title=row["title"],
                        frequency="one_time",
                        memo="\n".join(row["sources"]),
                    )
                    for index, row in enumerate(rows)
                    if str(index) in chosen
                ]
            )
            messages.success(request, f"献立から{len(chosen)}件を買い物リストに追加しました。")
            return redirect("shopping_list")
    return render(
        request,
        "app/life/weekly_list.html",
        {
            "people": people,
            "portions": range(1, 100),
            "first": first,
            "last": first + timedelta(days=6),
            "back": target("life_meals", day),
            "rows": rows,
            "version": revision,
            "existing": existing,
            "skipped": skipped,
            "error": error,
            "shopping": reverse("shopping_list"),
        },
        status=409 if error else 200,
    )
