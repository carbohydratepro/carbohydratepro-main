# middleware.py
import logging
from collections.abc import Callable
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect, Http404
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import add_never_cache_headers
from django.contrib import messages
from django.shortcuts import redirect

# セキュリティログの設定
security_logger = logging.getLogger('security')

class LoginRequiredMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        return response

    def process_view(
        self,
        request: HttpRequest,
        view_func: Callable[..., HttpResponse],
        view_args: list[object],
        view_kwargs: dict[str, object],
    ) -> HttpResponseRedirect | None:
        # ログインページ, adminページ, トップページへのアクセスは除外
        allowed_paths = [reverse('login'), '/admin/', reverse('top')]
        if request.path not in allowed_paths:
            return HttpResponseRedirect(reverse('top'))
        return None


class AdminSecurityMiddleware:
    """管理サイトへの不正アクセスを監視・ブロックするミドルウェア"""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        # 管理サイトへのアクセス試行をログに記録
        if request.path.startswith('/admin/'):
            self._log_admin_access_attempt(request)
            # ダミーの404ページを返す
            raise Http404("Page not found")

        # 一般的な管理パスの試行をブロック
        suspicious_paths = [
            '/administrator/', '/wp-admin/', '/cpanel/', '/phpmyadmin/',
            '/management/', '/control/', '/panel/', '/dashboard/'
        ]

        for path in suspicious_paths:
            if request.path.startswith(path):
                self._log_suspicious_access(request, path)
                raise Http404("Page not found")

        response = self.get_response(request)
        return response

    def _log_admin_access_attempt(self, request: HttpRequest) -> None:
        """管理サイトアクセス試行をログに記録"""
        security_logger.warning(
            f"Admin access attempt - IP: {self._get_client_ip(request)}, "
            f"Path: {request.path}, User-Agent: {request.META.get('HTTP_USER_AGENT', 'Unknown')}, "
            f"Time: {timezone.now()}"
        )

    def _log_suspicious_access(self, request: HttpRequest, path: str) -> None:
        """不審なアクセスをログに記録"""
        security_logger.critical(
            f"Suspicious access attempt - IP: {self._get_client_ip(request)}, "
            f"Path: {path}, User-Agent: {request.META.get('HTTP_USER_AGENT', 'Unknown')}, "
            f"Time: {timezone.now()}"
        )

    def _get_client_ip(self, request: HttpRequest) -> str | None:
        """クライアントIPアドレスを取得"""
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0]
        else:
            ip = request.META.get('REMOTE_ADDR')
        return ip


class PrivatePageCacheMiddleware:
    """ログアウトやアカウント切替後に認証済みのHTMLを再利用させない。"""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        if request.user.is_authenticated and response.get('Content-Type', '').startswith('text/html'):
            add_never_cache_headers(response)
        return response


class EmailVerificationMiddleware:
    """メール認証が未完了のユーザーをチェックするミドルウェア"""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        # メール認証チェックを除外するパス
        excluded_paths = [
            '/login/', '/logout/', '/signup/', '/signup_done/', 
            '/verify-email/', '/resend-verification/', '/password_reset/',
            '/password_reset_done/', '/password_reset_confirm/',
            '/password_reset_complete/', '/top/', '/static/', '/media/',
            '/admin/'
        ]
        
        # ユーザーがログインしているか、かつメール未認証の場合
        if request.user.is_authenticated and hasattr(request.user, 'is_email_verified'):
            # 除外パスに該当しない場合のみチェック
            if not any(request.path.startswith(path) for path in excluded_paths):
                if not request.user.is_email_verified:
                    messages.warning(
                        request,
                        'メールアドレスの確認が完了していません。メールをご確認ください。'
                    )
                    # メール未認証の場合はログアウトしてサインアップ完了ページへ
                    from django.contrib.auth import logout
                    logout(request)
                    return redirect('signup_done')

        # 最終アクティブ日時を30分ごとに更新
        if request.user.is_authenticated and hasattr(request.user, 'last_active_at'):
            now = timezone.now()
            last_active = request.user.last_active_at
            if last_active is None or (now - last_active).total_seconds() > 1800:
                from django.contrib.auth import get_user_model
                get_user_model().objects.filter(pk=request.user.pk).update(last_active_at=now)
                request.user.last_active_at = now

        response = self.get_response(request)
        return response
