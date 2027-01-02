"""生活管理のデータに対する管理画面の登録。"""

from __future__ import annotations

from django.contrib import admin
from django.forms import ModelForm
from django.http import HttpRequest

from project.admin_types import Inline, ModelAdmin

from .cooking.models import CookingDish, CookingHistory, CookingStep
from .expenses.models import Category, PaymentMethod, RecurringPayment, Transaction
from .memo.models import Memo
from .models import ContactMessage
from .shopping.models import ShoppingItem
from .task.models import Task, TaskLabel


@admin.register(ContactMessage)
class ContactMessageAdmin(ModelAdmin[ContactMessage]):
    """問い合わせの対応状況を管理する。"""

    list_display = ("inquiry_type", "subject", "user", "created_at", "status")
    search_fields = ("subject", "message", "user__username", "user__email")
    list_filter = ("inquiry_type", "status", "created_at")
    readonly_fields = ("created_at", "is_resolved")

    def save_model(
        self,
        request: HttpRequest,
        obj: ContactMessage,
        form: ModelForm[ContactMessage],
        change: bool,
    ) -> None:
        obj.is_resolved = obj.status == "resolved"
        super().save_model(request, obj, form, change)


# Expenses関連
@admin.register(Transaction)
class TransactionAdmin(ModelAdmin[Transaction]):
    """取引の検索と絞り込み。"""

    list_display = ("date", "user", "transaction_type", "amount", "category", "payment_method")
    search_fields = ("purpose", "purpose_description", "user__username")
    list_filter = ("transaction_type", "major_category", "date")


@admin.register(PaymentMethod)
class PaymentMethodAdmin(ModelAdmin[PaymentMethod]):
    """支払方法の管理。"""

    list_display = ("name", "user")
    search_fields = ("name", "user__username")


@admin.register(Category)
class CategoryAdmin(ModelAdmin[Category]):
    """カテゴリの管理。"""

    list_display = ("name", "user")
    search_fields = ("name", "user__username")


@admin.register(RecurringPayment)
class RecurringPaymentAdmin(ModelAdmin[RecurringPayment]):
    """定期支払いの管理。"""

    list_display = ("purpose", "user", "amount", "frequency", "is_active", "last_executed")
    search_fields = ("purpose", "user__username")
    list_filter = ("frequency", "is_active", "user")


# Memo関連
@admin.register(Memo)
class MemoAdmin(ModelAdmin[Memo]):
    """メモの検索と管理。"""

    list_display = ("title", "memo_type", "user", "is_favorite", "created_date", "updated_date")
    search_fields = ("title", "content", "user__username")
    list_filter = ("memo_type", "is_favorite", "created_date")


# Shopping関連
@admin.register(ShoppingItem)
class ShoppingItemAdmin(ModelAdmin[ShoppingItem]):
    """買い物の残数と状態の管理。"""

    list_display = ("title", "frequency", "status", "remaining_count", "threshold_count", "user")
    search_fields = ("title", "memo", "user__username")
    list_filter = ("frequency", "status", "user")


# Task関連
@admin.register(TaskLabel)
class TaskLabelAdmin(ModelAdmin[TaskLabel]):
    """予定ラベルの管理。"""

    list_display = ("name", "color", "user")
    search_fields = ("name", "user__username")
    list_filter = ("user",)


@admin.register(Task)
class TaskAdmin(ModelAdmin[Task]):
    """予定の検索と状態の管理。"""

    list_display = ("title", "user", "label", "status", "priority", "start_date", "end_date")
    search_fields = ("title", "description", "user__username")
    list_filter = ("status", "priority", "label", "user", "frequency")


class CookingStepInline(Inline[CookingStep, CookingDish]):
    """料理の編集時に表示する手順。"""

    model = CookingStep
    extra = 0


class CookingHistoryInline(Inline[CookingHistory, CookingDish]):
    """料理に紐付く調理履歴。"""

    model = CookingHistory
    extra = 0


@admin.register(CookingDish)
class CookingDishAdmin(ModelAdmin[CookingDish]):
    """手順と調理履歴を含む料理の管理。"""

    list_display = ("title", "user", "recipe_mode", "is_favorite", "updated_at")
    search_fields = ("title", "ingredients", "user__username", "user__email")
    list_filter = ("recipe_mode", "is_favorite", "updated_at")
    inlines = (CookingStepInline, CookingHistoryInline)
