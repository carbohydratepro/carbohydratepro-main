"""管理用URLと共通の応答制御。"""

import logging
from collections.abc import Callable

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import resolve

logger = logging.getLogger(__name__)


class MaintenanceModeMiddleware:
    """
    メンテナンスモード中はメンテナンスページを表示するミドルウェア。
    スタッフユーザーはメンテナンスページをバイパスできる。
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if getattr(settings, "MAINTENANCE_MODE", False) and not self.is_exempt(request):
            response = render(request, "maintenance.html", status=503)
            vars(request)["_planned_maintenance_response"] = True
            return response

        return self.get_response(request)

    @staticmethod
    def is_exempt(request: HttpRequest) -> bool:
        """スタッフと公開ファイルの要求に限って停止中も通す。"""
        return (
            request.user.is_authenticated and getattr(request.user, "is_staff", False)
        ) or request.path.startswith(("/static/", "/media/"))


class AdminSecurityMiddleware:
    """
    管理サイトへのアクセスを制限するミドルウェア
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        # 管理サイトが無効になっている場合は404を返す
        if not getattr(settings, "ADMIN_ENABLED", True):
            try:
                resolved = resolve(request.path_info)
            except Http404:
                # resolve に失敗した場合は通常通り処理を続行
                resolved = None
            if resolved is not None:
                # 名前なしのURLパターンでは url_name が None になる
                namespace = resolved.namespace or ""
                url_name = resolved.url_name or ""
                if "admin" in namespace or "admin" in url_name:
                    logger.warning(
                        "Blocked admin access attempt from %s to %r",
                        request.META.get("REMOTE_ADDR", "unknown"),
                        request.path,
                    )
                    raise Http404("Page not found")

        self.log_access(request)
        return self.get_response(request)

    @staticmethod
    def log_access(request: HttpRequest) -> None:
        """管理画面へのアクセスを認証状態に応じたレベルで記録する。"""
        if "/admin" in request.path or "system-control-panel" in request.path:
            user_agent = request.META.get("HTTP_USER_AGENT", "unknown")
            ip_address = request.META.get("REMOTE_ADDR", "unknown")

            if request.user.is_authenticated:
                logger.info("Admin access by user ID %s from %s", request.user.pk, ip_address)
            else:
                logger.warning(
                    "Unauthenticated admin access attempt from %s - User-Agent: %r",
                    ip_address,
                    user_agent,
                )
