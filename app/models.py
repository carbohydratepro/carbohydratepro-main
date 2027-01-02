"""生活管理の共通モデルと各機能の公開モデル。"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from typing import TYPE_CHECKING, ClassVar
from uuid import UUID

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models

from .cooking.models import CookingDish, CookingHistory, CookingStep
from .diagrams.models import Diagram, DiagramImportWindow
from .expenses.models import Category, PaymentMethod, Transaction
from .habit.models import Habit, HabitRecord
from .memo.models import Memo
from .shopping.models import ShoppingItem
from .task.models import Task, TaskLabel

# Public imports retained for existing URL routes and callers.
if TYPE_CHECKING:
    from auth_app.models import CustomUser

__all__ = [
    "ActivityLog",
    "Category",
    "ContactMessage",
    "CookingDish",
    "CookingHistory",
    "CookingStep",
    "DeletedItem",
    "DeliveryReceipt",
    "Diagram",
    "DiagramImportWindow",
    "EditHistory",
    "Goal",
    "Habit",
    "HabitRecord",
    "HomePreference",
    "JournalEntry",
    "MealPlan",
    "Memo",
    "PaymentMethod",
    "PurchaseLink",
    "QuickTemplate",
    "ShoppingItem",
    "Task",
    "TaskLabel",
    "Transaction",
]


class ActivityLog(models.Model):
    """各画面へのアクセスと操作（追加・編集・削除等）を記録するモデル"""

    if TYPE_CHECKING:
        get_page_display: Callable[[], str]
        get_action_display: Callable[[], str]
        user: models.ForeignKey[CustomUser | None, CustomUser | None]
        user_id: int | None

    PAGE_CHOICES: ClassVar[list[tuple[str, str]]] = [
        ("home", "ホーム"),
        ("goals", "目標"),
        ("todo", "ToDoリスト"),
        ("workspace", "Workspace"),
        ("contact", "お問い合わせ"),
        ("trash", "削除履歴"),
        ("budget", "予算"),
        ("account", "アカウント"),
        ("expenses", "家計簿"),
        ("tasks", "タスク"),
        ("memos", "メモ"),
        ("shopping", "買うものリスト"),
        ("habits", "習慣トラッカー"),
        ("cooking", "料理記録"),
        ("demo", "デモ"),
    ]

    ACTION_CHOICES: ClassVar[list[tuple[str, str]]] = [
        ("view", "閲覧"),
        ("create", "追加"),
        ("edit", "編集"),
        ("delete", "削除"),
        ("settings", "設定保存"),
        ("toggle", "切替"),
    ]

    # Django の URL 定義のみ。実際の ID や検索条件は記録しない。
    route: models.CharField[str, str] = models.CharField(
        max_length=160, blank=True, default="", verbose_name="画面パターン"
    )
    page: models.CharField[str, str] = models.CharField(
        max_length=20, choices=PAGE_CHOICES, verbose_name="機能"
    )
    action: models.CharField[str, str] = models.CharField(
        max_length=20, choices=ACTION_CHOICES, verbose_name="操作"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="ユーザー",
    )
    accessed_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        auto_now_add=True, verbose_name="日時"
    )

    class Meta:
        ordering: ClassVar[list[str]] = ["-accessed_at"]
        verbose_name = "アクティビティログ"
        verbose_name_plural = "アクティビティログ"
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["page", "action", "accessed_at"]),
        ]

    def __str__(self) -> str:
        username = self.user.username if self.user else "不明"
        return (
            f"{self.get_page_display()} / {self.get_action_display()}"
            f" - {username} ({self.accessed_at})"
        )


class ContactMessage(models.Model):
    """問い合わせ内容と管理者の対応記録。"""

    if TYPE_CHECKING:
        get_inquiry_type_display: Callable[[], str]
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int
        id: int

    INQUIRY_TYPE_CHOICES: ClassVar[list[tuple[str, str]]] = [
        ("bug", "バグ報告"),
        ("improvement", "改善要望"),
        ("feature", "機能要望"),
        ("question", "質問"),
        ("other", "その他"),
    ]

    STATUS_CHOICES: ClassVar[list[tuple[str, str]]] = [
        ("open", "未対応"),
        ("in_progress", "対応中"),
        ("declined", "対応しない"),
        ("resolved", "対応済み"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="contact_messages"
    )
    inquiry_type: models.CharField[str, str] = models.CharField(
        max_length=20, choices=INQUIRY_TYPE_CHOICES, verbose_name="お問い合わせの種類"
    )
    subject: models.CharField[str, str] = models.CharField(max_length=200, verbose_name="件名")
    message: models.TextField[str, str] = models.TextField(verbose_name="お問い合わせ内容")
    created_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        auto_now_add=True, verbose_name="送信日時"
    )
    is_resolved: models.BooleanField[bool, bool] = models.BooleanField(
        default=False, verbose_name="対応済み"
    )
    status: models.CharField[str, str] = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default="open", verbose_name="ステータス"
    )
    admin_reply: models.TextField[str, str] = models.TextField(
        blank=True, verbose_name="管理者返信"
    )
    admin_reply_at: models.DateTimeField[dt.datetime | None, dt.datetime | None] = (
        models.DateTimeField(null=True, blank=True, verbose_name="返信日時")
    )

    class Meta:
        ordering: ClassVar[list[str]] = ["-created_at"]
        verbose_name = "お問い合わせ"
        verbose_name_plural = "お問い合わせ"

    def __str__(self) -> str:
        return f"{self.get_inquiry_type_display()} - {self.subject} ({self.user.email})"


class DeletedItem(models.Model):
    """ユーザーが削除したデータを復元するための最新履歴。"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="deleted_items",
        verbose_name="ユーザー",
    )
    object_type: models.CharField[str, str] = models.CharField(
        max_length=40, verbose_name="データ種別"
    )
    object_label: models.CharField[str, str] = models.CharField(
        max_length=40, verbose_name="表示種別"
    )
    object_name: models.CharField[str, str] = models.CharField(
        max_length=200, verbose_name="表示名"
    )
    payload = models.JSONField(encoder=DjangoJSONEncoder, verbose_name="復元データ")
    deleted_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        auto_now_add=True, verbose_name="削除日時"
    )

    class Meta:
        ordering: ClassVar[list[str]] = ["-deleted_at", "-id"]
        verbose_name = "削除済みデータ"
        verbose_name_plural = "削除済みデータ"
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["user", "deleted_at"], name="app_del_user_date_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.object_label}: {self.object_name}"


class PurchaseLink(models.Model):
    """One checked one-time item can be billed once while its receipt exists."""

    if TYPE_CHECKING:
        item: models.OneToOneField[ShoppingItem, ShoppingItem]
        item_id: int
        receipt: models.ForeignKey[Transaction, Transaction]
        receipt_id: int

    item = models.OneToOneField(
        ShoppingItem, on_delete=models.CASCADE, related_name="purchase_link"
    )
    receipt = models.ForeignKey(
        Transaction, on_delete=models.CASCADE, related_name="purchase_links"
    )

    def __str__(self) -> str:
        return f"購入明細 #{self.item_id}"


class HomePreference(models.Model):
    """利用者ごとのホームの配置と表示設定。"""

    if TYPE_CHECKING:
        user: models.OneToOneField[CustomUser, CustomUser]
        user_id: int

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="home_preference"
    )
    theme: models.CharField[str, str] = models.CharField(max_length=8, default="light")
    cards = models.JSONField(default=list)
    navigation = models.JSONField(null=True, blank=True)
    sidebar = models.JSONField(null=True, blank=True)
    summary = models.JSONField(null=True, blank=True)

    def __str__(self) -> str:
        return f"ホーム設定 #{self.pk}"


class QuickTemplate(models.Model):
    """クイック登録で使い回せる入力内容。"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int

    pinned: models.BooleanField[bool, bool] = models.BooleanField(default=False)
    position: models.PositiveSmallIntegerField[int, int] = models.PositiveSmallIntegerField(
        default=0
    )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    kind: models.CharField[str, str] = models.CharField(max_length=10)
    title: models.CharField[str, str] = models.CharField(max_length=200)
    values = models.JSONField(default=dict)

    class Meta:
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(fields=["user", "kind", "title"], name="unique_daily_template")
        ]

    def __str__(self) -> str:
        return self.title


class DeliveryReceipt(models.Model):
    """No user content in the replay index."""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    key: models.UUIDField[str | UUID, UUID] = models.UUIDField()
    created: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(fields=["user", "key"], name="unique_quick_submission")
        ]
        indexes: ClassVar[list[models.Index]] = [models.Index(fields=["user", "created"])]

    def __str__(self) -> str:
        return f"登録記録 #{self.pk}"


class Goal(models.Model):
    """年、月、週の開始日を基準に保存する個人目標。"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    period: models.CharField[str, str] = models.CharField(
        max_length=5, choices=[("year", "年間"), ("month", "月間"), ("week", "週間")]
    )
    start: models.DateField[dt.date, dt.date] = models.DateField()
    title: models.CharField[str, str] = models.CharField(max_length=100)
    note: models.TextField[str, str] = models.TextField(max_length=500, blank=True)
    done: models.BooleanField[bool, bool] = models.BooleanField(default=False)
    revision: models.PositiveIntegerField[int, int] = models.PositiveIntegerField(default=1)

    class Meta:
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(
                fields=["user", "period", "start", "title"], name="goal_unique_in_period"
            )
        ]

    def __str__(self) -> str:
        return f"{self.period} {self.start} #{self.pk}"


class JournalEntry(models.Model):
    """日付に紐付ける個人用の記録。"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    day: models.DateField[dt.date, dt.date] = models.DateField()
    note: models.TextField[str, str] = models.TextField(max_length=4000, blank=True)
    revision: models.PositiveIntegerField[int, int] = models.PositiveIntegerField(default=1)

    class Meta:
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(fields=["user", "day"], name="unique_journal_day")
        ]

    def __str__(self) -> str:
        return f"{self.day} の日記"


class MealPlan(models.Model):
    """日付と食事区分に対応する料理。"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int
        dish: models.ForeignKey[CookingDish, CookingDish]
        dish_id: int

        get_slot_display: Callable[[], str]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    day: models.DateField[dt.date, dt.date] = models.DateField()
    SLOTS = (("morning", "朝"), ("noon", "昼"), ("evening", "夜"))
    slot: models.CharField[str, str] = models.CharField(max_length=12, choices=SLOTS)
    dish = models.ForeignKey(CookingDish, on_delete=models.CASCADE, related_name="meal_plans")

    class Meta:
        ordering: ClassVar[list[str]] = ["day", "pk"]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(fields=["user", "day", "slot"], name="unique_meal_slot")
        ]

    def __str__(self) -> str:
        return f"{self.day} の{self.get_slot_display()}"


class EditHistory(models.Model):
    """編集前の内容を保存する履歴。"""

    if TYPE_CHECKING:
        memo: models.ForeignKey[Memo | None, Memo | None]
        memo_id: int | None
        diagram: models.ForeignKey[Diagram | None, Diagram | None]
        diagram_id: int | None

    memo = models.ForeignKey(Memo, on_delete=models.CASCADE, null=True)
    diagram = models.ForeignKey(Diagram, on_delete=models.CASCADE, null=True)
    saved: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        auto_now_add=True, db_index=True
    )
    size: models.PositiveIntegerField[int, int] = models.PositiveIntegerField()
    data = models.JSONField()

    class Meta:
        ordering: ClassVar[list[str]] = ["-pk"]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=(
                    models.Q(memo__isnull=True, diagram__isnull=False)
                    | models.Q(memo__isnull=False, diagram__isnull=True)
                ),
                name="history_single_source",
            )
        ]

    def __str__(self) -> str:
        return f"編集履歴 #{self.pk}"
