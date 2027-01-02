"""生活管理アプリの起動設定。"""

from django.apps import AppConfig as DjangoAppConfig


class AppConfig(DjangoAppConfig):
    """生活管理アプリの初期設定。"""

    default_auto_field = 'django.db.models.BigAutoField'
    name = 'app'
