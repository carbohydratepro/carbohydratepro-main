"""一時タスクのボード、セット、APIの動作を検証する。"""

import json

from django.test import Client, TestCase
from django.urls import reverse

from app.task.models import TempTaskItem, TempTaskSet
from tests.factories import UserFactory


class TempTaskBoardViewTest(TestCase):
    """一時タスクボードビューのテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.client = Client()

    def test_board_view_requires_login(self) -> None:
        """未ログイン時はリダイレクトされることを確認"""
        response = self.client.get(reverse("temp_task_board"))
        self.assertNotEqual(response.status_code, 200)
        self.assertIn(response.status_code, [301, 302])

    def test_board_view_accessible_when_logged_in(self) -> None:
        """ログイン時にボード画面が表示されることを確認"""
        self.client.force_login(self.user)
        response = self.client.get(reverse("temp_task_board"))
        self.assertEqual(response.status_code, 200)

    def test_board_view_uses_correct_template(self) -> None:
        """正しいテンプレートが使用されることを確認"""
        self.client.force_login(self.user)
        response = self.client.get(reverse("temp_task_board"))
        self.assertTemplateUsed(response, "app/task/board.html")


class TempTaskApiTest(TestCase):
    """一時タスク API のテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.other_user = UserFactory()
        self.client = Client()

    def test_api_requires_login(self) -> None:
        """未ログイン時はリダイレクトされることを確認"""
        response = self.client.get(reverse("temp_task_api"))
        self.assertIn(response.status_code, [301, 302])

    def test_get_tasks_returns_empty_list(self) -> None:
        """タスクなし時に空リストが返ることを確認"""
        self.client.force_login(self.user)
        response = self.client.get(reverse("temp_task_api"))
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertEqual(data["tasks"], [])

    def test_create_task(self) -> None:
        """タスク作成APIのテスト"""
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("temp_task_api"),
            data=json.dumps({"title": "テストタスク", "status": "todo"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        data = json.loads(response.content)
        self.assertEqual(data["title"], "テストタスク")
        self.assertEqual(data["status"], "todo")
        self.assertTrue(TempTaskItem.objects.filter(user=self.user, title="テストタスク").exists())

    def test_create_task_invalid_status(self) -> None:
        """不正なステータスで作成失敗することを確認"""
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("temp_task_api"),
            data=json.dumps({"title": "タスク", "status": "invalid"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

    def test_create_task_empty_title(self) -> None:
        """空タイトルで作成失敗することを確認"""
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("temp_task_api"),
            data=json.dumps({"title": "", "status": "todo"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

    def test_get_tasks_returns_only_own_tasks(self) -> None:
        """自分のタスクのみ返ることを確認"""
        TempTaskItem.objects.create(user=self.user, title="自分のタスク", status="todo")
        TempTaskItem.objects.create(user=self.other_user, title="他人のタスク", status="todo")

        self.client.force_login(self.user)
        response = self.client.get(reverse("temp_task_api"))
        data = json.loads(response.content)
        self.assertEqual(len(data["tasks"]), 1)
        self.assertEqual(data["tasks"][0]["title"], "自分のタスク")

    def test_update_task(self) -> None:
        """タスク更新APIのテスト"""
        task = TempTaskItem.objects.create(user=self.user, title="元のタイトル", status="todo")
        self.client.force_login(self.user)
        response = self.client.put(
            reverse("temp_task_detail_api", args=[task.id]),
            data=json.dumps({"title": "新しいタイトル", "status": "doing"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        task.refresh_from_db()
        self.assertEqual(task.title, "新しいタイトル")
        self.assertEqual(task.status, "doing")

    def test_update_other_users_task_returns_404(self) -> None:
        """他人のタスクを更新できないことを確認"""
        task = TempTaskItem.objects.create(
            user=self.other_user, title="他人のタスク", status="todo"
        )
        self.client.force_login(self.user)
        response = self.client.put(
            reverse("temp_task_detail_api", args=[task.id]),
            data=json.dumps({"title": "書き換え"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 404)

    def test_delete_task(self) -> None:
        """タスク削除APIのテスト"""
        task = TempTaskItem.objects.create(user=self.user, title="削除するタスク", status="todo")
        self.client.force_login(self.user)
        response = self.client.delete(reverse("temp_task_detail_api", args=[task.id]))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(TempTaskItem.objects.filter(id=task.id).exists())

    def test_clear_rejects_invalid_scope_and_only_removes_the_requested_set(self) -> None:
        """壊れた削除要求を全件削除に切り替えない。"""
        self.client.force_login(self.user)
        first = TempTaskSet.objects.create(user=self.user, name="買い物")
        second = TempTaskSet.objects.create(user=self.user, name="予定")
        for target in (first, second, None):
            TempTaskItem.objects.create(user=self.user, task_set=target, title="残す")
        url = reverse("temp_task_clear_api")
        cases = (
            "{",
            "null",
            "[]",
            '{"set":1}',
            '{"set_id":null}',
            '{"set_id":true}',
            '{"set_id":0}',
            '{"set_id":-1}',
            '{"set_id":[]}',
            '{"set_id":9223372036854775808}',
        )
        for payload in cases:
            with self.subTest(payload=payload):
                response = self.client.delete(url, data=payload, content_type="application/json")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(TempTaskItem.objects.filter(user=self.user).count(), 3)
        response = self.client.delete(
            url, data=json.dumps({"set_id": first.pk}), content_type="application/json"
        )
        self.assertEqual(response.json()["deleted"], 1)
        self.assertEqual(self.client.delete(url).json()["deleted"], 1)
        self.assertEqual(TempTaskItem.objects.get(user=self.user).task_set_id, second.pk)

    def test_malformed_titles_and_sets_never_change_the_task(self) -> None:
        """文字列以外のタイトルや上限を超える入力を拒否する。"""
        self.client.force_login(self.user)
        task = TempTaskItem.objects.create(user=self.user, title="元の内容")
        url = reverse("temp_task_detail_api", args=[task.pk])
        for title in (True, None, list[str](), "x" * 201, "a\x00b", "\ud800"):
            body = json.dumps({"title": title})
            self.assertEqual(
                self.client.put(url, body, content_type="application/json").status_code, 400
            )
            self.assertEqual(
                self.client.post(
                    reverse("temp_task_api"), body, content_type="application/json"
                ).status_code,
                400,
            )
        for name in (list[str](), None, 3, "\udfff"):
            response = self.client.post(
                reverse("temp_task_sets_api"),
                json.dumps({"name": name}),
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 400)
        task.refresh_from_db()
        self.assertEqual(task.title, "元の内容")
        self.assertEqual(TempTaskItem.objects.filter(user=self.user).count(), 1)

    def test_clear_all_tasks(self) -> None:
        """全削除APIのテスト"""
        TempTaskItem.objects.create(user=self.user, title="タスク1", status="todo")
        TempTaskItem.objects.create(user=self.user, title="タスク2", status="doing")
        TempTaskItem.objects.create(user=self.other_user, title="他人のタスク", status="todo")

        self.client.force_login(self.user)
        response = self.client.delete(reverse("temp_task_clear_api"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(TempTaskItem.objects.filter(user=self.user).exists())
        # 他人のタスクは削除されない
        self.assertTrue(TempTaskItem.objects.filter(user=self.other_user).exists())


class TempTaskSetApiTest(TestCase):
    """一時タスクセット API のテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.other_user = UserFactory()
        self.client = Client()

    def test_sets_api_requires_login(self) -> None:
        """未ログイン時はリダイレクトされることを確認"""
        response = self.client.get(reverse("temp_task_sets_api"))
        self.assertIn(response.status_code, [301, 302])

    def test_get_sets_creates_default_on_empty(self) -> None:
        """セットがない場合にデフォルトセットが自動作成される"""
        self.client.force_login(self.user)
        response = self.client.get(reverse("temp_task_sets_api"))
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertEqual(len(data["sets"]), 1)
        self.assertEqual(data["sets"][0]["name"], "デフォルト")

    def test_get_sets_assigns_unset_tasks_to_default(self) -> None:
        """既存の未割り当てタスクがデフォルトセットへ移される"""
        task = TempTaskItem.objects.create(user=self.user, title="既存タスク", status="todo")
        self.assertIsNone(task.task_set)

        self.client.force_login(self.user)
        self.client.get(reverse("temp_task_sets_api"))

        task.refresh_from_db()
        self.assertIsNotNone(task.task_set)

    def test_create_set(self) -> None:
        """セット作成APIのテスト"""
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("temp_task_sets_api"),
            data=json.dumps({"name": "仕事用"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        data = json.loads(response.content)
        self.assertEqual(data["name"], "仕事用")
        self.assertTrue(TempTaskSet.objects.filter(user=self.user, name="仕事用").exists())

    def test_create_set_empty_name_fails(self) -> None:
        """空名のセット作成は失敗する"""
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("temp_task_sets_api"),
            data=json.dumps({"name": ""}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

    def test_rename_set(self) -> None:
        """セットリネームAPIのテスト"""
        task_set = TempTaskSet.objects.create(user=self.user, name="元の名前")
        self.client.force_login(self.user)
        response = self.client.put(
            reverse("temp_task_set_detail_api", args=[task_set.id]),
            data=json.dumps({"name": "新しい名前"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        task_set.refresh_from_db()
        self.assertEqual(task_set.name, "新しい名前")

    def test_delete_set(self) -> None:
        """セット削除APIのテスト（2セット以上ある場合）"""
        s1 = TempTaskSet.objects.create(user=self.user, name="セット1")
        s2 = TempTaskSet.objects.create(user=self.user, name="セット2")
        self.client.force_login(self.user)
        response = self.client.delete(reverse("temp_task_set_detail_api", args=[s2.id]))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(TempTaskSet.objects.filter(id=s2.id).exists())
        self.assertTrue(TempTaskSet.objects.filter(id=s1.id).exists())

    def test_delete_last_set_fails(self) -> None:
        """最後の1セットは削除できない"""
        task_set = TempTaskSet.objects.create(user=self.user, name="唯一のセット")
        self.client.force_login(self.user)
        response = self.client.delete(reverse("temp_task_set_detail_api", args=[task_set.id]))
        self.assertEqual(response.status_code, 400)
        self.assertTrue(TempTaskSet.objects.filter(id=task_set.id).exists())

    def test_tasks_filtered_by_set(self) -> None:
        """set_idでタスクがフィルタリングされる"""
        s1 = TempTaskSet.objects.create(user=self.user, name="セット1")
        s2 = TempTaskSet.objects.create(user=self.user, name="セット2")
        TempTaskItem.objects.create(
            user=self.user, task_set=s1, title="セット1のタスク", status="todo"
        )
        TempTaskItem.objects.create(
            user=self.user, task_set=s2, title="セット2のタスク", status="todo"
        )

        self.client.force_login(self.user)
        response = self.client.get(reverse("temp_task_api") + f"?set_id={s1.id}")
        data = json.loads(response.content)
        self.assertEqual(len(data["tasks"]), 1)
        self.assertEqual(data["tasks"][0]["title"], "セット1のタスク")
