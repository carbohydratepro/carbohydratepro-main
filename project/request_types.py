"""ログイン必須画面のユーザーと設定更新の記録。"""

from django.core.exceptions import PermissionDenied
from django.http import HttpRequest

from auth_app.models import CustomUser


def signed_in_user(request: HttpRequest) -> CustomUser:
    """ログイン済みの本人に限定し、所有者のない処理を防ぐ。"""
    user = request.user
    if not isinstance(user, CustomUser) or not user.is_authenticated:
        raise PermissionDenied
    return user


class SettingsRequest(HttpRequest):
    """設定の保存に成功した場合のみミドルウェアに記録を伝える。"""

    settings_saved: bool
