"""作成日と最終更新日を記録するコンテンツの共通フィールド。"""

from __future__ import annotations

import datetime as dt

from django.db import models


class DatedContent(models.Model):
    """元データと同じフィールド名と自動更新規則で時刻を記録する。"""

    created_date: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        auto_now_add=True, verbose_name="登録日"
    )
    updated_date: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        auto_now=True, verbose_name="更新日"
    )

    class Meta:
        abstract = True
