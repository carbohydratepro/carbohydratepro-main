"""購入状態と残数の保存形式。"""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import TYPE_CHECKING, ClassVar

from django.conf import settings
from django.db import models

from app.dated_content import DatedContent

if TYPE_CHECKING:
    from auth_app.models import CustomUser


class ShoppingItem(DatedContent):
    """買い物の品目・購入状態・残数。"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int

        get_status_display: Callable[[], str]

        id: int

    FREQUENCY_CHOICES: ClassVar[list[tuple[str, str]]] = [
        ("one_time", "一時"),
        ("recurring", "定期"),
    ]

    STATUS_CHOICES: ClassVar[list[tuple[str, str]]] = [
        ("insufficient", "不足"),
        ("available", "残あり"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="shopping_items"
    )
    title: models.CharField[str, str] = models.CharField(max_length=200, verbose_name="タイトル")
    frequency: models.CharField[str, str] = models.CharField(
        max_length=10, choices=FREQUENCY_CHOICES, verbose_name="頻度"
    )
    price: models.DecimalField[int | str | Decimal | None, Decimal | None] = models.DecimalField(
        max_digits=10, decimal_places=2, blank=True, null=True, verbose_name="金額"
    )
    remaining_count: models.IntegerField[int, int] = models.IntegerField(
        default=0, verbose_name="残数"
    )
    threshold_count: models.IntegerField[int, int] = models.IntegerField(
        default=0, verbose_name="不足数"
    )  # 追加: この数以下になると不足とみなす
    status: models.CharField[str, str] = models.CharField(
        max_length=15, choices=STATUS_CHOICES, default="insufficient", verbose_name="ステータス"
    )
    is_checked: models.BooleanField[bool, bool] = models.BooleanField(
        default=False, verbose_name="購入済み"
    )
    memo: models.TextField[str, str] = models.TextField(blank=True, verbose_name="メモ")

    class Meta(DatedContent.Meta):
        ordering: ClassVar[list[str]] = [
            "-status",
            "remaining_count",
            "-updated_date",
        ]  # 不足を上位に、その後残数が少ない順、更新日順

    def __str__(self) -> str:
        return f"{self.title} - {self.get_status_display()}"

    def save(self, *args: object, **kwargs: object) -> None:
        # 残数を0～999の範囲に制限
        if self.remaining_count < 0:
            self.remaining_count = 0
        elif self.remaining_count > 999:
            self.remaining_count = 999

        # 不足数を0～999の範囲に制限
        if self.threshold_count < 0:
            self.threshold_count = 0
        elif self.threshold_count > 999:
            self.threshold_count = 999

        # 残数と不足数を比較してステータスを自動更新
        if self.remaining_count <= self.threshold_count:
            self.status = "insufficient"
        else:
            self.status = "available"
        super().save(*args, **kwargs)
