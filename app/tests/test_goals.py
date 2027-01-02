"""期間ごとの目標の保存、権限、競合、表示を確認する。"""

from datetime import date

from django.test import Client, TestCase
from django.urls import reverse

from app.models import ActivityLog, Goal
from tests.factories import UserFactory


class GoalTests(TestCase):
    """本人が選択した期間の目標だけを操作できること。"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.other = UserFactory()
        self.client.force_login(self.user)
        self.page = reverse("life_goals")
        self.url = self.page + "?day=2027-01-01"
        self.data = {"owner": str(self.user.pk), "period": "week", "start": "2026-12-28"}
        self.item = Goal.objects.create(
            user=self.user,
            period="week",
            start=date(2026, 12, 28),
            title="週の非公開目標",
        )
        self.edit = {**self.data, "item": str(self.item.pk), "revision": "1"}

    def test_new_year_separates_year_month_but_preserves_week(self) -> None:
        """元日が週の途中なら前年からの同じ週を参照する。"""
        for period in ("year", "month"):
            response = self.client.post(
                self.url,
                {
                    **self.data,
                    "period": period,
                    "start": "2027-01-01",
                    "action": "create",
                    "title": "今年の計画",
                },
            )
            self.assertEqual(response.status_code, 302)
        self.assertEqual(Goal.objects.filter(title="今年の計画").count(), 2)
        december = self.client.get(self.page, {"day": "2026-12-31"})
        self.assertContains(december, self.item.title)
        self.assertNotContains(december, "今年の計画")
        self.assertContains(self.client.get(self.page, {"day": "2027-01-03"}), self.item.title)
        self.assertNotContains(self.client.get(self.page, {"day": "2027-01-04"}), self.item.title)
        self.assertIn("no-store", self.client.get(self.url)["Cache-Control"])

    def test_toggle_edit_and_delete_guard_revisions(self) -> None:
        """二重送信による達成取消や古い画面からの上書き・削除を防止する。"""
        for expected in (302, 409):
            response = self.client.post(self.url, {**self.edit, "action": "toggle"})
            self.assertEqual(response.status_code, expected)
        self.item.refresh_from_db()
        self.assertTrue(self.item.done)
        stale = self.client.post(
            self.url,
            {
                **self.edit,
                "action": "edit",
                "title": "別の目標",
                "note": "保護する下書き",
            },
        )
        self.assertContains(stale, "保護する下書き", status_code=409)
        change = {
            **self.edit,
            "revision": "2",
            "action": "edit",
            "title": "更新した目標",
            "note": "<script>demo()</script>",
        }
        self.assertEqual(self.client.post(self.url, change).status_code, 302)
        response = self.client.get(self.url)
        self.assertContains(response, "&lt;script&gt;demo()&lt;/script&gt;")
        self.assertNotContains(response, "<script>demo()</script>")
        delete = {**self.edit, "action": "delete", "confirm": "yes"}
        self.assertEqual(self.client.post(self.url, delete).status_code, 409)
        self.assertEqual(self.client.post(self.url, {**delete, "revision": "3"}).status_code, 302)
        self.assertFalse(Goal.objects.exists())
        logs = ActivityLog.objects.filter(page="goals", user=self.user)
        self.assertEqual(
            set(logs.values_list("action", flat=True)), {"view", "edit", "toggle", "delete"}
        )
        self.assertFalse(logs.filter(route__contains="更新した目標").exists())

    def test_other_owner_period_and_malformed_requests_cannot_write(self) -> None:
        """所有者、期間の境界、不正な指定を検査する。"""
        for bad in (
            {"owner": str(self.other.pk)},
            {"period": "year"},
            {"start": "2027-01-01"},
            {"item": "9" * 100},
            {"action": "delete"},
            {"period": "bad"},
        ):
            with self.subTest(bad=bad):
                response = self.client.post(self.url, {**self.edit, "action": "toggle", **bad})
                self.assertEqual(response.status_code, 404)
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(self.url), self.item.title)
        for action in ("toggle", "edit", "delete"):
            response = self.client.post(
                self.url,
                {
                    **self.edit,
                    "owner": str(self.other.pk),
                    "action": action,
                    "confirm": "yes",
                    "title": "変更",
                },
            )
            self.assertEqual(response.status_code, 404)
        self.item.refresh_from_db()
        self.assertEqual(self.item.revision, 1)

    def test_title_note_limits_and_duplicates(self) -> None:
        """空白、長すぎる入力、同じ期間での重複を拒否する。"""
        for title, note in [
            ("  ", ""),
            ("本" * 101, ""),
            ("本", "記" * 501),
            (self.item.title, ""),
        ]:
            response = self.client.post(
                self.url,
                {
                    **self.data,
                    "action": "create",
                    "title": title,
                    "note": note,
                },
            )
            self.assertEqual(response.status_code, 409)
        self.assertEqual(Goal.objects.count(), 1)

    def test_access_and_read_only_demo(self) -> None:
        """デモに個人情報を渡さず、匿名更新も CSRF のない更新も許さない。"""
        demo = reverse("demo_goals")
        self.assertNotContains(self.client.get(demo), self.item.title)
        self.assertEqual(self.client.post(demo, self.data).status_code, 405)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        self.assertEqual(csrf.post(self.url, self.data).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertEqual(self.client.post(self.url, self.data).status_code, 302)
        self.assertContains(self.client.get(demo), "本を24冊読む")

    def test_limits_and_leap_day(self) -> None:
        """選択日の上限と下限で壊れたリンクを出さず、うるう日の移動を確認する。"""
        for day in ("1900-01-01", "9998-12-31"):
            self.assertEqual(self.client.get(self.page, {"day": day}).status_code, 200)
        self.assertContains(self.client.get(self.page, {"day": "2028-02-29"}), "2029-02-28")
        for day in ("1899-01-01", "2027-02-29", "9999-12-31"):
            self.assertEqual(self.client.get(self.page, {"day": day}).status_code, 404)
