"""アクティビティトラッキングミドルウェア"""

import logging
from collections.abc import Callable

from django.db import DatabaseError
from django.http import HttpRequest, HttpResponse

from auth_app.models import CustomUser
from project.public_pages import INDEXED_DEMOS

from .models import ActivityLog

logger = logging.getLogger(__name__)

# URL名 -> (page, action, 対象HTTPメソッド) のマッピング
TRACKING_CONFIG: dict[str, tuple[str, str, list[str]]] = {
    "dashboard": ("home", "view", ["GET"]),
    "life_goals": ("goals", "view", ["GET"]),
    "life_report": ("home", "view", ["GET"]),
    "life_weekly_list": ("cooking", "view", ["GET"]),
    "life_journal": ("home", "view", ["GET"]),
    "life_meals": ("cooking", "view", ["GET"]),
    "life_appearance": ("account", "view", ["GET"]),
    "life_link": ("home", "view", ["GET"]),
    "life_from": ("home", "view", ["GET"]),
    "workspace_list": ("workspace", "view", ["GET"]),
    "workspace_new": ("workspace", "view", ["GET"]),
    "workspace_edit": ("workspace", "view", ["GET"]),
    "workspace_create": ("workspace", "create", ["POST"]),
    "workspace_import_confirm": ("workspace", "create", ["POST"]),
    "workspace_change": ("workspace", "edit", ["POST"]),
    "trash": ("trash", "view", ["GET"]),
    "budget": ("budget", "view", ["GET"]),
    "contact": ("contact", "view", ["GET"]),
    "contact_detail": ("contact", "view", ["GET"]),
    "account_edit": ("account", "view", ["GET"]),
    "account_select": ("account", "view", ["GET"]),
    "account_add": ("account", "view", ["GET"]),
    "my_page": ("account", "view", ["GET"]),
    "expenses_settings": ("expenses", "view", ["GET"]),
    "memo_settings": ("memos", "view", ["GET"]),
    "task_settings": ("tasks", "view", ["GET"]),
    "copy_task_to_board": ("todo", "create", ["POST"]),
    "temp_task_sets_api": ("todo", "create", ["POST"]),
    "temp_task_clear_api": ("todo", "delete", ["POST"]),
    "memo_folder_create": ("memos", "create", ["POST"]),
    "bulk_delete_memos": ("memos", "delete", ["POST"]),
    "bulk_delete_expenses": ("expenses", "delete", ["POST"]),
    "bulk_delete_shopping_items": ("shopping", "delete", ["POST"]),
    # 家計簿
    "expense_list": ("expenses", "view", ["GET"]),
    "create_expenses": ("expenses", "create", ["POST"]),
    "edit_expenses": ("expenses", "edit", ["POST"]),
    "delete_expenses": ("expenses", "delete", ["POST"]),
    "recurring_payment_list": ("expenses", "view", ["GET"]),
    "create_recurring_payment": ("expenses", "create", ["POST"]),
    "edit_recurring_payment": ("expenses", "edit", ["POST"]),
    "delete_recurring_payment": ("expenses", "delete", ["POST"]),
    # タスク
    "task_list": ("tasks", "view", ["GET"]),
    "create_task": ("tasks", "create", ["POST"]),
    "edit_task": ("tasks", "edit", ["POST"]),
    "delete_task": ("tasks", "delete", ["POST"]),
    "temp_task_board": ("todo", "view", ["GET"]),
    "temp_task_api": ("todo", "create", ["POST"]),
    # メモ
    "memo_list": ("memos", "view", ["GET"]),
    "create_memo": ("memos", "create", ["POST"]),
    "edit_memo": ("memos", "edit", ["POST"]),
    "delete_memo": ("memos", "delete", ["POST"]),
    "toggle_memo_favorite": ("memos", "toggle", ["POST"]),
    # 買うものリスト
    "shopping_list": ("shopping", "view", ["GET"]),
    "create_shopping_item": ("shopping", "create", ["POST"]),
    "edit_shopping_item": ("shopping", "edit", ["POST"]),
    "delete_shopping_item": ("shopping", "delete", ["POST"]),
    "toggle_check_shopping": ("shopping", "toggle", ["POST"]),
    "clear_checked_shopping": ("shopping", "delete", ["POST"]),
    "update_shopping_count": ("shopping", "edit", ["POST"]),
    # 習慣トラッカー
    "habit_dashboard": ("habits", "view", ["GET"]),
    "habit_list": ("habits", "view", ["GET"]),
    "create_habit": ("habits", "create", ["POST"]),
    "edit_habit": ("habits", "edit", ["POST"]),
    "delete_habit": ("habits", "delete", ["POST"]),
    "toggle_habit": ("habits", "toggle", ["POST"]),
    # 料理記録
    "cooking_list": ("cooking", "view", ["GET"]),
    "cooking_detail": ("cooking", "view", ["GET"]),
    "cooking_create": ("cooking", "create", ["POST"]),
    "cooking_edit": ("cooking", "edit", ["POST"]),
    "cooking_delete": ("cooking", "delete", ["POST"]),
    "cooking_record_today": ("cooking", "create", ["POST"]),
    "cooking_history_add": ("cooking", "create", ["POST"]),
    "cooking_history_update": ("cooking", "edit", ["POST"]),
    "cooking_history_delete": ("cooking", "delete", ["POST"]),
}

# デモページ（未認証ユーザーのGETアクセスのみ記録）
DEMO_URL_NAMES: set[str] = {
    "demo_workspace",
    "demo_home",
    "demo_goals",
    "demo_cooking",
    *INDEXED_DEMOS,
    "demo_expenses_settings",
    "demo_task_settings",
    "demo_memo_settings",
    "demo_habit_list",
    "demo_recurring_payments",
}

# view アクションはGETのみ記録（ページ閲覧の重複カウント防止）
# 操作系はPOSTかつ成功レスポンス（200/201/302）のみ記録


class ActivityTrackingMiddleware:
    """ページアクセスと操作を自動的にActivityLogへ記録するミドルウェア"""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        self.record_activity(request, response)
        return response

    def record_activity(self, request: HttpRequest, response: HttpResponse) -> None:
        """記録対象を判定し、保存失敗時にも元の応答を返せるようにする。"""
        resolver_match = getattr(request, "resolver_match", None)
        if resolver_match is None:
            return
        url_name = resolver_match.url_name

        # デモページ: 未認証ユーザーのGETアクセスのみ記録
        if url_name in DEMO_URL_NAMES:
            self.record_demo(request, response, resolver_match.route or "")
            return

        # 以降は認証済みユーザーのみ対象
        if not isinstance(request.user, CustomUser) or not request.user.is_authenticated:
            return
        # スーパーユーザー・スタッフは記録しない（自分の操作でデータを汚さないため）
        if request.user.is_superuser or request.user.is_staff:
            return

        if url_name is None or url_name not in TRACKING_CONFIG:
            return

        event = self.classify(request, response, url_name)
        if event is None:
            return
        page, action = event
        try:
            ActivityLog.objects.create(
                route=resolver_match.route or "",
                page=page,
                action=action,
                user=request.user,
            )
        except DatabaseError as exc:
            logger.warning("操作履歴の記録に失敗しました (%s)", type(exc).__name__)

    @staticmethod
    def record_demo(request: HttpRequest, response: HttpResponse, route: str) -> None:
        """デモの正常な閲覧を利用者情報と切り離して記録する。"""
        if request.method == "GET" and response.status_code == 200:
            try:
                ActivityLog.objects.create(page="demo", action="view", user=None, route=route)
            except DatabaseError as exc:
                logger.warning("デモ操作の記録に失敗しました (%s)", type(exc).__name__)

    @staticmethod
    def classify(
        request: HttpRequest, response: HttpResponse, url_name: str
    ) -> tuple[str, str] | None:
        """画面表示と設定保存を区別し、成功した操作だけを集計する。"""
        page, action, methods = TRACKING_CONFIG[url_name]

        if request.method == "POST" and getattr(request, "settings_saved", False):
            action = "settings"
        elif request.method == "POST" and url_name == "life_goals" and response.status_code == 302:
            action = request.POST.get("action", "")
            if action not in {"create", "edit", "toggle", "delete"}:
                return None
        elif request.method == "POST" and url_name == "contact" and response.status_code == 302:
            action = "create"
        elif request.method not in methods:
            return None

        # 成功レスポンスのみ記録（200, 201, 302）
        if action == "view" and response.status_code != 200:
            return None
        if response.status_code not in (200, 201, 302):
            return None

        return page, action
