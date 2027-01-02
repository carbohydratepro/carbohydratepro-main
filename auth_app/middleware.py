"""ログイン状態とアクセス状況の確認。"""

# middleware.py
import logging
from collections.abc import Callable

from django.contrib import messages
from django.contrib.auth import logout
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import add_never_cache_headers

from .models import CustomUser

# セキュリティログの設定
security_logger = logging.getLogger("security")


class LoginRequiredMiddleware:
    """保護されたビューの実行前にログイン状態を確認する。"""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        return response

    def process_view(
        self,
        request: HttpRequest,
        _view_func: Callable[..., HttpResponse],
        _view_args: list[object],
        _view_kwargs: dict[str, object],
    ) -> HttpResponseRedirect | None:
        # ログインページ, adminページ, トップページへのアクセスは除外
        """ビューの実行前にアクセス条件を確認する。"""
        allowed_paths = [reverse("login"), "/admin/", reverse("top")]
        if request.path not in allowed_paths:
            return HttpResponseRedirect(reverse("top"))
        return None


class AdminSecurityMiddleware:
    """管理サイトへの不正アクセスを監視・ブロックするミドルウェア"""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        # 管理サイトへのアクセス試行をログに記録
        if request.path.startswith("/admin/"):
            self.log_admin_access_attempt(request)
            # ダミーの404ページを返す
            raise Http404("Page not found")

        # 一般的な管理パスの試行をブロック
        suspicious_paths = [
            "/administrator/",
            "/wp-admin/",
            "/cpanel/",
            "/phpmyadmin/",
            "/management/",
            "/control/",
            "/panel/",
            "/dashboard/",
        ]

        for path in suspicious_paths:
            if request.path.startswith(path):
                self.log_suspicious_access(request, path)
                raise Http404("Page not found")

        response = self.get_response(request)
        return response

    def log_admin_access_attempt(self, request: HttpRequest) -> None:
        """管理サイトアクセス試行をログに記録"""
        security_logger.warning(
            "Admin access attempt - IP: %s, Path: %r, User-Agent: %r, Time: %s",
            self._get_client_ip(request),
            request.path,
            request.META.get("HTTP_USER_AGENT", "Unknown"),
            timezone.now(),
        )

    def log_suspicious_access(self, request: HttpRequest, path: str) -> None:
        """不審なアクセスをログに記録"""
        security_logger.critical(
            "Suspicious access attempt - IP: %s, Path: %r, User-Agent: %r, Time: %s",
            self._get_client_ip(request),
            path,
            request.META.get("HTTP_USER_AGENT", "Unknown"),
            timezone.now(),
        )

    def _get_client_ip(self, request: HttpRequest) -> str | None:
        """クライアントIPアドレスを取得"""
        x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
        if x_forwarded_for:
            ip = x_forwarded_for.split(",")[0]
        else:
            ip = request.META.get("REMOTE_ADDR")
        return ip


class PrivatePageCacheMiddleware:
    """ログアウトやアカウント切替後に認証済みのHTMLを再利用させない。"""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        self.prevent_reuse(request, response)
        return response

    @staticmethod
    def prevent_reuse(request: HttpRequest, response: HttpResponse) -> None:
        """認証済みページの応答にキャッシュ禁止を指定する。"""
        if request.user.is_authenticated and response.get("Content-Type", "").startswith(
            "text/html"
        ):
            add_never_cache_headers(response)


class EmailVerificationMiddleware:
    """メール認証が未完了のユーザーをチェックするミドルウェア"""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if isinstance(request.user, CustomUser) and request.user.is_authenticated:
            if not request.user.is_email_verified and self.requires_verification(request.path):
                messages.warning(
                    request, "メールアドレスの確認が完了していません。メールをご確認ください。"
                )
                logout(request)
                return redirect("signup_done")
            self.record_activity(request.user)
        return self.get_response(request)

    @staticmethod
    def requires_verification(path: str) -> bool:
        """ログイン・確認操作・静的ファイルなどを認証チェックから除外する。"""
        excluded_paths = [
            "/login/",
            "/logout/",
            "/signup/",
            "/signup_done/",
            "/verify-email/",
            "/resend-verification/",
            "/password_reset/",
            "/password_reset_done/",
            "/password_reset_confirm/",
            "/password_reset_complete/",
            "/top/",
            "/static/",
            "/media/",
            "/admin/",
        ]

        return not path.startswith(tuple(excluded_paths))

    @staticmethod
    def record_activity(user: CustomUser) -> None:
        """書き込み頻度を抑えながら最終利用日時を記録する。"""
        now = timezone.now()
        last_active = user.last_active_at
        if last_active is None or (now - last_active).total_seconds() > 1800:
            CustomUser.objects.filter(pk=user.pk).update(last_active_at=now)
            user.last_active_at = now
