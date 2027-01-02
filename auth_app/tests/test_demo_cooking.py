"""デモ調理画面の固定データと、閲覧記録の独立性を確認する。"""

from unittest.mock import patch

from django.db import OperationalError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from app.models import ActivityLog


class DemoCookingTest(SimpleTestCase):
    """閲覧記録を除き、デモの検索や表示にはDB接続を必要としない。"""

    def setUp(self) -> None:
        self.record = self.enterContext(patch.object(ActivityLog.objects, "create", autospec=True))

    def test_demo_is_public_and_uses_no_database(self) -> None:
        """料理の例を未ログインで固定データから閲覧できる。"""
        response = self.client.get(reverse("demo_cooking"))
        self.record.assert_called_once_with(
            page="demo", action="view", user=None, route=response.resolver_match.route
        )
        self.assertContains(response, "チキンカレー")
        self.assertContains(response, "demoSignupModal")
        self.assertEqual(response.context["page_obj"].paginator.count, 3)

    def test_search_sort_and_empty_results(self) -> None:
        """検索・並べ替え・該当なしを確認する。"""
        response = self.client.get(reverse("demo_cooking"), {"search": "鶏肉"})
        self.assertEqual(response.context["page_obj"].paginator.count, 1)
        response = self.client.get(reverse("demo_cooking"), {"sort": "count"})
        self.assertEqual(response.context["page_obj"][0].title, "トマトパスタ")
        response = self.client.get(reverse("demo_cooking"), {"search": "存在しない料理"})
        self.assertContains(response, "条件に一致する料理がありません。")

    def test_invalid_parameters_are_safe(self) -> None:
        """不正な検索条件でも安全に表示する。"""
        response = self.client.get(reverse("demo_cooking"), {"sort": "invalid", "page": "invalid"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["sort"], "recent")

    def test_tracking_failure_does_not_break_demo(self) -> None:
        """閲覧履歴の保存が失敗してもページを表示できる。"""
        self.record.side_effect = OperationalError("private connection details")
        with self.assertLogs("app.middleware", level="WARNING") as logs:
            response = self.client.get(reverse("demo_cooking"))
        self.assertContains(response, "チキンカレー")
        self.assertNotIn("private connection details", " ".join(logs.output))


class DemoActivityTest(TestCase):
    """実際の閲覧記録は匿名で1件だけ作成される。"""

    def test_anonymous_visit(self) -> None:
        """公開デモに利用者情報を紐付けない。"""
        response = self.client.get(reverse("demo_cooking"))
        self.assertEqual(response.status_code, 200)
        record = ActivityLog.objects.get(page="demo", action="view")
        self.assertIsNone(record.user)
        self.assertEqual(record.route, response.resolver_match.route)
