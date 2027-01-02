"""ホームの設定と検索条件を渡すテンプレートタグ。"""

from collections.abc import Iterable

from django import template
from django.db.models import QuerySet
from django.template import Context

from app.life.delivery import recovery_scope, session_scope
from app.life.preferences import HomeSettings, settings_for
from app.memo.models import MemoFolder
from app.models import QuickTemplate

register = template.Library()


@register.simple_tag(takes_context=True)
def life_settings(context: Context) -> HomeSettings:
    """ホームの表示設定をテンプレートに渡す。"""
    return settings_for(context["request"])


@register.simple_tag(takes_context=True)
def life_scope(context: Context) -> dict[str, str]:
    """操作を区別するセッション情報を取得する。"""

    request = context["request"]
    if context.get("is_demo"):
        return {}
    return {
        "binding": session_scope(request, "binding"),
        "key": session_scope(request, "storage"),
        "vault": recovery_scope(request, "index"),
        "recovery": recovery_scope(request, "storage"),
    }


@register.simple_tag(takes_context=True)
def quick_pins(context: Context) -> QuerySet[QuickTemplate]:
    """固定したクイック登録項目を取得する。"""
    return (
        QuickTemplate.objects.filter(user=context["request"].user, pinned=True)
        .order_by("position", "-pk")
        .only("pk", "title")[:3]
    )


@register.simple_tag
def search_groups() -> tuple[str, ...]:
    """検索できる対象の選択肢を用意する。"""
    return (
        "メモ",
        "予定",
        "ToDo",
        "家計簿",
        "買い物",
        "習慣",
        "料理",
        "Workspace",
        "振り返り",
        "献立",
    )


@register.simple_tag(takes_context=True)
def search_folders(context: Context) -> Iterable[MemoFolder]:
    """検索対象のフォルダーを所有者で絞り込む。"""
    user = context["request"].user
    if not user.is_authenticated:
        return []
    return MemoFolder.objects.filter(user=user).only("pk", "name").order_by("name", "pk")
