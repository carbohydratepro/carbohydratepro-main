"""家計簿の一覧と各種登録画面。"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q, QuerySet
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from app.life.overview import forecast
from app.ordering import move_owned_item, next_sort_order
from app.panels import panel, with_list
from auth_app.models import CustomUser
from project.request_types import SettingsRequest, signed_in_user

from ..bulk_delete import bulk_delete_response
from ..deletion import archive_and_delete
from . import selectors, services
from .forms import CategoryForm, PaymentMethodForm, RecurringPaymentForm, TransactionForm
from .models import Budget, Category, PaymentMethod, RecurringPayment, Transaction
from .query import PAGE_SIZES, TransactionFilters, display_filters, page_size, parse_filters


def _parse_budget_amount(raw: str) -> Decimal | None:
    """予算額の文字列を検証して Decimal を返す。不正なら None。"""
    try:
        amount = Decimal(str(raw))
    except InvalidOperation, TypeError, ValueError:
        return None
    if amount <= 0 or amount > Decimal("99999999"):
        return None
    return amount


def _render_expenses_list(
    request: HttpRequest,
    context: dict[str, object],
) -> HttpResponse:
    """グラフ絞り込み時は取引一覧だけを返す。"""
    template_name = (
        "app/expenses/_transaction_list.html"
        if request.headers.get("X-Requested-With") == "XMLHttpRequest" and request.method == "GET"
        else "app/expenses/list.html"
    )
    return render(request, template_name, context)


@login_required
def budget_view(request: HttpRequest) -> HttpResponse:
    """予算画面。全体・カテゴリ別の月予算を設定し、当月の消化状況を表示する。"""
    owner = signed_in_user(request)
    if request.method == "POST":
        action = request.POST.get("action")

        if action == "set_overall":
            amount = _parse_budget_amount(request.POST.get("amount", ""))
            if amount is None:
                messages.error(request, "予算額は1以上の数値で入力してください。")
            else:
                Budget.objects.update_or_create(
                    user=owner,
                    category=None,
                    defaults={"amount": amount},
                )
                messages.success(request, "全体予算を設定しました。")
            return redirect("budget")

        if action == "set_category":
            category = get_object_or_404(Category, id=request.POST.get("category_id"), user=owner)
            amount = _parse_budget_amount(request.POST.get("amount", ""))
            if amount is None:
                messages.error(request, "予算額は1以上の数値で入力してください。")
            else:
                Budget.objects.update_or_create(
                    user=owner,
                    category=category,
                    defaults={"amount": amount},
                )
                messages.success(request, f"「{category.name}」の予算を設定しました。")
            return redirect("budget")

        if action == "delete_overall":
            Budget.objects.filter(user=owner, category=None).delete()
            messages.success(request, "全体予算を解除しました。")
            return redirect("budget")

        if action == "delete_category":
            category = get_object_or_404(Category, id=request.POST.get("category_id"), user=owner)
            Budget.objects.filter(user=owner, category=category).delete()
            messages.success(request, f"「{category.name}」の予算を解除しました。")
            return redirect("budget")

    today = timezone.localdate()

    overview = selectors.build_budget_overview(owner, today.year, today.month)
    context = {
        "target_month": today.strftime("%Y年%m月"),
        "forecast": forecast(owner, today, overview["overall"]),
        **overview,
    }
    return render(request, "app/expenses/budget.html", context)


@login_required
@panel
def expenses_list(request: HttpRequest) -> HttpResponse:
    """指定した期間の家計簿と集計を表示する。"""
    active_user = signed_in_user(request)
    sort_by = request.GET.get("sort_by", "date_desc")
    filters = parse_filters(request.GET, sort_by)
    if request.GET.get("view_mode") == "year":
        return _annual_view(request, active_user, filters)
    return _monthly_view(request, active_user, filters)


def _focus_page(
    request: HttpRequest, transactions_qs: QuerySet[Transaction], sort_by: str, per_page: int
) -> str | None:
    page = request.GET.get("page")
    focus = request.GET.get("focus", "")
    if (
        not page
        and sort_by == "date_desc"
        and focus.isascii()
        and focus.isdecimal()
        and len(focus) <= 18
    ):
        # Same ordering as date_desc, including ties. Only count the owner's filtered rows.
        when = transactions_qs.filter(pk=int(focus)).values_list("date", flat=True).first()
        if when:
            ahead = transactions_qs.filter(
                Q(date__gt=when) | Q(date=when, pk__gt=int(focus))
            ).count()
            page = str(1 + ahead // per_page)
    return page


def _month_charts(
    active_user: CustomUser,
    transactions_qs: QuerySet[Transaction],
    period: tuple[datetime, datetime, list[str]],
    common_filter_kwargs: TransactionFilters,
) -> dict[str, object]:
    start_date, end_date, date_range = period
    category_data_json = selectors.build_category_chart_data(transactions_qs)
    major_category_data_json = selectors.build_major_category_chart_data(transactions_qs)
    expense_data_json, balance_data_json = selectors.build_daily_chart_data(
        transactions_qs, date_range
    )
    comparison_data_json, comparison_average_month_count = (
        selectors.build_month_comparison_chart_data(
            active_user,
            start_date,
            end_date,
            **common_filter_kwargs,
        )
    )

    return {
        "category_data_json": category_data_json,
        "major_category_data_json": major_category_data_json,
        "expense_data_json": expense_data_json,
        "balance_data_json": balance_data_json,
        "comparison_data_json": comparison_data_json,
        "comparison_average_month_count": comparison_average_month_count,
    }


def _annual_view(
    request: HttpRequest, active_user: CustomUser, common_filter_kwargs: TransactionFilters
) -> HttpResponse:
    per_page = page_size(request.GET)
    sort_by = common_filter_kwargs["sort_by"]
    filter_context = display_filters(common_filter_kwargs, request.GET)
    start_date, end_date, current_year = selectors.get_year_date_range(
        request.GET.get("target_date")
    )
    transactions_qs = selectors.get_transactions(
        active_user, start_date, end_date, **common_filter_kwargs
    )
    paginator = Paginator(transactions_qs, per_page)
    transactions_page = paginator.get_page(request.GET.get("page"))
    if request.method == "GET" and request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return _render_expenses_list(
            request,
            {
                "transactions_count": paginator.count,
                "transactions_page": transactions_page,
                **filter_context,
            },
        )
    summary = selectors.get_summary(transactions_qs)
    monthly_chart_data_json = selectors.build_monthly_chart_data(transactions_qs, current_year)
    current_month_str = timezone.localdate().strftime("%Y-%m")

    return _render_expenses_list(
        request,
        {
            "view_mode": "year",
            "current_year": current_year,
            "year_range": list(range(current_year - 5, current_year + 3)),
            "monthly_chart_data_json": monthly_chart_data_json,
            "transactions_page": transactions_page,
            "transactions_count": paginator.count,
            "total_income": summary["total_income"],
            "total_expense": summary["total_expense"],
            "net_balance": summary["net_balance"],
            "total_income_formatted": f"{float(summary['total_income']):,.0f}",
            "total_expense_formatted": f"{float(summary['total_expense']):,.0f}",
            "net_balance_formatted": f"{float(summary['net_balance']):,.0f}",
            "target_month": f"{current_year}年",
            "user_categories": selectors.get_categories(active_user),
            "user_payment_methods": selectors.get_payment_methods(active_user),
            "default_target_date": str(current_year),
            "per_page": per_page,
            "per_page_options": PAGE_SIZES,
            "sort_by": sort_by,
            "year_for_toggle": current_year,
            "month_for_toggle": current_month_str,
            **filter_context,
        },
    )


def _monthly_view(
    request: HttpRequest, active_user: CustomUser, common_filter_kwargs: TransactionFilters
) -> HttpResponse:
    per_page = page_size(request.GET)
    sort_by = common_filter_kwargs["sort_by"]
    filter_context = display_filters(common_filter_kwargs, request.GET)
    # 月表示モード
    start_date, end_date, date_range = selectors.get_date_range(request.GET.get("target_date"))
    transactions_qs = selectors.get_transactions(
        active_user, start_date, end_date, **common_filter_kwargs
    )
    paginator = Paginator(transactions_qs, per_page)
    page = _focus_page(request, transactions_qs, sort_by, per_page)
    transactions_page = paginator.get_page(page)
    if request.method == "GET" and request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return _render_expenses_list(
            request,
            {
                "transactions_count": paginator.count,
                "transactions_page": transactions_page,
                **filter_context,
            },
        )
    summary = selectors.get_summary(transactions_qs)

    return _render_expenses_list(
        request,
        {
            "view_mode": "month",
            "transactions_page": transactions_page,
            "transactions_count": paginator.count,
            **_month_charts(
                active_user,
                transactions_qs,
                (start_date, end_date, date_range),
                common_filter_kwargs=common_filter_kwargs,
            ),
            "total_income": summary["total_income"],
            "total_expense": summary["total_expense"],
            "net_balance": summary["net_balance"],
            "total_income_formatted": f"{float(summary['total_income']):,.0f}",
            "total_expense_formatted": f"{float(summary['total_expense']):,.0f}",
            "net_balance_formatted": f"{float(summary['net_balance']):,.0f}",
            "target_month": start_date.strftime("%Y年%m月"),
            "user_categories": selectors.get_categories(active_user),
            "user_payment_methods": selectors.get_payment_methods(active_user),
            "default_target_date": start_date.strftime("%Y-%m"),
            "per_page": per_page,
            "per_page_options": PAGE_SIZES,
            "sort_by": sort_by,
            "year_for_toggle": start_date.year,
            "month_for_toggle": start_date.strftime("%Y-%m"),
            **filter_context,
        },
    )


@login_required
@with_list(expenses_list)
def create_expenses(request: HttpRequest) -> HttpResponse:
    """取引を本人の家計簿に追加する。"""
    owner = signed_in_user(request)
    if request.method == "POST":
        form = TransactionForm(request.POST, user=owner)
        if form.is_valid():
            transaction = form.save(commit=False)
            transaction.user = owner
            transaction.save()
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"success": True})
            return redirect("expense_list")
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"success": False, "errors": form.errors})
    else:
        form = TransactionForm(user=owner)

    return render(request, "app/expenses/create_modal.html", {"form": form})


@dataclass
class _ExpenseSettings:
    """支払方法と用途のフォームにエラー時の入力と編集対象を保持する。"""

    payment_form: PaymentMethodForm = field(
        default_factory=lambda: PaymentMethodForm(prefix="payment")
    )
    purpose_form: CategoryForm = field(default_factory=lambda: CategoryForm(prefix="purpose"))
    edit_payment_instance: PaymentMethod | None = None
    edit_purpose_instance: Category | None = None

    def submit(self, request: SettingsRequest, owner: CustomUser) -> bool:
        """保存後に一覧へ戻れる場合だけ真を返す。"""
        if "payment_id" in request.POST:
            return self._payment(request, owner)
        if "purpose_id" in request.POST:
            return self._category(request, owner)
        return self._create(request, owner)

    def _payment(self, request: SettingsRequest, owner: CustomUser) -> bool:
        payment = get_object_or_404(PaymentMethod, id=request.POST.get("payment_id"), user=owner)
        if "move_payment" in request.POST:
            request.settings_saved = move_owned_item(
                PaymentMethod,
                owner,
                payment.pk,
                request.POST.get("direction", ""),
            )
            return True
        if "edit_payment" in request.POST:
            self.payment_form = PaymentMethodForm(request.POST, instance=payment, prefix="payment")
            if self.payment_form.is_valid():
                self.payment_form.save()
                request.settings_saved = True
                return True
            self.edit_payment_instance = payment
        elif "delete_payment" in request.POST:
            messages.info(request, services.retire(owner, payment, request.POST))
            request.settings_saved = True
            return True

        return False

    def _category(self, request: SettingsRequest, owner: CustomUser) -> bool:
        purpose = get_object_or_404(Category, id=request.POST.get("purpose_id"), user=owner)
        if "move_purpose" in request.POST:
            request.settings_saved = move_owned_item(
                Category,
                owner,
                purpose.pk,
                request.POST.get("direction", ""),
            )
            return True
        if "edit_purpose" in request.POST:
            self.purpose_form = CategoryForm(request.POST, instance=purpose, prefix="purpose")
            if self.purpose_form.is_valid():
                updated = self.purpose_form.save(commit=False)
                # 「自動で色分け」チェック時は色を未設定に戻す（IDに応じた既定色を使う）
                if request.POST.get("purpose-auto_color"):
                    updated.chart_color = ""
                updated.save()
                request.settings_saved = True
                return True
            self.edit_purpose_instance = purpose
        elif "delete_purpose" in request.POST:
            messages.info(request, services.retire(owner, purpose, request.POST))
            request.settings_saved = True
            return True

        return False

    def _create(self, request: SettingsRequest, owner: CustomUser) -> bool:
        if "payment" in request.POST:
            self.payment_form = PaymentMethodForm(request.POST, prefix="payment")
            if services.is_payment_method_limit_reached(owner):
                self.payment_form.add_error(
                    None, f"支払方法の登録上限数は{services.PAYMENT_METHOD_LIMIT}件です。"
                )
            elif self.payment_form.is_valid():
                new_payment = self.payment_form.save(commit=False)
                new_payment.user = owner
                new_payment.sort_order = next_sort_order(PaymentMethod, owner)
                new_payment.save()
                request.settings_saved = True
                return True

        elif "purpose" in request.POST:
            self.purpose_form = CategoryForm(request.POST, prefix="purpose")
            if services.is_category_limit_reached(owner):
                self.purpose_form.add_error(
                    None, f"使用用途の登録上限数は{services.CATEGORY_LIMIT}件です。"
                )
            elif self.purpose_form.is_valid():
                new_purpose = self.purpose_form.save(commit=False)
                new_purpose.user = owner
                new_purpose.sort_order = next_sort_order(Category, owner)
                new_purpose.save()
                request.settings_saved = True
                return True

        return False


@login_required
def expenses_settings(request: SettingsRequest) -> HttpResponse:
    """支払方法とカテゴリを管理する。"""
    owner = signed_in_user(request)
    payments = list(selectors.get_payment_methods(owner))
    # 各カテゴリに実効グラフ色（設定色 or ID由来の既定色）を付与してテンプレートへ渡す
    purposes = list(selectors.get_categories(owner))
    for purpose in purposes:
        purpose.effective_chart_color = selectors.get_effective_category_color(purpose)

    forms = _ExpenseSettings()
    if request.method == "POST" and forms.submit(request, owner):
        return redirect("expenses_settings")

    services.usage_counts(owner, payments, purposes)
    return render(
        request,
        "app/expenses/settings.html",
        {
            "payment_form": forms.payment_form,
            "purpose_form": forms.purpose_form,
            "payments": payments,
            "purposes": purposes,
            "edit_payment_instance": forms.edit_payment_instance,
            "edit_purpose_instance": forms.edit_purpose_instance,
        },
    )


@login_required
@with_list(expenses_list)
def edit_expenses(request: HttpRequest, transaction_id: int) -> HttpResponse:
    """本人の指定した取引を更新する。"""
    owner = signed_in_user(request)
    transaction = get_object_or_404(Transaction, id=transaction_id, user=owner)
    if request.method == "POST":
        form = TransactionForm(request.POST, instance=transaction, user=owner)
        if form.is_valid():
            form.save()
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"success": True})
            return redirect("expense_list")
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"success": False, "errors": form.errors})
    else:
        form = TransactionForm(instance=transaction, user=owner)

    return render(
        request, "app/expenses/edit_modal.html", {"form": form, "transaction": transaction}
    )


@login_required
@with_list(expenses_list)
def delete_expenses(request: HttpRequest, transaction_id: int) -> HttpResponse:
    """削除履歴を残して取引を削除する。"""
    owner = signed_in_user(request)

    transaction = get_object_or_404(Transaction, id=transaction_id, user=owner)
    if request.method == "POST":
        archive_and_delete(transaction, owner)
        if request.headers.get("X-App-View") == "1":
            return JsonResponse({"success": True})
        messages.success(request, "取引を削除しました。ごみ箱から元に戻せます。")
    return redirect("expense_list")


@login_required
def bulk_delete_expenses(request: HttpRequest) -> JsonResponse:
    """取引の一括削除（選択モード用）"""

    return bulk_delete_response(request, Transaction)


@login_required
def recurring_payment_list(request: HttpRequest) -> HttpResponse:
    """登録済みの定期支払いを表示する。"""
    return render(
        request,
        "app/expenses/recurring_list.html",
        {
            "recurring_payments": selectors.get_recurring_payments(signed_in_user(request)),
        },
    )


@login_required
def create_recurring_payment(request: HttpRequest) -> HttpResponse:
    """新しい定期支払いを登録する。"""
    owner = signed_in_user(request)
    if request.method == "POST":
        form = RecurringPaymentForm(request.POST, user=owner)
        if form.is_valid():
            recurring = form.save(commit=False)
            recurring.user = owner
            recurring.save()
            return redirect("recurring_payment_list")
    else:
        form = RecurringPaymentForm(user=owner)

    return render(
        request,
        "app/expenses/recurring_form.html",
        {
            "form": form,
            "is_edit": False,
        },
    )


@login_required
def edit_recurring_payment(request: HttpRequest, recurring_id: int) -> HttpResponse:
    """定期支払いの内容と実行条件を更新する。"""
    owner = signed_in_user(request)
    recurring = get_object_or_404(RecurringPayment, id=recurring_id, user=owner)
    if request.method == "POST":
        form = RecurringPaymentForm(request.POST, instance=recurring, user=owner)
        if form.is_valid():
            form.save()
            return redirect("recurring_payment_list")
    else:
        form = RecurringPaymentForm(instance=recurring, user=owner)

    return render(
        request,
        "app/expenses/recurring_form.html",
        {
            "form": form,
            "recurring": recurring,
            "is_edit": True,
        },
    )


@login_required
def delete_recurring_payment(request: HttpRequest, recurring_id: int) -> HttpResponse:
    """本人の定期支払いを削除する。"""
    owner = signed_in_user(request)

    recurring = get_object_or_404(RecurringPayment, id=recurring_id, user=owner)
    if request.method == "POST":
        archive_and_delete(recurring, owner)
        messages.success(request, "定期支払いを削除しました。ごみ箱から元に戻せます。")
    return redirect("recurring_payment_list")


@login_required
def toggle_recurring_payment(request: HttpRequest, recurring_id: int) -> HttpResponse:
    """定期支払いを有効または停止に切り替える。"""
    recurring = get_object_or_404(RecurringPayment, id=recurring_id, user=request.user)
    if request.method == "POST":
        recurring.is_active = not recurring.is_active
        recurring.save(update_fields=["is_active"])
    return redirect("recurring_payment_list")
