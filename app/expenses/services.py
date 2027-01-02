"""
家計簿サービス：ビジネスロジック
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from typing import TYPE_CHECKING

from django.contrib.auth import get_user_model
from django.db import transaction as db_transaction
from django.db.models import Count, QuerySet
from django.db.models.deletion import RestrictedError
from django.http import QueryDict
from django.shortcuts import get_object_or_404
from django.utils.timezone import make_aware

from app.models import QuickTemplate

from .models import Budget, Category, PaymentMethod, RecurringPayment, Transaction

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser


PAYMENT_METHOD_LIMIT = 10
CATEGORY_LIMIT = 10


def is_payment_method_limit_reached(user: AbstractBaseUser) -> bool:
    """支払方法の登録上限に達しているか判定する。"""
    return PaymentMethod.objects.filter(user=user, hidden=False).count() >= PAYMENT_METHOD_LIMIT


def is_category_limit_reached(user: AbstractBaseUser) -> bool:
    """カテゴリの登録上限に達しているか判定する。"""
    return Category.objects.filter(user=user, hidden=False).count() >= CATEGORY_LIMIT


@db_transaction.atomic
def execute_recurring_payment(
    recurring: RecurringPayment,
    target_date: date,
) -> Transaction | None:
    """定期支払いを同一対象日につき一度だけ実行する。"""
    locked_recurring = (
        RecurringPayment.objects.select_for_update()
        .select_related("user", "category", "payment_method")
        .get(pk=recurring.pk)
    )
    if not locked_recurring.should_execute_on(target_date):
        return None

    created_transaction = Transaction.objects.create(
        user=locked_recurring.user,
        amount=locked_recurring.amount,
        date=make_aware(datetime.combine(target_date, datetime.min.time())),
        transaction_type=locked_recurring.transaction_type,
        payment_method=locked_recurring.payment_method,
        purpose=locked_recurring.purpose,
        major_category=locked_recurring.major_category,
        category=locked_recurring.category,
        purpose_description=(
            locked_recurring.purpose_description
            or f"定期支払い（{locked_recurring.get_frequency_display()}）"
        ),
    )
    locked_recurring.last_executed = target_date
    locked_recurring.save(update_fields=["last_executed"])
    recurring.last_executed = target_date
    return created_transaction


def usage_counts(
    user: AbstractBaseUser, payments: Iterable[PaymentMethod], purposes: Iterable[Category]
) -> None:
    """設定項目を利用しているレコード数を求める。"""

    for field, items, key in [
        ("category", purposes, "category"),
        ("payment_method", payments, "payment"),
    ]:
        sources = [Transaction, RecurringPayment, Budget]
        tables = [
            dict(
                model.objects.filter(user=user)
                .order_by()
                .values_list(field)
                .annotate(n=Count("pk"))
            )
            if model is not Budget or key == "category"
            else {}
            for model in sources
        ]
        presets = list(QuickTemplate.objects.filter(user=user).values_list("values", flat=True))
        for item in items:
            item.usage = [table.get(item.pk, 0) for table in tables] + [
                sum(data.get(key) == str(item.pk) for data in presets)
            ]
            item.in_use = any(item.usage)
            item.counts = ",".join(map(str, item.usage))


def usage(
    user: AbstractBaseUser, item: Category | PaymentMethod
) -> tuple[
    QuerySet[Transaction], QuerySet[RecurringPayment], QuerySet[Budget], QuerySet[QuickTemplate]
]:
    """支払方法とカテゴリに利用件数を付ける。"""

    key = "category" if isinstance(item, Category) else "payment_method"
    return (
        Transaction.objects.filter(user=user, **{key: item}),
        RecurringPayment.objects.filter(user=user, **{key: item}),
        Budget.objects.filter(user=user, category=item)
        if key == "category"
        else Budget.objects.none(),
        QuickTemplate.objects.filter(
            user=user,
            **{"values__" + ("category" if key == "category" else "payment"): str(item.pk)},
        ),
    )


@db_transaction.atomic
def retire(user: AbstractBaseUser, item: Category | PaymentMethod, data: QueryDict) -> str:
    """利用中の関連データを確認して設定項目を整理する。"""

    get_user_model().objects.select_for_update().only("pk").get(pk=user.pk)
    model = type(item)
    items = model.objects.select_for_update().filter(user=user)
    item = get_object_or_404(items, pk=item.pk)
    mode = data.get("retire", "delete")
    if mode == "restore":
        if item.hidden and items.filter(hidden=False).count() >= 10:
            return "使用中の項目を10件未満にしてから再表示してください。"
        item.hidden = False
        item.save(update_fields=["hidden"])
        return "新規入力の候補に戻しました。"
    if mode == "transfer":
        return _transfer(user, item, data)
    if mode == "hide" or any(q.exists() for q in usage(user, item)):
        item.hidden = True
        item.save(update_fields=["hidden"])
        return "新規入力で非表示にしました。過去の記録と定期支払いは維持されます。"
    if mode == "delete":
        return _delete_unused(item)
    return "操作を確認してください。"


def _transfer(user: AbstractBaseUser, item: Category | PaymentMethod, data: QueryDict) -> str:
    model = type(item)
    items = model.objects.select_for_update().filter(user=user)
    refs = usage(user, item)
    counts = [q.count() for q in refs]
    choice = data.get("destination", "")
    if (
        not choice.isascii()
        or not choice.isdigit()
        or len(choice) > 18
        or data.get("confirmed") != "1"
        or data.get("counts") != ",".join(map(str, counts))
    ):
        return "移行先と最新の対象件数を確認してください。"
    dest = get_object_or_404(items.exclude(pk=item.pk), pk=int(choice), hidden=False)
    category = model is Category
    if counts[2] and Budget.objects.filter(user=user, category=dest).exists():
        return "両方に予算があります。先に予算を整理してください。変更はありません。"
    field = "category" if category else "payment_method"
    for rows in refs[:3]:
        if rows.model is Budget and not category:
            continue
        rows.update(**{field: dest})
    for preset in refs[3].select_for_update():
        preset.values["category" if category else "payment"] = str(dest.pk)
        preset.save(update_fields=["values"])
    item.hidden = True
    item.save(update_fields=["hidden"])
    return "付け替えました。未送信の記録は移行先を選び直してください。"


def _delete_unused(item: Category | PaymentMethod) -> str:
    try:
        item.delete()
    except RestrictedError:
        return "使用中のため削除できませんでした。"
    return "未使用の項目を削除しました。"
