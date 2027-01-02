"""メモと種別の更新。"""

from __future__ import annotations

from .models import MemoType


def ensure_default_memo_types() -> None:
    """デフォルトメモ種別（共有）が存在することを保証"""
    defaults = [
        ('メモ', '#007bff'),
        ('アイデア', '#28a745'),
        ('その他', '#6c757d'),
    ]
    existing = set(MemoType.objects.filter(user=None).values_list('name', flat=True))
    for name, color in defaults:
        if name not in existing:
            MemoType.objects.get_or_create(user=None, name=name, defaults={'color': color})
