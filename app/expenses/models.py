"""取引・予算・支払いの保存形式。"""

from __future__ import annotations

import calendar
import datetime as dt
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, ClassVar

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.core.validators import MaxLengthValidator
from django.db import models

if TYPE_CHECKING:
    from auth_app.models import CustomUser


class PaymentMethod(models.Model):
    """取引で選べる支払方法。"""

    if TYPE_CHECKING:
        usage: list[int]
        in_use: bool
        counts: str
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int
        id: int

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="payment_methods"
    )
    name: models.CharField[str, str] = models.CharField(max_length=20)
    sort_order: models.PositiveIntegerField[int, int] = models.PositiveIntegerField(
        default=0, verbose_name="表示順"
    )
    hidden: models.BooleanField[bool, bool] = models.BooleanField(default=False)

    class Meta:
        ordering: ClassVar[list[str]] = ["sort_order", "pk"]

    def __str__(self) -> str:
        return self.name


class Category(models.Model):
    """取引を集計するための分類と表示色。"""

    if TYPE_CHECKING:
        usage: list[int]
        in_use: bool
        counts: str
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int
        id: int
        effective_chart_color: str

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="categories"
    )
    name: models.CharField[str, str] = models.CharField(max_length=20)
    chart_color: models.CharField[str, str] = models.CharField(
        max_length=7, blank=True, default="", help_text="グラフ表示色（例: #FF6B6B）"
    )
    sort_order: models.PositiveIntegerField[int, int] = models.PositiveIntegerField(
        default=0, verbose_name="表示順"
    )
    hidden: models.BooleanField[bool, bool] = models.BooleanField(default=False)

    class Meta:
        ordering: ClassVar[list[str]] = ["sort_order", "pk"]

    def __str__(self) -> str:
        return self.name


class Transaction(models.Model):
    """収支と振替を記録する一件の取引。"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int
        payment_method: models.ForeignKey[PaymentMethod, PaymentMethod]
        payment_method_id: int
        category: models.ForeignKey[Category, Category]
        category_id: int
        id: int

    TRANSACTION_TYPE_CHOICES: ClassVar[list[tuple[str, str]]] = [
        ("expense", "支出"),
        ("income", "収入"),
        ("no_change", "変動なし"),
    ]
    MAJOR_CATEGORY_TYPE_CHOICES: ClassVar[list[tuple[str, str]]] = [
        ("variable", "変動費"),
        ("fixed", "固定費"),
        ("special", "特別費"),
    ]
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="transactions"
    )
    amount: models.DecimalField[int | str | Decimal, Decimal] = models.DecimalField(
        max_digits=10, decimal_places=2
    )
    date: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField()
    transaction_type: models.CharField[str, str] = models.CharField(
        max_length=10, choices=TRANSACTION_TYPE_CHOICES
    )
    payment_method = models.ForeignKey(PaymentMethod, on_delete=models.RESTRICT)
    purpose: models.CharField[str, str] = models.CharField(max_length=100)
    major_category: models.CharField[str, str] = models.CharField(
        max_length=10, choices=MAJOR_CATEGORY_TYPE_CHOICES
    )
    category = models.ForeignKey(Category, on_delete=models.RESTRICT)
    purpose_description: models.TextField[str, str] = models.TextField()

    def __str__(self) -> str:
        return f"{self.user.email} - {self.amount} - {self.transaction_type}"


class RecurringPayment(models.Model):
    """指定した周期に従って取引を作る設定。"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int
        category: models.ForeignKey[Category, Category]
        category_id: int
        payment_method: models.ForeignKey[PaymentMethod, PaymentMethod]
        payment_method_id: int

        get_frequency_display: Callable[[], str]

        id: int

    FREQUENCY_CHOICES: ClassVar[list[tuple[str, str]]] = [
        ("daily", "毎日"),
        ("weekly", "毎週"),
        ("monthly", "毎月"),
        ("yearly", "毎年"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="recurring_payments",
    )
    purpose: models.CharField[str, str] = models.CharField(max_length=100)
    amount: models.DecimalField[int | str | Decimal, Decimal] = models.DecimalField(
        max_digits=10, decimal_places=2
    )
    transaction_type: models.CharField[str, str] = models.CharField(
        max_length=10,
        choices=Transaction.TRANSACTION_TYPE_CHOICES,
        default="expense",
    )
    major_category: models.CharField[str, str] = models.CharField(
        max_length=10,
        choices=Transaction.MAJOR_CATEGORY_TYPE_CHOICES,
        default="fixed",
    )
    category = models.ForeignKey(Category, on_delete=models.RESTRICT)
    payment_method = models.ForeignKey(PaymentMethod, on_delete=models.RESTRICT)
    purpose_description: models.TextField[str, str] = models.TextField(blank=True, default="")
    frequency: models.CharField[str, str] = models.CharField(
        max_length=10, choices=FREQUENCY_CHOICES
    )
    days_of_week: ArrayField[list[int], list[int]] = ArrayField(
        models.IntegerField(),
        default=list,
        blank=True,
        validators=[MaxLengthValidator(7)],
        help_text="曜日リスト（0=月曜, 6=日曜）。毎週の場合に使用。最大7つ。",
    )
    days_of_month: ArrayField[list[int], list[int]] = ArrayField(
        models.IntegerField(),
        default=list,
        blank=True,
        validators=[MaxLengthValidator(7)],
        help_text="日リスト（1-31）。毎月・毎年の場合に使用。最大7つ。",
    )
    month_of_year: models.IntegerField[int | None, int | None] = models.IntegerField(
        null=True,
        blank=True,
        help_text="月（1-12）。毎年の場合に使用。",
    )
    is_active: models.BooleanField[bool, bool] = models.BooleanField(default=True)
    last_executed: models.DateField[dt.date | None, dt.date | None] = models.DateField(
        null=True, blank=True
    )
    created_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        auto_now_add=True
    )

    def __str__(self) -> str:
        return f"{self.purpose} - {self.get_frequency_display()}"

    def should_execute_on(self, target_date: date) -> bool:
        """指定日に実行すべきかどうかを判定する"""

        if not self.is_active or (self.last_executed and self.last_executed >= target_date):
            return False

        if self.frequency == "daily":
            return True
        if self.frequency == "weekly":
            # 曜日リストのいずれかに一致すれば実行
            days = self.days_of_week if self.days_of_week else [0]
            return target_date.weekday() in days
        if self.frequency not in ("monthly", "yearly"):
            return False
        if self.frequency == "yearly" and target_date.month != (self.month_of_year or 1):
            return False

        # 指定日が存在しない月は月末日に繰り上げて実行する。
        last_day = calendar.monthrange(target_date.year, target_date.month)[1]
        return any(target_date.day == min(day, last_day) for day in self.days_of_month or [1])


class Budget(models.Model):
    """月予算。カテゴリ別、または全体（category=None）の月あたり予算額を保持する。

    当月の支出（Transaction の expense）と突き合わせて消化状況を表示する。
    """

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int
        category: models.ForeignKey[Category | None, Category | None]
        category_id: int | None

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="budgets",
    )
    # None のときは全体予算（カテゴリ横断の月予算）
    category = models.ForeignKey(
        Category,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="budgets",
    )
    amount: models.DecimalField[int | str | Decimal, Decimal] = models.DecimalField(
        max_digits=10, decimal_places=2
    )
    created_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        auto_now_add=True
    )
    updated_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(auto_now=True)

    class Meta:
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(
                fields=["user", "category"],
                name="unique_budget_per_category",
            ),
            # 全体予算（category=None）はユーザーごとに1件だけ
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(category__isnull=True),
                name="unique_overall_budget_per_user",
            ),
        ]
        verbose_name = "予算"
        verbose_name_plural = "予算"

    def __str__(self) -> str:
        target = self.category.name if self.category else "全体"
        return f"{self.user} の予算（{target}）: {self.amount}"
