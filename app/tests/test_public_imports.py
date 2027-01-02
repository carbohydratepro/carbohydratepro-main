"""モデルの読み込みと画面の読み込みを分けても従来の公開名が使えることを確認する。"""

from importlib import import_module

from django.test import SimpleTestCase


class PublicImportTests(SimpleTestCase):
    """従来の一覧ビューへの参照と公開範囲を確認する。"""

    def test_exported_view_names(self) -> None:
        """各機能の一覧はURL設定に使うビューと同じ関数を返す。"""
        for feature, view in (
            ("memo", "memo_list"),
            ("task", "task_list"),
            ("shopping", "shopping_list"),
            ("expenses", "expenses_list"),
        ):
            with self.subTest(feature=feature):
                package = import_module("app." + feature)
                views = import_module(".views", package.__name__)
                self.assertIs(getattr(package, view), getattr(views, view))
                with self.assertRaises(AttributeError):
                    self.fail(str(package.not_exported_view))
