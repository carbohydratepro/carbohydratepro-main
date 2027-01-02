"""ユーザー所有データの削除履歴作成と復元。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, TypedDict

from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.db import IntegrityError, models, transaction

from project.json_types import is_json_array, is_json_object

from .cooking.models import CookingDish, CookingHistory, CookingStep
from .diagrams.models import Diagram
from .diagrams.services import ensure_capacity
from .diagrams.validation import Invalid, validate
from .expenses.models import RecurringPayment, Transaction
from .habit.models import Habit, HabitRecord
from .memo.directories import descendants
from .memo.models import Memo, MemoFolder
from .models import DeletedItem, MealPlan, PurchaseLink
from .shopping.models import ShoppingItem
from .task.models import Task, TempTaskItem, TempTaskSet

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractBaseUser
    from django.db.models import Model, QuerySet


TRASH_LIMIT = 30
SNAPSHOT_VERSION = 1


class RestoreError(Exception):
    """削除履歴を安全に復元できない場合のエラー。"""


@dataclass(frozen=True)
class DeletionSpec:
    """履歴の表示名と復元時に使うモデルの対応。"""

    key: str
    label: str
    model: type[models.Model]
    name: Callable[[models.Model], str]


def _transaction_name(instance: models.Model) -> str:
    transaction_item = instance
    purpose = str(getattr(transaction_item, "purpose", "")).strip()
    amount = getattr(transaction_item, "amount", "")
    return purpose or f"{amount}円"


def _title_name(instance: models.Model) -> str:
    return str(getattr(instance, "title", ""))


def _purpose_name(instance: models.Model) -> str:
    return str(getattr(instance, "purpose", ""))


def _set_name(instance: models.Model) -> str:
    return str(getattr(instance, "name", ""))


def _meal_name(instance: models.Model) -> str:
    if not isinstance(instance, MealPlan):
        raise TypeError("献立の履歴には献立データが必要です。")
    return f"{instance.day} {instance.get_slot_display()}・{instance.dish.title}"


DELETION_SPECS = (
    DeletionSpec(
        "meal",
        "献立",
        MealPlan,
        _meal_name,
    ),
    DeletionSpec("transaction", "家計簿", Transaction, _transaction_name),
    DeletionSpec("recurring_payment", "定期支払い", RecurringPayment, _purpose_name),
    DeletionSpec("task", "予定", Task, _title_name),
    DeletionSpec("temp_task", "ToDoリスト", TempTaskItem, _title_name),
    DeletionSpec("temp_task_set", "ToDoリストセット", TempTaskSet, _set_name),
    DeletionSpec("diagram", "Workspace", Diagram, _title_name),
    DeletionSpec("memo", "メモ", Memo, _title_name),
    DeletionSpec("memo_folder", "メモフォルダー", MemoFolder, _set_name),
    DeletionSpec("shopping_item", "買いもの", ShoppingItem, _title_name),
    DeletionSpec("habit", "習慣", Habit, _title_name),
    DeletionSpec("cooking_dish", "料理記録", CookingDish, _title_name),
)

_SPECS_BY_MODEL = {spec.model: spec for spec in DELETION_SPECS}
_SPECS_BY_KEY = {spec.key: spec for spec in DELETION_SPECS}


class Snapshot(TypedDict):
    """一件の削除レコードを再構築するための値。"""

    pk: int
    fields: dict[str, object]


class DeletionPayload(TypedDict):
    """削除した本体と、同時に削除された関連レコード。"""

    version: int
    object: Snapshot
    relations: dict[str, list[Snapshot]]


def _read_snapshot(raw: object) -> Snapshot:
    if not is_json_object(raw):
        raise RestoreError("復元データの形式が不正です。")
    fields = raw.get("fields")
    pk = raw.get("pk")
    if not is_json_object(fields):
        raise RestoreError("復元データの形式が不正です。")
    if isinstance(pk, bool) or not isinstance(pk, int) or not 0 < pk <= 2**63 - 1:
        raise RestoreError("復元データのIDが不正です。")
    return {"pk": pk, "fields": fields}


def _read_payload(raw: object) -> DeletionPayload:
    """関連レコードも含め、書き戻しの前に保存形式を照合する。"""
    if not is_json_object(raw):
        raise RestoreError("この削除履歴の形式には対応していません。")
    version = raw.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version != SNAPSHOT_VERSION:
        raise RestoreError("この削除履歴の形式には対応していません。")
    stored = raw.get("relations", {})
    if not is_json_object(stored):
        raise RestoreError("関連データの形式が不正です。")
    relations: dict[str, list[Snapshot]] = {}
    for name, rows in stored.items():
        if not is_json_array(rows):
            raise RestoreError("関連データの形式が不正です。")
        relations[name] = [_read_snapshot(row) for row in rows]
    return {"version": version, "object": _read_snapshot(raw.get("object")), "relations": relations}


def _snapshot_instance(
    instance: models.Model,
    *,
    excluded_fields: set[str] | None = None,
) -> Snapshot:
    excluded = excluded_fields or set()
    fields: dict[str, object] = {}
    for field in instance._meta.concrete_fields:
        if field.primary_key or field.name == "user" or field.name in excluded:
            continue
        value = getattr(instance, field.attname)
        if isinstance(field, models.FileField):
            value = value.name if value else ""
        fields[field.attname] = value
    return {"pk": instance.pk, "fields": fields}


def _build_payload(instance: models.Model) -> DeletionPayload:
    payload: DeletionPayload = {
        "version": SNAPSHOT_VERSION,
        "object": _snapshot_instance(instance),
        "relations": {},
    }

    if isinstance(instance, (Transaction, ShoppingItem)):
        links = PurchaseLink.objects.filter(
            item__user_id=instance.user_id, receipt__user_id=instance.user_id
        )
        links = (
            links.filter(receipt=instance)
            if isinstance(instance, Transaction)
            else links.filter(item=instance)
        )
        payload["relations"]["purchases"] = [_snapshot_instance(link) for link in links]
    elif isinstance(instance, MemoFolder):
        folders = descendants(instance, list(MemoFolder.objects.filter(user_id=instance.user_id)))
        payload["relations"]["folders"] = [_snapshot_instance(folder) for folder in folders[1:]]
        payload["relations"]["memos"] = [
            _snapshot_instance(memo)
            for memo in Memo.objects.filter(
                user_id=instance.user_id,
                folder_id__in=[folder.pk for folder in folders],
            ).order_by("pk")
        ]
    elif isinstance(instance, Habit):
        payload["relations"]["records"] = [
            _snapshot_instance(record, excluded_fields={"habit"})
            for record in instance.records.order_by("pk")
        ]
    elif isinstance(instance, Task):
        payload["relations"]["recurring_instances"] = [
            _snapshot_instance(child, excluded_fields={"parent_task"})
            for child in instance.recurring_instances.order_by("pk")
        ]
    elif isinstance(instance, TempTaskSet):
        payload["relations"]["items"] = [
            _snapshot_instance(item, excluded_fields={"task_set"})
            for item in instance.items.order_by("pk")
        ]
    elif isinstance(instance, CookingDish):
        payload["relations"]["meals"] = [
            _snapshot_instance(meal, excluded_fields={"dish"})
            for meal in instance.meal_plans.filter(user_id=instance.user_id)
        ]
        payload["relations"]["steps"] = [
            _snapshot_instance(step, excluded_fields={"dish"})
            for step in instance.steps.order_by("position", "pk")
        ]
        payload["relations"]["histories"] = [
            _snapshot_instance(history, excluded_fields={"dish"})
            for history in instance.histories.order_by("pk")
        ]

    return payload


def _trim_history(user: AbstractBaseUser) -> None:
    stale_items = list(
        DeletedItem.objects.filter(user=user).order_by("-deleted_at", "-pk")[TRASH_LIMIT:]
    )
    if stale_items:
        stale_files: set[str] = set()
        for item in stale_items:
            if item.object_type == "cooking_dish":
                stale_files.update(_cooking_file_names(item.payload))
        DeletedItem.objects.filter(pk__in=[item.pk for item in stale_items], user=user).delete()
        if stale_files:
            transaction.on_commit(lambda: _delete_cooking_files(stale_files))


def _cooking_file_names(payload: object) -> set[str]:
    """料理の削除スナップショットから保持中の画像名を取り出す。"""
    if not is_json_object(payload):
        return set()
    snapshots: list[object] = [payload.get("object")]
    relations = payload.get("relations")
    if is_json_object(relations):
        steps = relations.get("steps")
        if is_json_array(steps):
            snapshots.extend(steps)

    file_names: set[str] = set()
    for snapshot in snapshots:
        fields = snapshot.get("fields") if is_json_object(snapshot) else None
        if not is_json_object(fields):
            continue
        for key, value in fields.items():
            if key.startswith("photo_") and isinstance(value, str) and value.startswith("cooking/"):
                file_names.add(value)
    return file_names


def _delete_cooking_files(file_names: set[str]) -> None:
    for file_name in file_names:
        default_storage.delete(file_name)


def _create_history(instance: models.Model, user: AbstractBaseUser) -> DeletedItem:
    spec = _SPECS_BY_MODEL.get(type(instance))
    if spec is None:
        raise ValueError(f"削除履歴に対応していないモデルです: {type(instance).__name__}")
    if getattr(instance, "user_id", None) != user.pk:
        raise ValueError("他のユーザーのデータは削除履歴へ保存できません")

    return DeletedItem.objects.create(
        user=user,
        object_type=spec.key,
        object_label=spec.label,
        object_name=spec.name(instance)[:200],
        payload=_build_payload(instance),
    )


def archive_and_delete(instance: models.Model, user: AbstractBaseUser) -> DeletedItem:
    """1件を削除履歴へ保存してから削除する。"""
    user_model = get_user_model()
    with transaction.atomic():
        user_model.objects.select_for_update().get(pk=user.pk)
        deleted_item = _create_history(instance, user)
        instance.delete()
        _trim_history(user)
    return deleted_item


def archive_and_delete_queryset(
    queryset: QuerySet[Model],
    user: AbstractBaseUser,
) -> int:
    """QuerySetを削除し、復元対象として新しい順に最大30件を保存する。"""
    deleted_count = queryset.count()
    if not deleted_count:
        return 0

    # 一括削除の中ではPKが大きいものを新しいデータとして残す。
    instances = list(queryset.order_by("-pk")[:TRASH_LIMIT])
    user_model = get_user_model()
    with transaction.atomic():
        user_model.objects.select_for_update().get(pk=user.pk)
        for instance in reversed(instances):
            _create_history(instance, user)
        queryset.delete()
        _trim_history(user)
    return deleted_count


def _validate_relation(
    field: models.Field[object, object], value: object, user: AbstractBaseUser
) -> None:
    if value is None or not isinstance(field, models.ForeignKey):
        return
    related_model = field.remote_field.model
    related = related_model.objects.filter(pk=value).first()
    if related is None:
        raise RestoreError(f"復元に必要な「{field.verbose_name}」が見つかりません。")
    if getattr(related, "user_id", None) not in (None, user.pk):
        raise RestoreError(f"復元に必要な「{field.verbose_name}」を利用できません。")


def _restore_snapshot(
    model: type[models.Model],
    snapshot: Snapshot,
    user: AbstractBaseUser,
    *,
    overrides: dict[str, object] | None = None,
) -> models.Model:
    original_pk = snapshot["pk"]
    if model.objects.filter(pk=original_pk).exists():
        raise RestoreError("同じIDのデータが既に存在するため復元できません。")

    stored_fields = snapshot["fields"]
    allowed_fields = {
        field.attname: field
        for field in model._meta.concrete_fields
        if not field.primary_key and field.name != "user"
    }
    if not set(stored_fields).issubset(allowed_fields):
        raise RestoreError("復元データに未対応の項目があります。")

    values = dict(stored_fields)
    values.update(overrides or {})
    for key, value in values.items():
        field = allowed_fields.get(key)
        if field is None:
            raise RestoreError("復元データに未対応の項目があります。")
        _validate_relation(field, value, user)

    auto_values: dict[str, object] = {}
    create_values: dict[str, object] = {}
    for key, value in values.items():
        field = allowed_fields[key]
        if getattr(field, "auto_now", False) or getattr(field, "auto_now_add", False):
            auto_values[key] = value
        else:
            create_values[key] = value

    if any(field.name == "user" for field in model._meta.concrete_fields):
        create_values["user"] = user

    instance = model(pk=original_pk, **create_values)
    try:
        instance.save(force_insert=True)
        if auto_values:
            model.objects.filter(pk=original_pk).update(**auto_values)
            instance.refresh_from_db()
    except IntegrityError as exc:
        raise RestoreError("同じ内容のデータが既にあるため復元できません。") from exc
    return instance


def _restore_overrides(
    model: type[models.Model], fields: dict[str, object], user: AbstractBaseUser
) -> dict[str, object]:
    overrides: dict[str, object] = {}
    if model is Diagram:
        try:
            ensure_capacity(user)
            document = fields["document"]
            validate(document)
            if not is_json_object(document) or fields["title"] != document["title"]:
                raise RestoreError("図の名前が一致しません。")
            revision = fields["revision"]
            if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
                raise RestoreError("図の版番号が不正です。")
            overrides["revision"] = revision + 1
        except (Invalid, KeyError, TypeError, ValueError) as exc:
            raise RestoreError("図の形式または保存可能件数を確認してください。") from exc
    # 親だけを後から削除した場合も、本文を失わずルートへ復元できるようにする。
    relation_key = "folder_id" if model is Memo else "parent_id" if model is MemoFolder else None
    if relation_key:
        parent_id = fields.get(relation_key)
        if parent_id and not MemoFolder.objects.filter(pk=parent_id, user=user).exists():
            overrides[relation_key] = None
    return overrides


def _restore_relations(
    restored: models.Model, relations: dict[str, list[Snapshot]], user: AbstractBaseUser
) -> None:
    if isinstance(restored, (ShoppingItem, Transaction)):
        for link in relations.get("purchases", []):
            _restore_snapshot(PurchaseLink, link, user)
    elif isinstance(restored, MemoFolder):
        for folder in relations.get("folders", []):
            _restore_snapshot(MemoFolder, folder, user)
        for memo in relations.get("memos", []):
            _restore_snapshot(Memo, memo, user)
    elif isinstance(restored, Habit):
        for record in relations.get("records", []):
            _restore_snapshot(HabitRecord, record, user, overrides={"habit_id": restored.pk})
    elif isinstance(restored, Task):
        for child in relations.get("recurring_instances", []):
            _restore_snapshot(Task, child, user, overrides={"parent_task_id": restored.pk})
    elif isinstance(restored, TempTaskSet):
        for item in relations.get("items", []):
            _restore_snapshot(TempTaskItem, item, user, overrides={"task_set_id": restored.pk})
    elif isinstance(restored, CookingDish):
        _restore_dish(restored, relations, user)


def _restore_dish(
    restored: CookingDish, relations: dict[str, list[Snapshot]], user: AbstractBaseUser
) -> None:
    for meal in relations.get("meals", []):
        _restore_snapshot(MealPlan, meal, user, overrides={"dish_id": restored.pk})
    for step in relations.get("steps", []):
        _restore_snapshot(CookingStep, step, user, overrides={"dish_id": restored.pk})
    for history in relations.get("histories", []):
        _restore_snapshot(CookingHistory, history, user, overrides={"dish_id": restored.pk})


def restore_deleted_item(deleted_item: DeletedItem, user: AbstractBaseUser) -> models.Model:
    """削除履歴を元のID・所有者で復元し、成功した履歴を取り除く。"""
    if deleted_item.user_id != user.pk:
        raise RestoreError("この削除履歴は復元できません。")
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=user.pk)
        locked_item = (
            DeletedItem.objects.select_for_update().filter(pk=deleted_item.pk, user=user).first()
        )
        if locked_item is None:
            raise RestoreError("すでに復元されたか、履歴がありません。")
        spec = _SPECS_BY_KEY.get(locked_item.object_type)
        if spec is None:
            raise RestoreError("この種類のデータは復元できません。")
        payload = _read_payload(locked_item.payload)
        snapshot = payload["object"]
        overrides = _restore_overrides(spec.model, snapshot["fields"], user)
        restored = _restore_snapshot(spec.model, snapshot, user, overrides=overrides)
        _restore_relations(restored, payload["relations"], user)
        locked_item.delete()

    return restored
