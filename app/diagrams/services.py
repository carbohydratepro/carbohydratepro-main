"""作図データの保存と上限管理。"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.base_user import AbstractBaseUser
from django.db import transaction
from django.utils import timezone

from project.json_types import is_json_object

from .models import Diagram, DiagramImportWindow
from .validation import MAX_DIAGRAMS, Invalid, array, diagram_object, require, validate


def lock_owner(user: AbstractBaseUser) -> None:
    """図の件数を変更する操作を所有者単位で直列化する。"""
    get_user_model().objects.select_for_update().only("pk").get(pk=user.pk)


def ensure_capacity(user: AbstractBaseUser) -> None:
    """保存上限に達した場合は作成を拒否する。"""
    if Diagram.objects.filter(user=user).count() >= MAX_DIAGRAMS:
        raise Invalid("保存できる図は100件までです。不要な図を削除してください。")


@transaction.atomic
def allow_import(user: AbstractBaseUser) -> bool:
    """時間枠ごとの読み込み回数を確認する。"""
    lock_owner(user)
    now = timezone.now()
    window, _ = DiagramImportWindow.objects.get_or_create(user=user, defaults={"started_at": now})
    if now >= window.started_at + timedelta(minutes=1):
        window.started_at, window.attempts = now, 0
    if window.attempts >= 20:
        return False
    window.attempts += 1
    window.save(update_fields=["started_at", "attempts"])
    return True


@transaction.atomic
def create_diagram(user: AbstractBaseUser, document: dict[str, object]) -> Diagram:
    """検証した図面を所有者に紐付けて保存する。"""
    validate(document)
    lock_owner(user)
    ensure_capacity(user)
    return Diagram.objects.create(user=user, title=document["title"], document=document)


def expand_changes(previous: dict[str, object], changes: dict[str, object]) -> dict[str, object]:
    """同一所有者・同一リビジョンの図だけを参照する。数値は変更前の配列の添字。"""
    items = array(changes.get("items"))
    require(len(items) <= 1000)
    old = array(previous.get("items"))
    seen: set[int] = set()
    expanded: list[object] = []
    for entry in items:
        if is_json_object(entry):
            expanded.append(diagram_object(entry))
        else:
            if (
                not isinstance(entry, int)
                or isinstance(entry, bool)
                or not 0 <= entry < len(old)
                or entry in seen
            ):
                raise Invalid("参照する図形の番号を確認してください。")
            seen.add(entry)
            expanded.append(old[entry])
    document = dict(changes, items=expanded)
    validate(document)
    return document
