"""ホームの月次表示に使用する収支。"""

from datetime import date
from decimal import Decimal


def monthly_balance(
    today: date, income: int | Decimal, expense: int | Decimal
) -> dict[str, str | int | Decimal]:
    """表示月、収入、支出と差額を同じ期間の値で返す。"""
    return {
        "income_total": income,
        "expense_total": expense,
        "balance_total": income - expense,
        "target_month": today.strftime("%Y年%m月"),
    }
