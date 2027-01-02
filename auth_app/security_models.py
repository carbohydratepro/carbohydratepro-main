"""検出イベントと通知状態。ログ本文や秘密値は保存しない。"""

from __future__ import annotations

import datetime as dt
from typing import ClassVar

from django.db import models
from django.utils import timezone


class SecurityEvent(models.Model):
    """個人情報を除いて保存した監視事象。"""

    fingerprint: models.CharField[str, str] = models.CharField(max_length=64, unique=True)
    occurred_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        db_index=True
    )
    source: models.CharField[str, str] = models.CharField(max_length=16)
    category: models.CharField[str, str] = models.CharField(max_length=48, db_index=True)
    severity: models.CharField[str, str] = models.CharField(max_length=12)
    summary: models.CharField[str, str] = models.CharField(max_length=200)

    class Meta:
        ordering: ClassVar[list[str]] = ["-occurred_at", "-id"]
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["category", "occurred_at"], name="security_category_time")
        ]

    def __str__(self) -> str:
        return f"{self.category} ({self.severity})"


class SecurityMonitorState(models.Model):
    """監視処理の開始日時と収集状態。"""

    name: models.CharField[str, str] = models.CharField(max_length=32, unique=True)
    started_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        default=timezone.now
    )
    checked_at: models.DateTimeField[dt.datetime | None, dt.datetime | None] = models.DateTimeField(
        null=True, blank=True
    )
    error: models.CharField[str, str] = models.CharField(max_length=200, blank=True)

    def __str__(self) -> str:
        return self.name


class SecurityAlertState(models.Model):
    """同じ警告の再送を防ぐ通知履歴。"""

    signature: models.CharField[str, str] = models.CharField(max_length=48, unique=True)
    sent_at: models.DateTimeField[dt.datetime | None, dt.datetime | None] = models.DateTimeField(
        null=True, blank=True
    )
    last_event_id: models.BigIntegerField[int, int] = models.BigIntegerField(default=0)

    def __str__(self) -> str:
        return f"通知状態 #{self.pk}"
