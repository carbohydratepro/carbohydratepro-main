"""送信を行わず、テスト用のサイト情報で画面とメールを検証する。"""

from django.test import override_settings


def example_site() -> override_settings:
    """テストごとに独立したサイト設定を適用する。"""
    return override_settings(
        SITE_DOMAIN="example.com",
        SITE_PROTOCOL="http",
        SITE_NAME="CarbohydratePro",
        DEFAULT_FROM_EMAIL="no-reply@example.com",
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
