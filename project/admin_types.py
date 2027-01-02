"""モデルと管理画面の対象型を対応付ける。Django の実行時には型引数を渡さない。"""

from typing import TYPE_CHECKING

from django.contrib import admin
from django.db.models import Model

if TYPE_CHECKING:

    class ModelAdmin[M: Model](admin.ModelAdmin[M]):
        """操作対象のモデルを指定した管理画面。"""

    class Inline[C: Model, P: Model](admin.TabularInline[C, P]):
        """親画面の中で編集する関連モデル。"""
else:

    class ModelAdmin[M: Model](admin.ModelAdmin):
        """実行時にモデル型を受け取れる管理画面。"""

    class Inline[C: Model, P: Model](admin.TabularInline):
        """実行時に子と親のモデル型を受け取れる関連一覧。"""
