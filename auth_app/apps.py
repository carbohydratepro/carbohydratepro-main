"""認証アプリの起動設定。"""

from importlib import import_module

from django.apps import AppConfig


class AuthAppConfig(AppConfig):
    """認証処理とシグナルの初期設定。"""

    default_auto_field = "django.db.models.BigAutoField"
    name = "auth_app"

    def ready(self) -> None:

        import_module("auth_app.signals")
