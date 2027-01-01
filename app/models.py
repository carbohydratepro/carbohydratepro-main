from django.db import models
from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder

from .expenses.models import PaymentMethod, Category, Transaction
from .memo.models import Memo
from .diagrams.models import Diagram, DiagramImportWindow  # noqa: F401
from .shopping.models import ShoppingItem
from .task.models import TaskLabel, Task
from .habit.models import Habit, HabitRecord
from .cooking.models import CookingDish, CookingHistory, CookingStep


class ActivityLog(models.Model):
    """各画面へのアクセスと操作（追加・編集・削除等）を記録するモデル"""

    PAGE_CHOICES = [
        ("home", "ホーム"),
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

    ACTION_CHOICES = [
        ("view", "閲覧"),
        ("create", "追加"),
        ("edit", "編集"),
        ("delete", "削除"),
        ("settings", "設定保存"),
        ("toggle", "切替"),
    ]

    # Django の URL 定義のみ。実際の ID や検索条件は記録しない。
    route = models.CharField(max_length=160, blank=True, default="", verbose_name="画面パターン")
    page = models.CharField(max_length=20, choices=PAGE_CHOICES, verbose_name="機能")
    action = models.CharField(max_length=20, choices=ACTION_CHOICES, verbose_name="操作")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="ユーザー",
    )
    accessed_at = models.DateTimeField(auto_now_add=True, verbose_name="日時")

    class Meta:
        ordering = ["-accessed_at"]
        verbose_name = "アクティビティログ"
        verbose_name_plural = "アクティビティログ"
        indexes = [
            models.Index(fields=["page", "action", "accessed_at"]),
        ]

    def __str__(self) -> str:
        username = self.user.username if self.user else "不明"
        return f"{self.get_page_display()} / {self.get_action_display()} - {username} ({self.accessed_at})"


class ContactMessage(models.Model):
    INQUIRY_TYPE_CHOICES = [
        ("bug", "バグ報告"),
        ("improvement", "改善要望"),
        ("feature", "機能要望"),
        ("question", "質問"),
        ("other", "その他"),
    ]

    STATUS_CHOICES = [
        ("open", "未対応"),
        ("in_progress", "対応中"),
        ("declined", "対応しない"),
        ("resolved", "対応済み"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="contact_messages")
    inquiry_type = models.CharField(max_length=20, choices=INQUIRY_TYPE_CHOICES, verbose_name="お問い合わせの種類")
    subject = models.CharField(max_length=200, verbose_name="件名")
    message = models.TextField(verbose_name="お問い合わせ内容")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="送信日時")
    is_resolved = models.BooleanField(default=False, verbose_name="対応済み")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="open", verbose_name="ステータス")
    admin_reply = models.TextField(blank=True, verbose_name="管理者返信")
    admin_reply_at = models.DateTimeField(null=True, blank=True, verbose_name="返信日時")
    
    class Meta:
        ordering = ["-created_at"]
        verbose_name = "お問い合わせ"
        verbose_name_plural = "お問い合わせ"
    
    def __str__(self) -> str:
        return f"{self.get_inquiry_type_display()} - {self.subject} ({self.user.email})"


class DeletedItem(models.Model):
    """ユーザーが削除したデータを復元するための最新履歴。"""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="deleted_items",
        verbose_name="ユーザー",
    )
    object_type = models.CharField(max_length=40, verbose_name="データ種別")
    object_label = models.CharField(max_length=40, verbose_name="表示種別")
    object_name = models.CharField(max_length=200, verbose_name="表示名")
    payload = models.JSONField(encoder=DjangoJSONEncoder, verbose_name="復元データ")
    deleted_at = models.DateTimeField(auto_now_add=True, verbose_name="削除日時")

    class Meta:
        ordering = ["-deleted_at", "-id"]
        verbose_name = "削除済みデータ"
        verbose_name_plural = "削除済みデータ"
        indexes = [
            models.Index(fields=["user", "deleted_at"], name="app_del_user_date_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.object_label}: {self.object_name}"


class PurchaseLink(models.Model):
    """One checked one-time item can be billed once while its receipt exists."""
    item = models.OneToOneField(ShoppingItem, on_delete=models.CASCADE, related_name='purchase_link')
    receipt = models.ForeignKey(Transaction, on_delete=models.CASCADE, related_name='purchase_links')


class HomePreference(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='home_preference')
    theme = models.CharField(max_length=8, default='light')
    cards = models.JSONField(default=list)
    navigation = models.JSONField(null=True, blank=True)
    sidebar = models.JSONField(null=True, blank=True)
    summary = models.JSONField(null=True, blank=True)


class QuickTemplate(models.Model):
    pinned = models.BooleanField(default=False)
    position = models.PositiveSmallIntegerField(default=0)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    kind = models.CharField(max_length=10)
    title = models.CharField(max_length=200)
    values = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'kind', 'title'], name='unique_daily_template')]


class DeliveryReceipt(models.Model):
    """No user content in the replay index."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    key = models.UUIDField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'key'], name='unique_quick_submission')]
        indexes = [models.Index(fields=['user', 'created'])]


class JournalEntry(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    day = models.DateField()
    note = models.TextField(max_length=4000, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'day'], name='unique_journal_day')]


class MealPlan(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    day = models.DateField()
    slot = models.CharField(max_length=12, choices=[('morning', '朝'), ('noon', '昼'), ('evening', '夜')])
    dish = models.ForeignKey(CookingDish, on_delete=models.CASCADE, related_name='meal_plans')

    class Meta:
        ordering = ['day', 'pk']
        constraints = [models.UniqueConstraint(fields=['user', 'day', 'slot'], name='unique_meal_slot')]

class EditHistory(models.Model):
    memo = models.ForeignKey(Memo, on_delete=models.CASCADE, null=True)
    diagram = models.ForeignKey(Diagram, on_delete=models.CASCADE, null=True)
    saved = models.DateTimeField(auto_now_add=True, db_index=True)
    size = models.PositiveIntegerField()
    data = models.JSONField()

    class Meta:
        ordering = ['-pk']
        constraints = [models.CheckConstraint(
            condition=(models.Q(memo__isnull=True, diagram__isnull=False) |
                       models.Q(memo__isnull=False, diagram__isnull=True)),
            name='history_single_source')]
