"""部分遷移と表示範囲の検証。"""

import gzip
from unittest.mock import patch

from django.test import Client, TestCase
from django.urls import reverse

from app.task.models import TempTaskItem, TempTaskSet
from tests.factories import MemoFactory, ShoppingItemFactory, UserFactory


class PanelTests(TestCase):
    """部分遷移の安全性と表示内容を検証する。"""

    def setUp(self) -> None:
        self.owner = UserFactory()
        self.other = UserFactory()
        self.client.force_login(self.owner)
        self.headers = {"X-App-View": "1", "X-App-Owner": str(self.owner.pk)}

    def test_private_partial_only_for_the_logged_in_owner(self) -> None:
        """本人のログイン中だけ部分表示を許可する。"""
        MemoFactory(user=self.owner, title="所有者のメモ")
        MemoFactory(user=self.other, title="別ユーザーのメモ")
        url = reverse("memo_list")
        self.assertContains(self.client.get(url), "app-topbar")
        part = self.client.get(url, headers=self.headers)
        self.assertContains(part, "所有者のメモ")
        self.assertNotContains(part, "別ユーザーのメモ")
        self.assertNotContains(part, "app-topbar")
        self.assertIn("no-store", part["Cache-Control"])
        self.assertIn("X-App-View", part["Vary"])
        self.assertEqual(part["X-App-Owner"], str(self.owner.pk))
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url, headers=self.headers).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(url, headers=self.headers).status_code, 302)

    def test_compression_negotiation(self) -> None:
        """圧縮対応の要求に合わせて応答を選ぶ。"""
        url = reverse("task_list")
        headers = {**self.headers, "Accept-Encoding": "gzip"}
        plain = self.client.get(url, headers=headers)
        self.assertNotIn("Content-Encoding", plain)
        part = self.client.get(url, HTTP_SEC_FETCH_SITE="same-origin", headers=headers)
        self.assertEqual(part["Content-Encoding"], "gzip")
        self.assertIn("no-store", part["Cache-Control"])
        self.assertIn("Accept-Encoding", part["Vary"])
        self.assertLess(len(part.content), len(plain.content))
        self.assertIn(b'data-screen="task_list"', gzip.decompress(part.content))

    def test_board_snapshot_scoped_and_script_safe(self) -> None:
        """ボードの初期値を本人に限り安全に埋め込む。"""
        one = TempTaskSet.objects.create(user=self.owner, name="one", order=1)
        two = TempTaskSet.objects.create(user=self.owner, name="two", order=2)
        other = TempTaskSet.objects.create(user=self.other, name="secret", order=0)
        for tab in (one, two, other):
            TempTaskItem.objects.create(user=tab.user, task_set=tab, title=tab.name + "</script>")
        url = reverse("temp_task_board")
        part = self.client.get(url, HTTP_X_TASK_SET=str(two.pk), headers=self.headers)
        data = part.context["initial_board"]
        self.assertEqual(data["selected"], two.pk)
        self.assertEqual([t["title"] for t in data["tasks"]], ["two</script>"])
        self.assertNotContains(part, "two</script>")
        self.assertNotContains(part, "secret")
        self.assertEqual(
            self.client.get(url, HTTP_X_TASK_SET=str(other.pk), headers=self.headers).context[
                "initial_board"
            ]["selected"],
            one.pk,
        )

    def test_stale_login_and_missing_csrf_cannot_update(self) -> None:
        """古いログイン状態とCSRF情報のない更新を拒否する。"""
        item = ShoppingItemFactory(user=self.other)
        url = reverse("delete_shopping_item", args=[item.pk])
        headers = {**self.headers, "X-Requested-With": "XMLHttpRequest"}
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(url, headers=headers).status_code, 403)
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.other)
        headers["X-App-Owner"] = str(self.other.pk)
        self.assertEqual(protected.post(url, headers=headers).status_code, 403)
        item.refresh_from_db()

    def test_filter_skips_unneeded_chart_queries(self) -> None:
        """一覧の絞り込みで不要な集計を省く。"""
        with (
            patch("app.expenses.selectors.get_summary") as summary,
            patch("app.expenses.selectors.build_month_comparison_chart_data") as chart,
        ):
            for mode in ("month", "year"):
                part = self.client.get(
                    reverse("expense_list"),
                    {"view_mode": mode},
                    HTTP_X_REQUESTED_WITH="XMLHttpRequest",
                )
                self.assertEqual(part.status_code, 200)
                self.assertNotContains(part, "app-topbar")
            summary.assert_not_called()
            chart.assert_not_called()

    def test_check_repeated_request_sets_desired_state(self) -> None:
        """再送しても指定した状態を保つ。"""
        item = ShoppingItemFactory(user=self.owner)
        url = reverse("toggle_check_shopping", args=[item.pk])
        for _ in range(2):
            self.assertTrue(self.client.post(url, {"checked": "1"}).json()["is_checked"])
        self.assertFalse(self.client.post(url, {"checked": "0"}).json()["is_checked"])
