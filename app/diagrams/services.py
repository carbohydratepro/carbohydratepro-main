from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from .models import Diagram, DiagramImportWindow
from .validation import MAX_DIAGRAMS, Invalid, validate


def lock_owner(user) -> None:
    get_user_model().objects.select_for_update().only("pk").get(pk=user.pk)


def ensure_capacity(user) -> None:
    if Diagram.objects.filter(user=user).count() >= MAX_DIAGRAMS:
        raise Invalid("保存できる図は100件までです。不要な図を削除してください。")


@transaction.atomic
def allow_import(user) -> bool:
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
def create_diagram(user, document: dict) -> Diagram:
    validate(document)
    lock_owner(user)
    ensure_capacity(user)
    return Diagram.objects.create(user=user, title=document["title"], document=document)
