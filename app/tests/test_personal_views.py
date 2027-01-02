"""個人用の一覧と履歴の検証。"""

import json
from datetime import datetime, timedelta

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.timezone import get_current_timezone

from app.diagrams.services import create_diagram
from app.expenses.selectors import build_monthly_chart_data
from app.models import (
    Category,
    CookingDish,
    Diagram,
    EditHistory,
    HomePreference,
    MealPlan,
    Memo,
    PaymentMethod,
    Transaction,
)
from app.task.models import TempTaskItem
from app.tests.test_workspace import drawing
from tests.factories import UserFactory


class PersonalViews(TestCase):
    """個人設定と履歴の分離を検証する。"""

    def setUp(self) -> None:
        self.owner, self.other = UserFactory(), UserFactory()
        self.client.force_login(self.owner)

    def test_aggregate_only_one_query_and_year_boundaries(self) -> None:
        """一回の集計で年の境界を正しく扱う。"""
        category = Category.objects.create(user=self.owner, name="日常")
        payment = PaymentMethod.objects.create(user=self.owner, name="現金")
        for when, kind in [
            (datetime(2026, 12, 31, 23, 59, 59, 999999, tzinfo=get_current_timezone()), "expense"),
            (datetime(2026, 1, 1, tzinfo=get_current_timezone()), "income"),
            (datetime(2027, 1, 1, tzinfo=get_current_timezone()), "expense"),
        ]:
            Transaction.objects.create(
                user=self.owner,
                date=when,
                category=category,
                payment_method=payment,
                amount=250,
                transaction_type=kind,
                purpose="テスト",
            )
        qs = Transaction.objects.filter(user=self.owner, category=category)
        with self.assertNumQueries(1):
            data = json.loads(build_monthly_chart_data(qs, 2026))["datasets"]
        self.assertEqual(data[0]["data"], [250] + [0] * 11)
        self.assertEqual(data[1]["data"], [0] * 11 + [250])

    def test_copy_meals_skips_filled_and_other_user(self) -> None:
        """献立の複製で登録済みの日と他人の項目を除く。"""
        a, b = [
            CookingDish.objects.create(user=self.owner, title=name) for name in ("煮物", "ご飯")
        ]
        day = timezone.localdate()
        for slot in ("morning", "noon"):
            MealPlan.objects.create(user=self.owner, day=day - timedelta(days=7), slot=slot, dish=a)
        MealPlan.objects.create(user=self.owner, day=day, slot="morning", dish=b)
        foreign = CookingDish.objects.create(user=self.other, title="他の人")
        MealPlan.objects.create(
            user=self.other, day=day - timedelta(days=7), slot="evening", dish=foreign
        )
        for _ in range(2):
            self.assertEqual(
                self.client.post(
                    reverse("life_meals"), {"owner": self.owner.pk, "copy_previous": "1"}
                ).status_code,
                302,
            )
        self.assertEqual(
            dict(MealPlan.objects.filter(user=self.owner, day=day).values_list("slot", "dish_id")),
            {"morning": b.pk, "noon": a.pk},
        )

    def test_bad_memo_history_never_overwrites_the_source(self) -> None:
        """本文の型が壊れた履歴では複製せず、最新のメモをそのまま残す。"""
        self.client.post(
            reverse("life_action"),
            {
                "op": "create",
                "owner": self.owner.pk,
                "kind": "memo",
                "title": "現行",
                "content": "保持",
            },
        )
        memo = Memo.objects.get(user=self.owner)
        entry = EditHistory.objects.create(memo=memo, data={"title": "旧", "content": []}, size=32)
        url = reverse("memo_history", args=[memo.pk])
        response = self.client.post(url, {"owner": self.owner.pk, "version": entry.pk})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(Memo.objects.filter(user=self.owner).count(), 1)
        memo.refresh_from_db()
        self.assertEqual(memo.content, "保持")

    def test_memo_history_retention_and_copy(self) -> None:
        """メモの保存世代と履歴からの複製を確認する。"""
        self.client.post(
            reverse("life_action"),
            {
                "owner": self.owner.pk,
                "op": "create",
                "kind": "memo",
                "title": "前",
                "content": "<old>",
            },
        )
        memo = Memo.objects.get(user=self.owner)
        for n in range(22):
            result = self.client.post(
                reverse("edit_memo", args=[memo.pk]),
                {
                    "title": "メモ" + str(n),
                    "content": "修正" + str(n),
                    "memo_type": memo.memo_type_id,
                },
            )
            self.assertEqual(result.status_code, 302)
        rows = EditHistory.objects.filter(memo=memo)
        self.assertEqual(rows.count(), 20)
        entry = rows[0]
        url = reverse("memo_history", args=[memo.pk])
        self.assertContains(self.client.get(url), "修正20")
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(
            self.client.post(url, {"owner": self.other.pk, "version": entry.pk}).status_code, 404
        )
        self.client.force_login(self.owner)
        self.assertEqual(
            self.client.post(url, {"owner": self.owner.pk, "version": entry.pk}).status_code, 302
        )
        self.assertEqual(Memo.objects.filter(user=self.owner).count(), 2)
        memo.refresh_from_db()
        self.assertEqual(memo.content, "修正21")
        rows.update(saved=timezone.now() - timedelta(days=31))
        self.assertEqual(self.client.get(url + "?version=" + str(entry.pk)).status_code, 404)
        call_command("prune_edit_history")
        self.assertFalse(rows.exists())

    def test_graph_history_revision_and_cleanup(self) -> None:
        """図の版番号と履歴の整理を確認する。"""
        graph = create_diagram(self.owner, drawing())
        url = reverse("workspace_change", args=[graph.public_id, "rename"])
        response = self.client.post(
            url,
            json.dumps({"title": "変更済み"}),
            content_type="application/json",
            HTTP_X_WORKSPACE_USER=str(self.owner.pk),
            HTTP_IF_MATCH='"1"',
        )
        self.assertEqual(response.status_code, 200)
        entry = EditHistory.objects.get(diagram=graph)
        url = reverse("drawing_history", args=[graph.public_id])
        self.assertContains(self.client.get(url), "old-drawing")
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.owner)
        self.assertEqual(
            self.client.post(url, {"owner": self.owner.pk, "version": entry.pk}).status_code, 302
        )
        self.assertEqual(Diagram.objects.filter(user=self.owner).count(), 2)
        graph.delete()
        self.assertFalse(EditHistory.objects.exists())

    def test_personal_options_and_check(self) -> None:
        """個人設定と確認状態を保持する。"""
        todo = TempTaskItem.objects.create(user=self.owner, title="今日済ませる")
        HomePreference.objects.create(user=self.owner, sidebar=["life_meals"], summary=["todos"])
        self.assertContains(self.client.get(reverse("dashboard")), todo.title)
        self.client.post(
            reverse("life_action"),
            {
                "op": "mark",
                "kind": "todo",
                "id": todo.pk,
                "restore": "todo",
                "day": timezone.localdate(),
                "done": "1",
                "owner": self.owner.pk,
            },
        )
        todo.refresh_from_db()
        self.assertEqual(todo.status, "done")
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(reverse("dashboard")), todo.title)
