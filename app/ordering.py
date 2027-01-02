"""ユーザー所有の設定項目に共通する表示順操作。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.contrib.auth.base_user import AbstractBaseUser
from django.db import transaction
from django.db.models import Max

if TYPE_CHECKING:
    from app.expenses.models import Category, PaymentMethod
    from app.task.models import TaskLabel

type OrderedSetting = PaymentMethod | Category | TaskLabel


def next_sort_order(model: type[OrderedSetting], user: AbstractBaseUser) -> int:
    """ユーザーの末尾へ追加するための表示順を返す。"""
    maximum = model.objects.filter(user=user).aggregate(value=Max("sort_order"))["value"]
    return int(maximum if maximum is not None else -1) + 1


def move_owned_item(
    model: type[OrderedSetting],
    user: AbstractBaseUser,
    item_id: str | int | None,
    direction: str,
) -> bool:
    """所有者の並びの中だけで項目を1つ上下へ移動する。"""
    if direction not in {"up", "down"}:
        return False

    with transaction.atomic():
        items = list(
            model.objects.select_for_update().filter(user=user).order_by("sort_order", "pk")
        )
        for position, item in enumerate(items):
            if item.sort_order != position:
                model.objects.filter(pk=item.pk, user=user).update(sort_order=position)
                item.sort_order = position

        current_index = next(
            (index for index, item in enumerate(items) if str(item.pk) == str(item_id)),
            None,
        )
        if current_index is None:
            return False
        target_index = current_index - 1 if direction == "up" else current_index + 1
        if target_index < 0 or target_index >= len(items):
            return False

        current = items[current_index]
        target = items[target_index]
        current.sort_order, target.sort_order = target.sort_order, current.sort_order
        model.objects.filter(pk=current.pk, user=user).update(sort_order=current.sort_order)
        model.objects.filter(pk=target.pk, user=user).update(sort_order=target.sort_order)
    return True
