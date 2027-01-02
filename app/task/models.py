"""予定とToDoの保存形式。"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Callable
from typing import TYPE_CHECKING, ClassVar
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

if TYPE_CHECKING:
    from auth_app.models import CustomUser

MAX_REPEAT_INTERVAL = 99
MAX_REPEAT_COUNT = 999


class TaskLabel(models.Model):
    """タスクラベルモデル"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int
        id: int

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="task_labels"
    )
    name: models.CharField[str, str] = models.CharField(max_length=30, verbose_name="ラベル名")
    color: models.CharField[str, str] = models.CharField(
        max_length=7, default="#6c757d", verbose_name="色"
    )  # HEXカラーコード
    sort_order: models.PositiveIntegerField[int, int] = models.PositiveIntegerField(
        default=0, verbose_name="表示順"
    )
    is_default: models.BooleanField[bool, bool] = models.BooleanField(
        default=False, verbose_name="既定のラベル"
    )

    class Meta:
        ordering: ClassVar[list[str]] = ["sort_order", "pk"]
        verbose_name = "タスクラベル"
        verbose_name_plural = "タスクラベル"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(is_default=True),
                name="unique_default_task_label_per_user",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class Task(models.Model):
    """利用者の予定と繰り返し元の関連。"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int
        label: models.ForeignKey[TaskLabel | None, TaskLabel | None]
        label_id: int | None
        parent_task: models.ForeignKey[Task | None, Task | None]
        parent_task_id: int | None

        get_priority_display: Callable[[], str]
        get_status_display: Callable[[], str]

        id: int
        recurring_instances: models.Manager[Task]

    FREQUENCY_CHOICES: ClassVar[list[tuple[str, str]]] = [
        ("", "---"),
        ("daily", "毎日"),
        ("weekly", "毎週"),
        ("monthly", "毎月"),
        ("yearly", "毎年"),
    ]

    PRIORITY_CHOICES: ClassVar[list[tuple[str, str]]] = [
        ("high", "高"),
        ("medium", "中"),
        ("low", "低"),
    ]

    STATUS_CHOICES: ClassVar[list[tuple[str, str]]] = [
        ("not_started", "未着手"),
        ("in_progress", "実施中"),
        ("completed", "完了"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tasks"
    )
    title: models.CharField[str, str] = models.CharField(max_length=200, verbose_name="タイトル")
    frequency: models.CharField[str, str] = models.CharField(
        max_length=10, choices=FREQUENCY_CHOICES, blank=True, default="", verbose_name="頻度"
    )
    repeat_interval: models.IntegerField[int, int] = models.IntegerField(
        default=1,
        verbose_name="繰り返し間隔",
    )  # 例: 2なら「2週ごと」
    repeat_count: models.IntegerField[int | None, int | None] = models.IntegerField(
        blank=True,
        null=True,
        verbose_name="繰り返し回数",
    )
    priority: models.CharField[str, str] = models.CharField(
        max_length=10, choices=PRIORITY_CHOICES, default="medium", verbose_name="優先度"
    )
    status: models.CharField[str, str] = models.CharField(
        max_length=15, choices=STATUS_CHOICES, default="not_started", verbose_name="ステータス"
    )
    label = models.ForeignKey(
        "TaskLabel",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="tasks",
        verbose_name="ラベル",
    )
    created_date: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        auto_now_add=True, verbose_name="登録日"
    )
    start_date: models.DateTimeField[dt.datetime | None, dt.datetime | None] = models.DateTimeField(
        blank=True, null=True, verbose_name="開始日時"
    )
    end_date: models.DateTimeField[dt.datetime | None, dt.datetime | None] = models.DateTimeField(
        blank=True, null=True, verbose_name="終了日時"
    )
    all_day: models.BooleanField[bool, bool] = models.BooleanField(
        default=False, verbose_name="終日"
    )
    description: models.TextField[str, str] = models.TextField(blank=True, verbose_name="詳細")
    parent_task = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        blank=True,
        null=True,
        related_name="recurring_instances",
        verbose_name="親タスク",
    )

    class Meta:
        ordering: ClassVar[list[str]] = ["-created_date"]

    def __str__(self) -> str:
        return f"{self.title} - {self.get_status_display()}"

    def clean(self) -> None:
        super().clean()
        errors: dict[str, str] = {}
        if not 1 <= self.repeat_interval <= MAX_REPEAT_INTERVAL:
            errors["repeat_interval"] = "繰り返し間隔は1から99の範囲で指定してください。"
        if self.repeat_count is not None and not 1 <= self.repeat_count <= MAX_REPEAT_COUNT:
            errors["repeat_count"] = "繰り返し回数は1から999の範囲で指定してください。"
        if errors:
            raise ValidationError(errors)


class TempTaskSet(models.Model):
    """一時タスクセット（グループ）モデル"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int
        id: int
        items: models.Manager[TempTaskItem]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="temp_task_sets"
    )
    name: models.CharField[str, str] = models.CharField(max_length=50, verbose_name="セット名")
    order: models.IntegerField[int, int] = models.IntegerField(default=0, verbose_name="表示順")
    created_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        auto_now_add=True, verbose_name="作成日時"
    )

    class Meta:
        ordering: ClassVar[list[str]] = ["order", "created_at"]
        verbose_name = "一時タスクセット"
        verbose_name_plural = "一時タスクセット"

    def __str__(self) -> str:
        return self.name


class TempTaskItem(models.Model):
    """一時タスク（サーバー永続化）モデル"""

    if TYPE_CHECKING:
        get_status_display: Callable[[], str]
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int
        task_set: models.ForeignKey[TempTaskSet | None, TempTaskSet | None]
        task_set_id: int | None
        id: int

    STATUS_CHOICES: ClassVar[list[tuple[str, str]]] = [
        ("todo", "やること"),
        ("doing", "やってる"),
        ("done", "できた"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="temp_task_items"
    )
    task_set = models.ForeignKey(
        TempTaskSet,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="items",
        verbose_name="セット",
    )
    title: models.CharField[str, str] = models.CharField(max_length=200, verbose_name="タイトル")
    status: models.CharField[str, str] = models.CharField(
        max_length=10, choices=STATUS_CHOICES, default="todo", verbose_name="ステータス"
    )
    order: models.IntegerField[int, int] = models.IntegerField(default=0, verbose_name="表示順")
    created_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        auto_now_add=True, verbose_name="作成日時"
    )
    updated_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        auto_now=True, verbose_name="更新日時"
    )

    class Meta:
        ordering: ClassVar[list[str]] = ["order", "created_at"]
        verbose_name = "一時タスク"
        verbose_name_plural = "一時タスク"

    def __str__(self) -> str:
        return f"{self.title} ({self.get_status_display()})"


class CalendarToken(models.Model):
    """ICSカレンダー配信用のユーザー別トークン。

    URLを知っている人だけが購読できるcapability方式。
    漏えい時は再生成で旧URLを無効化する。
    """

    if TYPE_CHECKING:
        user: models.OneToOneField[CustomUser, CustomUser]
        user_id: int

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="calendar_token",
        verbose_name="ユーザー",
    )
    token: models.UUIDField[str | UUID, UUID] = models.UUIDField(
        "トークン", default=uuid.uuid4, unique=True, editable=False
    )
    created_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        "作成日時", auto_now_add=True
    )

    class Meta:
        verbose_name = "カレンダー配信トークン"
        verbose_name_plural = "カレンダー配信トークン"

    def __str__(self) -> str:
        return f"{self.user} のカレンダートークン"

    def regenerate(self) -> None:
        """トークンを再生成して旧URLを無効化する。"""
        self.token = uuid.uuid4()
        self.save(update_fields=["token"])


class ExternalCalendar(models.Model):
    """外部カレンダーの購読設定（ICS URLの取り込み）。

    Google カレンダーの「非公開のiCal URL」等を登録し、
    cron の sync_external_calendars で定期的に取り込む。読み取り専用。
    """

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int
        events: models.Manager[ExternalEvent]
        id: int

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="external_calendars",
        verbose_name="ユーザー",
    )
    name: models.CharField[str, str] = models.CharField("カレンダー名", max_length=100)
    url: models.URLField[str, str] = models.URLField("ICS URL", max_length=500)
    color: models.CharField[str, str] = models.CharField("色", max_length=7, default="#6c8ebf")
    last_synced_at: models.DateTimeField[dt.datetime | None, dt.datetime | None] = (
        models.DateTimeField("最終同期日時", null=True, blank=True)
    )
    last_error: models.CharField[str, str] = models.CharField(
        "最終同期エラー", max_length=200, blank=True, default=""
    )
    created_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        "作成日時", auto_now_add=True
    )

    class Meta:
        ordering: ClassVar[list[str]] = ["created_at"]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(
                fields=["user", "url"], name="unique_external_calendar_url_per_user"
            ),
        ]
        verbose_name = "外部カレンダー"
        verbose_name_plural = "外部カレンダー"

    def __str__(self) -> str:
        return f"{self.user} の外部カレンダー: {self.name}"


class ExternalEvent(models.Model):
    """外部カレンダーから取り込んだイベント（読み取り専用）。

    同期のたびに購読範囲内のイベントを洗い替えする。
    テンプレートで Task と混在表示できるよう、start_date / end_date /
    all_day / label（=カレンダー）等の互換プロパティを持つ。
    """

    if TYPE_CHECKING:
        calendar: models.ForeignKey[ExternalCalendar, ExternalCalendar]
        calendar_id: int
        id: int

    calendar = models.ForeignKey(
        ExternalCalendar,
        on_delete=models.CASCADE,
        related_name="events",
        verbose_name="外部カレンダー",
    )
    uid: models.CharField[str, str] = models.CharField(
        "UID", max_length=500, blank=True, default=""
    )
    title: models.CharField[str, str] = models.CharField("タイトル", max_length=300)
    start_date: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField("開始日時")
    end_date: models.DateTimeField[dt.datetime | None, dt.datetime | None] = models.DateTimeField(
        "終了日時", null=True, blank=True
    )
    all_day: models.BooleanField[bool, bool] = models.BooleanField("終日", default=False)

    # Task と混在表示するときのテンプレート互換用
    status = ""

    class Meta:
        ordering: ClassVar[list[str]] = ["start_date"]
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["calendar", "start_date"]),
        ]
        verbose_name = "外部イベント"
        verbose_name_plural = "外部イベント"

    def __str__(self) -> str:
        return f"{self.title}（{self.calendar.name}）"

    @property
    def is_external(self) -> bool:
        """外部カレンダーから取り込んだ予定かを判定する。"""
        return True

    @property
    def label(self) -> ExternalCalendar:
        """カレンダーをラベル互換（.name / .color）として返す。"""
        return self.calendar
