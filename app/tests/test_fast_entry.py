"""クイック登録の重複防止と再送の検証。"""

from uuid import uuid4

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from app.life.delivery import session_scope
from app.memo.models import Memo, MemoFolder
from app.models import Category, PaymentMethod, ShoppingItem, Task, Transaction
from app.task.models import TempTaskItem
from tests.factories import UserFactory
from tests.responses import ClientResponse, LifeResult


class FastEntryTest(TestCase):
    """クイック登録の再送と所有者確認を検証する。"""

    def setUp(self) -> None:
        self.user, self.other = UserFactory(), UserFactory()
        self.client.force_login(self.user)

    def post(self, op: str, **fields: object) -> ClientResponse[LifeResult]:
        """本人としてクイック登録を送信する。"""
        return self.client.post(reverse("life_action"), {"owner": self.user.pk, "op": op, **fields})

    def test_batch_replay_and_scope(self) -> None:
        """一括登録の再送と利用者の境界を検証する。"""
        request = self.client.get(reverse("dashboard")).wsgi_request
        fields = {
            "kind": "shopping",
            "lines": "茶\n\n 豆 \n茶",
            "submission": str(uuid4()),
            "binding": session_scope(request, "binding"),
        }
        self.assertEqual(self.post("batch", **fields).json()["added"], 2)
        self.assertTrue(self.post("batch", **fields).json()["replayed"])
        fields.update(submission=str(uuid4()))
        self.assertEqual(self.post("batch", **fields).json()["added"], 0)
        self.assertEqual(ShoppingItem.objects.filter(user=self.user).count(), 2)
        fields.update(kind="todo", submission=str(uuid4()), set="-2")
        self.assertEqual(self.post("batch", **fields).status_code, 400)
        self.assertFalse(TempTaskItem.objects.filter(user=self.user).exists())

    def test_pin_order_limit_and_edit(self) -> None:
        """固定項目の順序と上限を編集後も保つ。"""
        ids: list[str] = []
        for i in range(4):
            rows = self.post("template_save", kind="todo", title=str(i)).json()["templates"]
            key = next(t["id"] for t in rows if t["values"]["title"] == str(i))
            ids.append(key)
            self.assertEqual(self.post("template_pin", id=key).status_code, 400 if i == 3 else 200)
        rows = self.post("template_up", id=ids[0]).json()["templates"]
        self.assertEqual(sum(t["pinned"] for t in rows), 3)
        self.assertEqual(
            self.post("template_save", id=ids[0], kind="todo", title="書き換え").status_code, 200
        )
        self.assertContains(self.client.get(reverse("dashboard")), "書き換え")
        self.client.force_login(self.other)
        self.assertEqual(self.post("template_pin", id=ids[0], owner=self.other.pk).status_code, 404)

    def test_search_more_and_scope(self) -> None:
        """検索の続きも本人の項目だけを返す。"""
        folder = MemoFolder.objects.create(user=self.user, name="予定")
        for i in range(7):
            self.post("create", kind="memo", title=f"テスト記録{i}")
        Memo.objects.filter(user=self.user).update(folder=folder)
        data = self.post("search", q="テスト記録", folder=folder.pk).json()
        self.assertEqual(data["more"], ["メモ"])
        self.assertEqual(len(data["results"]), 5)
        self.assertEqual(
            len(
                self.post("search", restore=data["token"], more="メモ", offset=5).json()["results"]
            ),
            2,
        )
        self.client.force_login(self.other)
        self.assertTrue(
            self.post("search", restore=data["token"], owner=self.other.pk).json()["expired"]
        )

    def test_plan_undo_and_note_replay(self) -> None:
        """予定化の取り消しとメモの再送を検証する。"""
        a, b = [TempTaskItem.objects.create(user=self.user, title=s) for s in ["本", "机"]]
        self.client.post(
            reverse("life_link", args=["schedule"]),
            {"owner": self.user.pk, "day": "2027-01-01", "todo": a.pk, "additional": [b.pk]},
        )
        self.assertEqual(Task.objects.filter(user=self.user).count(), 2)
        self.client.post(reverse("life_link", args=["undo-schedule"]), {"owner": self.user.pk})
        self.assertFalse(Task.objects.filter(user=self.user).exists())
        self.assertEqual(TempTaskItem.objects.filter(user=self.user, status="todo").count(), 2)
        self.post("create", kind="memo", title="メモ")
        note = Memo.objects.get(user=self.user)
        data = {
            "owner": self.user.pk,
            "title": "予定",
            "day": "2027-02-02",
            "submission": str(uuid4()),
        }
        for _ in range(2):
            self.client.post(reverse("life_from", args=["noteplan", note.pk]), data)
        self.assertEqual(Task.objects.filter(user=self.user).count(), 1)
        self.assertTrue(Memo.objects.filter(user=self.user).exists())

    def test_purchase_date(self) -> None:
        """購入日に指定した日付を使う。"""
        item = ShoppingItem.objects.create(
            user=self.user, title="米", is_checked=True, frequency="one_time", price=230
        )
        url = reverse("life_link", args=["receipt"])
        self.assertContains(self.client.get(url), "checked")
        self.client.post(
            url,
            {
                "owner": self.user.pk,
                "items": [item.pk],
                "day": "2026-12-31",
                "total": 222,
                "purpose": "食材",
                "category": Category.objects.create(user=self.user, name="食").pk,
                "payment": PaymentMethod.objects.create(user=self.user, name="財布").pk,
            },
        )
        self.assertEqual(
            str(timezone.localdate(Transaction.objects.get(user=self.user).date)), "2026-12-31"
        )
