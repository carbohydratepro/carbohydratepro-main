"""実際の家計簿とデモで共通の絞り込みとページ表示。"""

from datetime import date
from typing import TypedDict

from django.http import QueryDict

PAGE_SIZES = ["10", "20", "50", "100"]


class TransactionFilters(TypedDict):
    """月別・年別の一覧と集計に共通の絞り込み条件。"""

    search: str
    transaction_type: str
    major_category: str
    category_ids: list[int]
    excluded_category_ids: list[int]
    payment_method_ids: list[int]
    excluded_payment_method_ids: list[int]
    exact_date: str
    sort_by: str


def _selected_ids(query: QueryDict, name: str) -> list[int]:
    """重複と不正値を除いた複数選択IDを取得する。"""
    selected: list[int] = []
    for raw_value in query.getlist(name):
        try:
            value = int(raw_value)
        except TypeError, ValueError:
            continue
        if value > 0 and value not in selected:
            selected.append(value)
    return selected


def _selected_date(query: QueryDict) -> str:
    raw_value = query.get("date", "")
    try:
        return date.fromisoformat(raw_value).isoformat() if raw_value else ""
    except ValueError:
        return ""


def page_size(query: QueryDict) -> int:
    """許可した表示件数以外は20件で表示する。"""
    value = query.get("per_page", "20")
    return int(value) if value in PAGE_SIZES else 20


def parse_filters(query: QueryDict, sort_by: str, *, demo: bool = False) -> TransactionFilters:
    """検索条件の型と重複を整理する。"""
    search_query = query.get("search", "")
    if demo:
        search_query = search_query.strip()
    filter_transaction_type = query.get("transaction_type", "")
    filter_major_category = query.get("major_category", "")
    filter_categories = _selected_ids(query, "category")
    excluded_categories = _selected_ids(query, "exclude_category")
    filter_payment_methods = _selected_ids(query, "payment_method")
    excluded_payment_methods = _selected_ids(query, "exclude_payment_method")
    filter_date = _selected_date(query)
    return {
        "search": search_query,
        "transaction_type": filter_transaction_type,
        "major_category": filter_major_category,
        "category_ids": filter_categories,
        "excluded_category_ids": excluded_categories,
        "payment_method_ids": filter_payment_methods,
        "excluded_payment_method_ids": excluded_payment_methods,
        "exact_date": filter_date,
        "sort_by": sort_by,
    }


def display_filters(
    filters: TransactionFilters, query: QueryDict, *, demo: bool = False
) -> dict[str, object]:
    """選択状況とページ移動に必要な値を組み立てる。"""
    filter_category = str(filters["category_ids"][0]) if len(filters["category_ids"]) == 1 else ""
    filter_payment_method = (
        str(filters["payment_method_ids"][0]) if len(filters["payment_method_ids"]) == 1 else ""
    )

    has_active_filters = bool(
        filters["search"]
        or filters["transaction_type"]
        or filters["major_category"]
        or filters["category_ids"]
        or filters["excluded_category_ids"]
        or filters["payment_method_ids"]
        or filters["excluded_payment_method_ids"]
        or filters["exact_date"]
    )
    pagination_params = query.copy()
    pagination_params.pop("page", None)
    if not demo:
        pagination_params.pop("focus", None)
    pagination_query = pagination_params.urlencode()

    return {
        "search_query": filters["search"],
        "filter_transaction_type": filters["transaction_type"],
        "filter_major_category": filters["major_category"],
        "filter_category": filter_category,
        "filter_payment_method": filter_payment_method,
        "filter_categories": filters["category_ids"],
        "excluded_categories": filters["excluded_category_ids"],
        "filter_payment_methods": filters["payment_method_ids"],
        "excluded_payment_methods": filters["excluded_payment_method_ids"],
        "filter_date": filters["exact_date"],
        "has_active_filters": has_active_filters,
        "pagination_query": pagination_query,
    }
