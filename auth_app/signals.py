"""認証に伴う状態更新の登録。"""

from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.dispatch import receiver
from django.http import HttpRequest

from . import services
from .models import CustomUser


@receiver(user_logged_in)
def record_login_history(*, request: HttpRequest, user: CustomUser, **kwargs: object) -> None:
    """ログイン成功時にログイン履歴を記録"""
    services.record_login_success(user, request)
    services.remember_authenticated_account(request, user)


@receiver(user_login_failed)
def record_failed_login(
    *, credentials: dict[str, str], request: HttpRequest | None, **kwargs: object
) -> None:
    """ログイン失敗時にログイン履歴を記録"""
    email = credentials.get("username")
    if request is not None:
        services.record_login_failure(email, request)


@receiver(user_logged_in)
def log_admin_staff_login(*, request: HttpRequest, user: CustomUser, **kwargs: object) -> None:
    """管理者またはスタッフのログインをログ記録・メール通知"""
    services.notify_admin_login(user, request)
