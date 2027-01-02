"""家計簿デモに使用する取引データと集計処理。"""

from __future__ import annotations

import calendar as cal_module
import json
from dataclasses import dataclass
from datetime import date, timedelta

from django.core.paginator import Paginator
from django.http import QueryDict

from app.expenses.query import (
    PAGE_SIZES,
    TransactionFilters,
    display_filters,
    page_size,
    parse_filters,
)
from project.jp_holidays import holiday_labels
from project.utils import CHART_COLORS, MAJOR_CATEGORY_LABELS

from .demo_records import FakeCategory, FakePaymentMethod, FakeRecurringPayment, FakeTransaction

# ---------------------------------------------------------------------------
# 家計簿デモデータ
# ---------------------------------------------------------------------------


def _demo_expense_transactions() -> list[FakeTransaction]:
    """月次比較を体験できる3か月分の家計簿デモ取引を返す。"""
    rows = [
        (1, "給与", date(2026, 3, 25), 280000, "income", 3, "銀行振込", 12, "収入", "variable"),
        (
            2,
            "スーパー（食材）",
            date(2026, 3, 27),
            3240,
            "expense",
            1,
            "現金",
            1,
            "食費",
            "variable",
        ),
        (3, "電気代", date(2026, 3, 27), 8200, "expense", 4, "口座振替", 3, "光熱費", "fixed"),
        (4, "家賃", date(2026, 3, 1), 85000, "expense", 4, "口座振替", 4, "住居費", "fixed"),
        (5, "ランチ", date(2026, 3, 24), 1050, "expense", 2, "カード", 2, "外食", "variable"),
        (6, "書籍", date(2026, 3, 22), 2860, "expense", 2, "カード", 5, "教育", "variable"),
        (7, "ジム月会費", date(2026, 3, 20), 7700, "expense", 2, "カード", 6, "健康", "fixed"),
        (8, "映画", date(2026, 3, 18), 1800, "expense", 2, "カード", 7, "娯楽", "variable"),
        (9, "水道代", date(2026, 3, 15), 3500, "expense", 4, "口座振替", 3, "光熱費", "fixed"),
        (10, "コンビニ", date(2026, 3, 14), 860, "expense", 1, "現金", 8, "日用品", "variable"),
        (
            11,
            "スーパー（日用品）",
            date(2026, 3, 12),
            4320,
            "expense",
            1,
            "現金",
            8,
            "日用品",
            "variable",
        ),
        (12, "交通費（定期）", date(2026, 3, 10), 9800, "expense", 2, "カード", 9, "交通", "fixed"),
        (13, "カフェ", date(2026, 3, 9), 680, "expense", 2, "カード", 2, "外食", "variable"),
        (
            14,
            "プレゼント代",
            date(2026, 3, 5),
            16000,
            "expense",
            2,
            "カード",
            10,
            "ギフト",
            "special",
        ),
        (15, "保険料", date(2026, 3, 1), 9710, "expense", 4, "口座振替", 11, "保険", "fixed"),
        (16, "給与", date(2026, 2, 25), 280000, "income", 3, "銀行振込", 12, "収入", "variable"),
        (17, "家賃", date(2026, 2, 1), 85000, "expense", 4, "口座振替", 4, "住居費", "fixed"),
        (
            18,
            "食材まとめ買い",
            date(2026, 2, 8),
            28400,
            "expense",
            1,
            "現金",
            1,
            "食費",
            "variable",
        ),
        (19, "電気代", date(2026, 2, 18), 7600, "expense", 4, "口座振替", 3, "光熱費", "fixed"),
        (20, "交通費（定期）", date(2026, 2, 10), 9800, "expense", 2, "カード", 9, "交通", "fixed"),
        (21, "外食", date(2026, 2, 14), 4200, "expense", 2, "カード", 2, "外食", "variable"),
        (22, "給与", date(2026, 1, 25), 275000, "income", 3, "銀行振込", 12, "収入", "variable"),
        (23, "家賃", date(2026, 1, 1), 85000, "expense", 4, "口座振替", 4, "住居費", "fixed"),
        (24, "食費", date(2026, 1, 12), 31500, "expense", 1, "現金", 1, "食費", "variable"),
        (25, "帰省交通費", date(2026, 1, 4), 22000, "expense", 2, "カード", 9, "交通", "special"),
        (26, "光熱費", date(2026, 1, 18), 12400, "expense", 4, "口座振替", 3, "光熱費", "fixed"),
    ]
    return [
        FakeTransaction(
            id=row[0],
            purpose=row[1],
            date=row[2],
            amount=row[3],
            transaction_type=row[4],
            payment_method=row[6],
            category=row[8],
            major_category=row[9],
            payment_method_id=row[5],
            category_id=row[7],
        )
        for row in rows
    ]


def _demo_expense_summary(transactions: list[FakeTransaction]) -> tuple[float, float, float]:
    income = float(sum(item.amount for item in transactions if item.transaction_type == "income"))
    expense = float(sum(item.amount for item in transactions if item.transaction_type == "expense"))
    return income, expense, income - expense


def _demo_category_chart_data(
    transactions: list[FakeTransaction],
    categories: list[FakeCategory],
) -> str:
    totals: dict[int, float] = {}
    for item in transactions:
        if item.transaction_type == "expense":
            totals[item.category_id] = totals.get(item.category_id, 0.0) + item.amount
    category_map = {item.id: item for item in categories}
    rows = sorted(totals.items(), key=lambda row: row[1], reverse=True)
    if not rows:
        return json.dumps(
            {
                "labels": ["データなし"],
                "filterValues": [""],
                "datasets": [{"data": [1], "backgroundColor": [CHART_COLORS["no_data"]]}],
            }
        )
    top_rows = rows[:5]
    other_total = sum(amount for _, amount in rows[5:])
    labels = [category_map[category_id].name for category_id, _ in top_rows]
    amounts = [amount for _, amount in top_rows]
    colors = [category_map[category_id].chart_color for category_id, _ in top_rows]
    filter_values = [str(category_id) for category_id, _ in top_rows]
    if other_total:
        labels.append("その他")
        amounts.append(other_total)
        colors.append(CHART_COLORS["no_data"])
        filter_values.append(f"exclude:{','.join(str(row[0]) for row in top_rows)}")
    return json.dumps(
        {
            "labels": labels,
            "filterValues": filter_values,
            "datasets": [{"data": amounts, "backgroundColor": colors}],
        }
    )


def _demo_major_category_chart_data(transactions: list[FakeTransaction]) -> str:
    totals: dict[str, float] = {}
    for item in transactions:
        if item.transaction_type == "expense":
            totals[item.major_category] = totals.get(item.major_category, 0.0) + item.amount
    rows = sorted(totals.items(), key=lambda row: row[1], reverse=True)
    if not rows:
        return json.dumps(
            {
                "labels": ["データなし"],
                "filterValues": [""],
                "datasets": [{"data": [1], "backgroundColor": [CHART_COLORS["no_data"]]}],
            }
        )
    return json.dumps(
        {
            "labels": [MAJOR_CATEGORY_LABELS[key] for key, _ in rows],
            "filterValues": [key for key, _ in rows],
            "datasets": [
                {
                    "data": [amount for _, amount in rows],
                    "backgroundColor": [CHART_COLORS["major_category"][key] for key, _ in rows],
                }
            ],
        }
    )


def _demo_daily_chart_data(
    transactions: list[FakeTransaction],
    year: int,
    month: int,
) -> tuple[str, str]:
    day_count = cal_module.monthrange(year, month)[1]
    labels = [date(year, month, day).isoformat() for day in range(1, day_count + 1)]
    expense_values: list[float] = []
    balance_values: list[float] = []
    balance = 0.0
    for label in labels:
        day = date.fromisoformat(label)
        day_transactions = [item for item in transactions if item.date == day]
        income, expense, _ = _demo_expense_summary(day_transactions)
        balance += income - expense
        expense_values.append(expense)
        balance_values.append(balance)
    return json.dumps(
        {
            "labels": labels,
            "datasets": [
                {
                    "label": "支出",
                    "data": expense_values,
                    "backgroundColor": CHART_COLORS["expense_bar"],
                }
            ],
            "holidays": holiday_labels(labels),
        }
    ), json.dumps(
        {
            "labels": labels,
            "datasets": [
                {
                    "label": "収支",
                    "data": balance_values,
                    "fill": False,
                    "borderColor": CHART_COLORS["balance_line"],
                }
            ],
        }
    )


def _demo_monthly_chart_data(transactions: list[FakeTransaction]) -> str:
    income_values: list[float] = []
    expense_values: list[float] = []
    for month in range(1, 13):
        monthly = [item for item in transactions if item.date.month == month]
        income, expense, _ = _demo_expense_summary(monthly)
        income_values.append(income)
        expense_values.append(expense)
    return json.dumps(
        {
            "labels": [f"{month}月" for month in range(1, 13)],
            "datasets": [
                {
                    "label": "収入",
                    "data": income_values,
                    "backgroundColor": "rgba(54, 162, 235, 0.7)",
                },
                {
                    "label": "支出",
                    "data": expense_values,
                    "backgroundColor": CHART_COLORS["expense_bar"],
                },
            ],
        }
    )


def _categories() -> list[FakeCategory]:
    return [
        FakeCategory(index, name, CHART_COLORS["category"][index % len(CHART_COLORS["category"])])
        for index, name in enumerate(
            [
                "食費",
                "外食",
                "光熱費",
                "住居費",
                "教育",
                "健康",
                "娯楽",
                "日用品",
                "交通",
                "ギフト",
                "保険",
                "収入",
            ],
            start=1,
        )
    ]


def _methods() -> list[FakePaymentMethod]:
    return [
        FakePaymentMethod(1, "現金"),
        FakePaymentMethod(2, "カード"),
        FakePaymentMethod(3, "銀行振込"),
        FakePaymentMethod(4, "口座振替"),
    ]


def _filtered(
    filters: TransactionFilters,
    items: list[FakeTransaction],
    *,
    include_exact_date: bool = True,
) -> list[FakeTransaction]:
    filtered = list(items)
    if filters["search"]:
        needle = filters["search"].lower()
        filtered = [
            item
            for item in filtered
            if needle in item.purpose.lower()
            or needle in (item.purpose_description or "").lower()
            or needle in item.category.lower()
            or needle in item.payment_method.lower()
        ]
    if filters["transaction_type"]:
        filtered = [
            item for item in filtered if item.transaction_type == filters["transaction_type"]
        ]
    if filters["major_category"]:
        filtered = [item for item in filtered if item.major_category == filters["major_category"]]
    if filters["category_ids"]:
        filtered = [item for item in filtered if item.category_id in filters["category_ids"]]
    if filters["excluded_category_ids"]:
        filtered = [
            item for item in filtered if item.category_id not in filters["excluded_category_ids"]
        ]
    if filters["payment_method_ids"]:
        filtered = [
            item for item in filtered if item.payment_method_id in filters["payment_method_ids"]
        ]
    if filters["excluded_payment_method_ids"]:
        filtered = [
            item
            for item in filtered
            if item.payment_method_id not in filters["excluded_payment_method_ids"]
        ]
    if include_exact_date and filters["exact_date"]:
        filtered = [item for item in filtered if item.date.isoformat() == filters["exact_date"]]
    return filtered


@dataclass(frozen=True)
class DemoPeriod:
    """デモの表示期間と月・年の切り替えに使う日付。"""

    view_mode: str
    current_year: int
    current_month: int | None
    target_month: str
    default_target_date: str
    month_for_toggle: str

    def matches(self, item: FakeTransaction) -> bool:
        """対象年・対象月に含まれる取引を判定する。"""
        return item.date.year == self.current_year and (
            self.current_month is None or item.date.month == self.current_month
        )

    def context(self) -> dict[str, object]:
        """期間切り替え用のテンプレート変数を返す。"""
        return {
            "view_mode": self.view_mode,
            "target_month": self.target_month,
            "default_target_date": self.default_target_date,
            "year_for_toggle": self.current_year,
            "month_for_toggle": self.month_for_toggle,
        }


def _period(query: QueryDict) -> DemoPeriod:
    view_mode = "year" if query.get("view_mode") == "year" else "month"
    if view_mode == "year":
        try:
            current_year = int(query.get("target_date", "2026"))
        except TypeError, ValueError:
            current_year = 2026
        default_target_date = str(current_year)
        target_month = f"{current_year}年"
        current_month = None
        month_for_toggle = f"{current_year}-03"
    else:
        try:
            target_date = date.strptime(query.get("target_date", "2026-03"), "%Y-%m")
        except TypeError, ValueError:
            target_date = date(2026, 3, 1)
        # The comparison chart also needs a representable previous month.
        if target_date == date.min:
            target_date = date(2026, 3, 1)
        current_year = target_date.year
        current_month = target_date.month
        default_target_date = f"{current_year:04d}-{current_month:02d}"
        target_month = f"{current_year}年{current_month:02d}月"
        month_for_toggle = default_target_date

    return DemoPeriod(
        view_mode, current_year, current_month, target_month, default_target_date, month_for_toggle
    )


def _sort(query: QueryDict, filtered_transactions: list[FakeTransaction]) -> str:
    sort_by = query.get("sort_by", "date_desc")
    if sort_by == "date_asc":
        filtered_transactions.sort(key=lambda item: (item.date, item.id))
    elif sort_by == "amount_desc":
        filtered_transactions.sort(key=lambda item: (item.amount, item.date), reverse=True)
    elif sort_by == "amount_asc":
        filtered_transactions.sort(key=lambda item: (item.amount, item.date))
    else:
        sort_by = "date_desc"
        filtered_transactions.sort(key=lambda item: (item.date, item.id), reverse=True)

    return sort_by


def _totals(filtered_transactions: list[FakeTransaction]) -> dict[str, object]:
    total_income, total_expense, net_balance = _demo_expense_summary(filtered_transactions)
    return {
        "total_income": total_income,
        "total_expense": total_expense,
        "net_balance": net_balance,
        "total_income_formatted": f"{total_income:,.0f}",
        "total_expense_formatted": f"{total_expense:,.0f}",
        "net_balance_formatted": f"{net_balance:,.0f}",
    }


def _comparison(
    comparison_transactions: list[FakeTransaction], current_year: int, current_month: int
) -> tuple[str, int]:
    current_comparison = [
        item
        for item in comparison_transactions
        if item.date.year == current_year and item.date.month == current_month
    ]
    previous_target = date(current_year, current_month, 1) - timedelta(days=1)
    previous_comparison = [
        item
        for item in comparison_transactions
        if item.date.year == previous_target.year and item.date.month == previous_target.month
    ]
    average_month_count = len(
        {(item.date.year, item.date.month) for item in comparison_transactions}
    )
    current_summary = _demo_expense_summary(current_comparison)
    previous_summary = _demo_expense_summary(previous_comparison)
    all_summary = _demo_expense_summary(comparison_transactions)
    divisor = average_month_count or 1
    comparison_data_json = json.dumps(
        {
            "labels": [
                f"{current_year}年{current_month}月",
                f"{previous_target.year}年{previous_target.month}月",
                "全期間平均",
            ],
            "datasets": [
                {
                    "label": "収入",
                    "data": [current_summary[0], previous_summary[0], all_summary[0] / divisor],
                    "backgroundColor": "rgba(54, 162, 235, 0.7)",
                },
                {
                    "label": "支出",
                    "data": [current_summary[1], previous_summary[1], all_summary[1] / divisor],
                    "backgroundColor": CHART_COLORS["expense_bar"],
                },
                {
                    "label": "収支",
                    "data": [current_summary[2], previous_summary[2], all_summary[2] / divisor],
                    "backgroundColor": "rgba(40, 167, 69, 0.7)",
                },
            ],
        }
    )
    return comparison_data_json, average_month_count


def get_expenses_context(params: QueryDict | None = None) -> dict[str, object]:
    """実画面と同じ検索・表示切替を適用した家計簿デモコンテキストを返す。"""
    query = params if params is not None else QueryDict("")
    transactions = _demo_expense_transactions()
    period = _period(query)
    filters = parse_filters(query, query.get("sort_by", "date_desc"), demo=True)
    filtered_transactions = _filtered(
        filters, [item for item in transactions if period.matches(item)]
    )
    sort_by = _sort(query, filtered_transactions)
    per_page = page_size(query)
    categories = _categories()
    context: dict[str, object] = {
        **period.context(),
        **display_filters(filters, query, demo=True),
        **_totals(filtered_transactions),
        "transactions_page": Paginator(filtered_transactions, per_page).get_page(query.get("page")),
        "transactions_count": len(filtered_transactions),
        "user_categories": categories,
        "user_payment_methods": _methods(),
        "per_page": per_page,
        "per_page_options": PAGE_SIZES,
        "sort_by": sort_by,
    }
    current_year, current_month = period.current_year, period.current_month
    if current_month is None:
        context.update(
            {
                "current_year": current_year,
                "year_range": list(range(current_year - 5, current_year + 3)),
                "monthly_chart_data_json": _demo_monthly_chart_data(filtered_transactions),
            }
        )
        return context

    context.update(_monthly_charts(filtered_transactions, categories, current_year, current_month))
    comparison, count = _comparison(
        _filtered(filters, transactions, include_exact_date=False), current_year, current_month
    )
    context.update(comparison_data_json=comparison, comparison_average_month_count=count)
    return context


def _monthly_charts(
    filtered_transactions: list[FakeTransaction],
    categories: list[FakeCategory],
    current_year: int,
    current_month: int,
) -> dict[str, str]:
    expenses, balances = _demo_daily_chart_data(filtered_transactions, current_year, current_month)
    return {
        "category_data_json": _demo_category_chart_data(filtered_transactions, categories),
        "major_category_data_json": _demo_major_category_chart_data(filtered_transactions),
        "expense_data_json": expenses,
        "balance_data_json": balances,
    }


def get_recurring_payments_context() -> dict[str, object]:
    """定期支払いの条件と金額の例を用意する。"""
    recurring_payments = [
        FakeRecurringPayment(
            1,
            "家賃",
            85000,
            "expense",
            "住居費",
            "口座振替",
            "monthly",
            days_of_month=[1],
            is_active=True,
            last_executed=date(2026, 3, 1),
        ),
        FakeRecurringPayment(
            2,
            "ジム月会費",
            7700,
            "expense",
            "健康",
            "カード",
            "monthly",
            days_of_month=[20],
            is_active=True,
            last_executed=date(2026, 3, 20),
        ),
        FakeRecurringPayment(
            3,
            "保険料",
            9710,
            "expense",
            "保険",
            "口座振替",
            "monthly",
            days_of_month=[1],
            is_active=True,
            last_executed=date(2026, 3, 1),
        ),
        FakeRecurringPayment(
            4,
            "交通費（定期）",
            9800,
            "expense",
            "交通",
            "カード",
            "monthly",
            days_of_month=[10],
            is_active=True,
            last_executed=date(2026, 3, 10),
        ),
        FakeRecurringPayment(
            5,
            "サブスクA",
            980,
            "expense",
            "娯楽",
            "カード",
            "monthly",
            days_of_month=[5],
            is_active=False,
            last_executed=date(2026, 2, 5),
        ),
        FakeRecurringPayment(
            6,
            "給与",
            280000,
            "income",
            "収入",
            "銀行振込",
            "monthly",
            days_of_month=[25],
            is_active=True,
            last_executed=date(2026, 3, 25),
        ),
    ]
    return {"recurring_payments": recurring_payments}


# ---------------------------------------------------------------------------
# ホーム（統合ダッシュボード）デモデータ
# ---------------------------------------------------------------------------
