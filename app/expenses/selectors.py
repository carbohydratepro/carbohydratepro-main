"""
家計簿セレクター：クエリ・集計・グラフデータ生成ロジック
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, TypedDict, Unpack

from django.db.models import Q, QuerySet, Sum
from django.db.models.functions import TruncDate, TruncMonth
from django.utils import timezone
from django.utils.timezone import get_current_timezone

from project.jp_holidays import holiday_labels
from project.utils import CHART_COLORS, MAJOR_CATEGORY_LABELS

from .models import Budget, Category, PaymentMethod, RecurringPayment, Transaction

# 予算消化の警告しきい値（%）
BUDGET_WARNING_PERCENT = 80

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser


def get_date_range(year_month: str | None) -> tuple[datetime, datetime, list[str]]:
    """対象月の開始日・終了日・日付リストを返す。"""
    if year_month:
        target_dt = datetime.strptime(year_month, "%Y-%m").replace(tzinfo=get_current_timezone())
    else:
        target_dt = timezone.localtime()

    start_date = target_dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end_date = (start_date + timedelta(days=32)).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    ) - timedelta(microseconds=1)
    date_range = [
        (start_date + timedelta(days=i)).strftime("%Y-%m-%d")
        for i in range((end_date - start_date).days + 1)
    ]
    return start_date, end_date, date_range


_SORT_FIELD_MAP: dict[str, tuple[str, ...]] = {
    "date_desc": ("-date", "-id"),
    "date_asc": ("date", "id"),
    "amount_desc": ("-amount", "-date"),
    "amount_asc": ("amount", "-date"),
}


class FilterOptions(TypedDict, total=False):
    """一覧とグラフの共通条件。日付指定は月単位の比較時には外す。"""

    search: str
    transaction_type: str
    major_category: str
    category_ids: Sequence[int | str] | None
    excluded_category_ids: Sequence[int | str] | None
    payment_method_ids: Sequence[int | str] | None
    excluded_payment_method_ids: Sequence[int | str] | None
    sort_by: str
    exact_date: str
    category_id: str
    payment_method_id: str


def _apply_transaction_filters(
    qs: QuerySet[Transaction], filters: FilterOptions
) -> QuerySet[Transaction]:
    """日付範囲以外の共通取引フィルターを適用する。"""
    if search := filters.get("search"):
        qs = qs.filter(
            Q(purpose__icontains=search)
            | Q(purpose_description__icontains=search)
            | Q(category__name__icontains=search)
            | Q(payment_method__name__icontains=search)
        )
    if transaction_type := filters.get("transaction_type"):
        qs = qs.filter(transaction_type=transaction_type)
    if major_category := filters.get("major_category"):
        qs = qs.filter(major_category=major_category)
    if category_id := filters.get("category_id"):
        qs = qs.filter(category__id=category_id)
    if payment_method_id := filters.get("payment_method_id"):
        qs = qs.filter(payment_method__id=payment_method_id)
    if category_ids := filters.get("category_ids"):
        qs = qs.filter(category_id__in=category_ids)
    if excluded_category_ids := filters.get("excluded_category_ids"):
        qs = qs.exclude(category_id__in=excluded_category_ids)
    if payment_method_ids := filters.get("payment_method_ids"):
        qs = qs.filter(payment_method_id__in=payment_method_ids)
    if excluded_payment_method_ids := filters.get("excluded_payment_method_ids"):
        qs = qs.exclude(payment_method_id__in=excluded_payment_method_ids)
    if exact_date := filters.get("exact_date"):
        qs = qs.filter(date__date=exact_date)
    return qs


def get_transactions(
    user: AbstractBaseUser,
    start_date: datetime,
    end_date: datetime,
    **filters: Unpack[FilterOptions],
) -> QuerySet[Transaction]:
    """フィルタリング済みの取引クエリセットを返す。"""
    order_fields = _SORT_FIELD_MAP.get(filters.get("sort_by", ""), _SORT_FIELD_MAP["date_desc"])
    qs = Transaction.objects.filter(user=user, date__range=(start_date, end_date))
    qs = _apply_transaction_filters(qs, filters)
    return qs.select_related("payment_method", "category").order_by(*order_fields)


def get_summary(transactions_qs: QuerySet[Transaction]) -> dict[str, Decimal | float]:
    """月合計の収入・支出・純残高を返す。"""
    sums = transactions_qs.aggregate(
        income=Sum("amount", filter=Q(transaction_type="income")),
        expense=Sum("amount", filter=Q(transaction_type="expense")),
    )
    total_income = sums["income"] or Decimal("0")
    total_expense = sums["expense"] or Decimal("0")
    net_balance: float = float(total_income) - float(total_expense)
    return {
        "total_income": total_income,
        "total_expense": total_expense,
        "net_balance": net_balance,
    }


def build_category_chart_data(transactions_qs: QuerySet[Transaction]) -> str:
    """カテゴリ別グラフデータ（JSON文字列）を返す。支出のみ、上位5件とその他。
    カテゴリに色が設定されていればそれを使い、なければIDのmod割り当てで固定色を使う。
    """
    expense_qs = transactions_qs.filter(transaction_type="expense")
    category_data = (
        expense_qs.values("category__id", "category__name", "category__chart_color")
        .annotate(total=Sum("amount"))
        .order_by("-total")
    )

    filter_values: list[str] = []
    if category_data.exists():
        top_categories = list(category_data[:5])
        other_total = sum(float(entry["total"]) for entry in category_data[5:])
        labels = [
            entry["category__name"][:10] + ("..." if len(entry["category__name"]) > 10 else "")
            for entry in top_categories
        ]
        amounts = [float(entry["total"]) for entry in top_categories]
        colors: list[str] = [
            entry["category__chart_color"]
            if entry["category__chart_color"]
            else get_category_default_color(entry["category__id"])
            for entry in top_categories
        ]
        if other_total > 0:
            labels.append("その他")
            amounts.append(other_total)
            colors.append(CHART_COLORS["no_data"])
        filter_values = [str(entry["category__id"]) for entry in top_categories]
        if other_total > 0:
            top_ids = ",".join(str(entry["category__id"]) for entry in top_categories)
            filter_values.append(f"exclude:{top_ids}")
    else:
        labels = ["データなし"]
        amounts = [1]
        colors = [CHART_COLORS["no_data"]]
        filter_values = [""]

    return json.dumps(
        {
            "labels": labels,
            "filterValues": filter_values,
            "datasets": [{"data": amounts, "backgroundColor": colors}],
        }
    )


def build_major_category_chart_data(transactions_qs: QuerySet[Transaction]) -> str:
    """大分類別グラフデータ（JSON文字列）を返す。支出のみ、固定3色。"""
    expense_qs = transactions_qs.filter(transaction_type="expense")
    major_data = (
        expense_qs.values("major_category").annotate(total=Sum("amount")).order_by("-total")
    )

    if major_data.exists():
        colors = [CHART_COLORS["major_category"][entry["major_category"]] for entry in major_data]
        return json.dumps(
            {
                "labels": [MAJOR_CATEGORY_LABELS[entry["major_category"]] for entry in major_data],
                "filterValues": [entry["major_category"] for entry in major_data],
                "datasets": [
                    {
                        "data": [float(entry["total"]) for entry in major_data],
                        "backgroundColor": colors,
                    }
                ],
            }
        )
    return json.dumps(
        {
            "labels": ["データなし"],
            "filterValues": [""],
            "datasets": [{"data": [1], "backgroundColor": [CHART_COLORS["no_data"]]}],
        }
    )


def build_daily_chart_data(
    transactions_qs: QuerySet[Transaction], date_range: list[str]
) -> tuple[str, str]:
    """日別支出グラフ・残高グラフのデータ（JSON文字列のタプル）を返す。"""
    expense_data: list[float] = []
    balance_data: list[float] = []
    current_balance: float = 0.0

    # 日別・種別ごとの合計を1回の集計で取得する（日数の2倍の回数の問い合わせを避ける）
    daily_totals: dict[tuple[str, str], float] = {
        (row["day"].isoformat(), row["transaction_type"]): float(row["total"] or 0)
        for row in transactions_qs.annotate(day=TruncDate("date"))
        .values("day", "transaction_type")
        .annotate(total=Sum("amount"))
        .order_by()
    }
    for d in date_range:
        daily_expense = daily_totals.get((d, "expense"), 0.0)
        daily_income = daily_totals.get((d, "income"), 0.0)
        current_balance += daily_income - daily_expense
        expense_data.append(daily_expense)
        balance_data.append(current_balance)

    expense_json = json.dumps(
        {
            "labels": date_range,
            "datasets": [
                {
                    "label": "支出",
                    "data": expense_data,
                    "backgroundColor": CHART_COLORS["expense_bar"],
                }
            ],
            "holidays": holiday_labels(date_range),
        }
    )
    balance_json = json.dumps(
        {
            "labels": date_range,
            "datasets": [
                {
                    "label": "収支",
                    "data": balance_data,
                    "fill": False,
                    "borderColor": CHART_COLORS["balance_line"],
                }
            ],
        }
    )
    return expense_json, balance_json


def get_year_date_range(year_str: str | None) -> tuple[datetime, datetime, int]:
    """指定年の開始日・終了日・年を返す。"""
    try:
        year = int(year_str) if year_str else timezone.localdate().year
    except ValueError, TypeError:
        year = timezone.localdate().year
    start_date = datetime(year, 1, 1, 0, 0, 0, tzinfo=get_current_timezone())
    end_date = datetime(year, 12, 31, 23, 59, 59, 999999, tzinfo=get_current_timezone())
    return start_date, end_date, year


def build_monthly_chart_data(transactions_qs: QuerySet[Transaction], year: int) -> str:
    """月別収入・支出グラフデータ（JSON文字列）を返す。"""
    month_labels = [f"{m}月" for m in range(1, 13)]
    income_data = [0.0] * 12
    expense_data = [0.0] * 12
    rows = (
        transactions_qs.filter(date__year=year)
        .order_by()
        .annotate(bucket=TruncMonth("date", tzinfo=timezone.get_current_timezone()))
        .values("bucket")
        .annotate(
            incoming=Sum("amount", filter=Q(transaction_type="income")),
            outgoing=Sum("amount", filter=Q(transaction_type="expense")),
        )
    )
    for row in rows:
        index = row["bucket"].month - 1
        income_data[index] = float(row["incoming"] or 0)
        expense_data[index] = float(row["outgoing"] or 0)

    return json.dumps(
        {
            "labels": month_labels,
            "datasets": [
                {
                    "label": "収入",
                    "data": income_data,
                    "backgroundColor": "rgba(54, 162, 235, 0.7)",
                },
                {
                    "label": "支出",
                    "data": expense_data,
                    "backgroundColor": CHART_COLORS["expense_bar"],
                },
            ],
        }
    )


def build_month_comparison_chart_data(
    user: AbstractBaseUser,
    start_date: datetime,
    end_date: datetime,
    **filter_kwargs: Unpack[FilterOptions],
) -> tuple[str, int]:
    """選択月・前月・記録月全体の月平均を比較するグラフデータを返す。"""
    filter_kwargs.pop(
        "exact_date", None
    )  # 日付一点ではなく月単位で比較するため、完全一致日は適用しない。
    previous_end = start_date - timedelta(microseconds=1)
    previous_start = previous_end.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    current_summary = get_summary(get_transactions(user, start_date, end_date, **filter_kwargs))
    previous_summary = get_summary(
        get_transactions(user, previous_start, previous_end, **filter_kwargs)
    )

    all_transactions = _apply_transaction_filters(
        Transaction.objects.filter(user=user), filter_kwargs
    )
    average_month_count = (
        all_transactions.annotate(month=TruncMonth("date")).values("month").distinct().count()
    )
    all_summary = get_summary(all_transactions)
    divisor = average_month_count or 1
    averages = (
        float(all_summary["total_income"]) / divisor,
        float(all_summary["total_expense"]) / divisor,
        float(all_summary["net_balance"]) / divisor,
    )
    chart = _comparison_chart(
        start_date,
        previous_start,
        current_summary,
        previous_summary,
        averages,
    )
    return chart, average_month_count


def _comparison_chart(
    start_date: datetime,
    previous_start: datetime,
    current_summary: dict[str, Decimal | float],
    previous_summary: dict[str, Decimal | float],
    averages: tuple[float, float, float],
) -> str:
    average_income, average_expense, average_balance = averages
    current_income = float(current_summary["total_income"])
    current_expense = float(current_summary["total_expense"])
    previous_income = float(previous_summary["total_income"])
    previous_expense = float(previous_summary["total_expense"])
    return json.dumps(
        {
            "labels": [
                f"{start_date.year}年{start_date.month}月",
                f"{previous_start.year}年{previous_start.month}月",
                "全期間平均",
            ],
            "datasets": [
                {
                    "label": "収入",
                    "data": [current_income, previous_income, round(average_income, 2)],
                    "backgroundColor": "rgba(54, 162, 235, 0.7)",
                },
                {
                    "label": "支出",
                    "data": [current_expense, previous_expense, round(average_expense, 2)],
                    "backgroundColor": CHART_COLORS["expense_bar"],
                },
                {
                    "label": "収支",
                    "data": [
                        current_income - current_expense,
                        previous_income - previous_expense,
                        round(average_balance, 2),
                    ],
                    "backgroundColor": "rgba(40, 167, 69, 0.7)",
                },
            ],
        }
    )


def get_payment_methods(user: AbstractBaseUser) -> QuerySet[PaymentMethod]:
    """ユーザーの支払方法一覧を返す。"""
    return PaymentMethod.objects.filter(user=user).order_by("sort_order", "pk")


def get_categories(user: AbstractBaseUser) -> QuerySet[Category]:
    """ユーザーのカテゴリ一覧を返す。"""
    return Category.objects.filter(user=user).order_by("sort_order", "pk")


def get_category_default_color(category_id: int | None) -> str:
    """色未設定カテゴリの既定色（カテゴリIDに基づくパレット巡回色）を返す。

    円グラフ（build_category_chart_data）と設定画面で同じ既定色を使うための共通関数。
    """
    palette: list[str] = CHART_COLORS["category"]
    return palette[(category_id or 0) % len(palette)]


def get_effective_category_color(category: Category) -> str:
    """カテゴリの実効グラフ色を返す（設定色があればそれ、なければ既定色）。"""
    return category.chart_color or get_category_default_color(category.id)


def get_recurring_payments(user: AbstractBaseUser) -> QuerySet[RecurringPayment]:
    """ユーザーの定期支払い一覧を返す（アクティブ優先・作成日降順）。"""
    return (
        RecurringPayment.objects.filter(user=user)
        .select_related("category", "payment_method")
        .order_by("-is_active", "-created_at")
    )


# ==========================================================================
# 予算
# ==========================================================================


def _month_range(year: int, month: int) -> tuple[datetime, datetime]:
    """指定年月の開始（含む）と翌月開始（含まない）のawareなdatetimeを返す。"""
    start = datetime(year, month, 1, tzinfo=get_current_timezone())
    end = datetime(year + (month // 12), (month % 12) + 1, 1, tzinfo=get_current_timezone())
    return start, end


def get_month_expense_by_category(
    user: AbstractBaseUser, year: int, month: int
) -> dict[int, Decimal]:
    """当月のカテゴリ別支出合計（category_id -> 合計）を返す。"""
    start, end = _month_range(year, month)
    rows = (
        Transaction.objects.filter(
            user=user, transaction_type="expense", date__gte=start, date__lt=end
        )
        .values("category_id")
        .annotate(total=Sum("amount"))
    )
    return {row["category_id"]: row["total"] or Decimal("0") for row in rows}


def _budget_status(used: Decimal, limit: Decimal) -> str:
    """予算消化状況を 'over' / 'warning' / 'ok' で返す。"""
    if limit <= 0:
        return "ok"
    percent = used / limit * 100
    if percent > 100:
        return "over"
    if percent >= BUDGET_WARNING_PERCENT:
        return "warning"
    return "ok"


class BudgetAmounts(TypedDict):
    """全体予算とカテゴリ別予算の共通集計値。"""

    limit: Decimal
    used: Decimal
    remaining: Decimal
    percent: float
    percent_bar: float
    status: str


class BudgetTotal(BudgetAmounts):
    """全体予算と参考値を区別する集計結果。"""

    has_budget: bool


class CategoryBudget(BudgetTotal):
    """カテゴリ別の予算表示に使う集計値。"""

    category: Category


class BudgetOverview(TypedDict):
    """予算画面と支出予測で共有する月次の集計。"""

    overall: BudgetTotal
    category_rows: list[CategoryBudget]
    over_count: int
    has_any_budget: bool


def _budget_amounts(limit: Decimal, used: Decimal) -> BudgetAmounts:
    remaining = limit - used
    percent = float(used / limit * 100) if limit > 0 else 0.0
    return {
        "limit": limit,
        "used": used,
        "remaining": remaining,
        "percent": round(percent, 1),
        "percent_bar": min(round(percent, 1), 100.0),
        "status": _budget_status(used, limit),
    }


# カテゴリ別


def build_budget_overview(user: AbstractBaseUser, year: int, month: int) -> BudgetOverview:
    """予算画面・ダッシュボード用の予算消化サマリーを構築する。"""
    budgets = {b.category_id: b for b in Budget.objects.filter(user=user)}
    spending = get_month_expense_by_category(user, year, month)

    category_rows: list[CategoryBudget] = []
    total_budgeted = Decimal("0")
    for category in Category.objects.filter(user=user).order_by("sort_order", "pk"):
        budget = budgets.get(category.id)
        used = spending.get(category.id, Decimal("0"))
        limit = budget.amount if budget else Decimal("0")
        if budget:
            total_budgeted += limit
        row: CategoryBudget = {
            "category": category,
            "has_budget": budget is not None,
            **_budget_amounts(limit, used),
        }
        category_rows.append(row)

    # 全体予算（category=None のBudget、無ければカテゴリ予算の合計を参考値に）
    overall_budget = budgets.get(None)
    total_used = sum(spending.values(), Decimal("0"))
    overall: BudgetTotal
    if overall_budget is not None:
        overall = {"has_budget": True, **_budget_amounts(overall_budget.amount, total_used)}
    else:
        overall = {"has_budget": False, **_budget_amounts(total_budgeted, total_used)}

    return {
        "overall": overall,
        "category_rows": category_rows,
        "over_count": sum(
            1 for row in category_rows if row["has_budget"] and row["status"] == "over"
        ),
        "has_any_budget": bool(budgets),
    }
