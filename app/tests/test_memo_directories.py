"""メモのフォルダー操作の検証。"""

from django.test import TestCase
from django.urls import reverse

from app.deletion import RestoreError, archive_and_delete, restore_deleted_item
from app.memo.forms import MemoForm
from app.memo.models import Memo, MemoFolder
from app.models import DeletedItem
from tests.factories import MemoTypeFactory, UserFactory


class MemoDirectoryTests(TestCase):
    """メモの階層操作と復元を検証する。"""

    @classmethod
    def setUpTestData(cls) -> None:
        cls.user = UserFactory()
        cls.other = UserFactory()
        cls.memo_type = MemoTypeFactory(user=cls.user)
        cls.folder = MemoFolder.objects.create(user=cls.user, name="仕事")
        cls.child = MemoFolder.objects.create(user=cls.user, name="会議", parent=cls.folder)
        cls.foreign = MemoFolder.objects.create(user=cls.other, name="非公開")
        cls.memo = Memo.objects.create(
            user=cls.user,
            title="議事録",
            content="本文",
            memo_type=cls.memo_type,
            folder=cls.child,
        )
        cls.root_memo = Memo.objects.create(
            user=cls.user, title="既存メモ", memo_type=cls.memo_type
        )

    def setUp(self) -> None:
        self.client.force_login(self.user)

    def action(self, kind: str, pk: int, action: str) -> str:
        """フォルダー操作を送信する。"""
        return reverse("memo_directory_action", args=[kind, pk, action])

    def test_private_fragments_and_edit_conflict(self) -> None:
        """部分表示を非公開にし古い版の保存を拒否する。"""
        headers = {"X-Requested-With": "XMLHttpRequest"}
        for url in (
            reverse("memo_list"),
            reverse("memo_detail", args=[self.memo.pk]),
            self.action("folder", self.folder.pk, "edit"),
        ):
            full = self.client.get(url)
            part = self.client.get(url, headers=headers)
            self.assertNotContains(part, "<script")
            self.assertNotContains(part, "app-topbar")
            self.assertLess(len(part.content), len(full.content))
            self.assertIn("no-store", part["Cache-Control"])
            self.assertIn("X-Requested-With", part["Vary"])
        detail = self.client.get(reverse("memo_detail", args=[self.memo.pk]), headers=headers)
        self.assertContains(detail, "本文", count=2)  # aria-label と本文のソースのみ
        url = reverse("edit_memo", args=[self.memo.pk])
        version = self.memo.updated_date.isoformat()
        self.assertContains(self.client.get(url, headers=headers), version)
        fields = {
            "title": "初回",
            "content": "本文",
            "memo_type": self.memo_type.pk,
            "memo_version": version,
        }
        self.assertTrue(self.client.post(url, fields, headers=headers).json()["success"])
        stale = self.client.post(url, dict(fields, title="古い画面"), headers=headers)
        self.assertEqual(stale.status_code, 409)
        self.memo.refresh_from_db()
        self.assertEqual(self.memo.title, "初回")
        self.client.force_login(self.other)
        self.assertEqual(
            self.client.get(
                reverse("memo_detail", args=[self.memo.pk]), headers=headers
            ).status_code,
            404,
        )

    def test_browse_and_open(self) -> None:
        """一覧からフォルダーを開く。"""
        root = self.client.get(reverse("memo_list"))
        self.assertContains(root, "既存メモ")
        self.assertNotContains(root, "議事録")
        self.assertNotContains(root, "非公開")
        child = self.client.get(reverse("memo_list"), {"folder": self.child.pk})
        self.assertContains(child, "議事録")
        self.assertEqual(
            [item.pk for item in child.context["breadcrumbs"]], [self.folder.pk, self.child.pk]
        )
        detail = self.client.get(reverse("memo_detail", args=[self.memo.pk]))
        self.assertContains(detail, "本文")
        self.assertContains(self.client.get(reverse("memo_list"), {"search": "議事録"}), "議事録")

    def test_popup_actions_return_json_and_validation(self) -> None:
        """ポップアップ操作に入力エラーを含むJSONを返す。"""
        headers = {"X-Requested-With": "XMLHttpRequest"}
        url = reverse("memo_folder_create")
        response = self.client.post(url, {"name": "新規", "destination": ""}, headers=headers)
        self.assertEqual(response.json(), {"success": True})
        response = self.client.post(url, {"name": "新規", "destination": ""}, headers=headers)
        self.assertFalse(response.json()["success"])
        self.assertIn("__all__", response.json()["errors"])
        self.assertEqual(
            self.client.post(
                self.action("folder", self.foreign.pk, "delete"), headers=headers
            ).status_code,
            404,
        )
        response = self.client.post(
            self.action("folder", self.folder.pk, "delete"), headers=headers
        )
        self.assertEqual(response.json(), {"success": True})

    def test_mixed_bulk_selection_deduplicates_subtrees_and_scopes_owner(self) -> None:
        """親子の混在選択で本人の項目だけを一度ずつ削除する。"""
        response = self.client.post(
            reverse("bulk_delete_memos"),
            {
                "ids": [
                    f"folder:{self.folder.pk}",
                    f"folder:{self.child.pk}",
                    f"folder:{self.foreign.pk}",
                    self.memo.pk,
                    self.root_memo.pk,
                ],
            },
            content_type="application/json",
        )
        self.assertEqual(response.json(), {"success": True, "deleted": 2})
        self.assertTrue(MemoFolder.objects.filter(pk=self.foreign.pk).exists())
        self.assertFalse(Memo.objects.filter(user=self.user).exists())
        self.assertEqual(DeletedItem.objects.filter(user=self.user).count(), 2)

    def test_bulk_rejects_invalid_payload_without_deleting(self) -> None:
        """不正な一括選択では一件も削除しない。"""
        invalid: list[object] = [[], {"ids": ["folder:no"]}, {"ids": None}, {"ids": [True]}]
        for data in invalid:
            self.assertEqual(
                self.client.post(
                    reverse("bulk_delete_memos"), data, content_type="application/json"
                ).status_code,
                400,
            )
        self.assertTrue(Memo.objects.filter(pk=self.memo.pk).exists())

    def test_create_rename_move_and_copy(self) -> None:
        """フォルダーを登録・改名・移動・複製する。"""
        self.client.post(reverse("memo_folder_create"), {"name": "保存先", "destination": ""})
        destination = MemoFolder.objects.get(user=self.user, name="保存先")
        response = self.client.post(
            self.action("folder", self.child.pk, "edit"),
            {"name": "会議2", "destination": destination.pk},
        )
        self.assertEqual(response.status_code, 302)
        self.child.refresh_from_db()
        self.assertEqual(self.child.parent_id, destination.pk)
        self.assertEqual(self.child.name, "会議2")
        response = self.client.post(
            self.action("folder", destination.pk, "copy"),
            {"name": "保存先コピー", "destination": ""},
        )
        self.assertEqual(response.status_code, 302)
        copied = MemoFolder.objects.get(name="保存先コピー", user=self.user)
        self.assertEqual(Memo.objects.get(folder__parent=copied).content, "本文")
        self.assertTrue(Memo.objects.filter(pk=self.memo.pk).exists())

    def test_memo_move_copy_and_folder_creation_default(self) -> None:
        """メモの移動と複製で登録先を引き継ぐ。"""
        response = self.client.get(reverse("create_memo"), {"folder": self.child.pk})
        self.assertEqual(response.context["form"].initial["folder"], self.child)
        self.client.post(
            self.action("memo", self.memo.pk, "copy"), {"name": "議事録コピー", "destination": ""}
        )
        copy = Memo.objects.get(user=self.user, title="議事録コピー")
        self.assertEqual(copy.content, self.memo.content)
        self.assertIsNone(copy.folder)
        self.client.post(
            self.action("memo", copy.pk, "edit"),
            {"name": "移動済み", "destination": self.folder.pk},
        )
        copy.refresh_from_db()
        self.assertEqual(copy.folder_id, self.folder.pk)

    def test_cannot_move_or_copy_into_descendants(self) -> None:
        """配下への移動と複製による循環を防ぐ。"""
        for action in ("edit", "copy"):
            for destination in (self.folder, self.child):
                response = self.client.post(
                    self.action("folder", self.folder.pk, action),
                    {"name": "循環", "destination": destination.pk},
                )
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "自分自身や配下")
        self.folder.refresh_from_db()
        self.assertIsNone(self.folder.parent)

    def test_duplicate_and_invalid_names_do_not_overwrite(self) -> None:
        """重複名と不正な名前で既存項目を上書きしない。"""
        for name in ("仕事", "../危険", ".", "A/B", "A\\B"):
            response = self.client.post(
                reverse("memo_folder_create"), {"name": name, "destination": ""}
            )
            self.assertEqual(response.status_code, 200)
        self.assertEqual(MemoFolder.objects.filter(user=self.user).count(), 2)

    def test_ownership_and_authentication(self) -> None:
        """ログインと所有者を確認する。"""
        for path in [
            self.action("folder", self.foreign.pk, "edit"),
            self.action("folder", self.foreign.pk, "delete"),
        ]:
            self.assertEqual(self.client.get(path).status_code, 404)
            self.assertEqual(
                self.client.post(path, {"name": "盗用", "destination": ""}).status_code, 404
            )
        response = self.client.post(
            self.action("memo", self.memo.pk, "edit"),
            {"name": "盗用", "destination": self.foreign.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.memo.refresh_from_db()
        self.assertEqual(self.memo.folder_id, self.child.pk)
        form = MemoForm(
            {"title": "test", "memo_type": self.memo_type.pk, "folder": self.foreign.pk},
            user=self.user,
        )
        self.assertFalse(form.is_valid())
        self.client.force_login(self.other)
        self.assertEqual(
            self.client.get(reverse("memo_detail", args=[self.memo.pk])).status_code, 404
        )
        self.client.logout()
        self.assertEqual(
            self.client.get(reverse("memo_detail", args=[self.memo.pk])).status_code, 302
        )

    def test_delete_subtree_is_one_recoverable_entry(self) -> None:
        """配下の一括削除を一件の履歴から復元する。"""
        for index in range(12):
            Memo.objects.create(
                user=self.user, title=f"メモ{index}", folder=self.child, memo_type=self.memo_type
            )
        url = self.action("folder", self.folder.pk, "delete")
        self.assertContains(self.client.get(url), "メモ13件")
        self.assertTrue(MemoFolder.objects.filter(pk=self.folder.pk).exists())
        self.client.post(url)
        self.assertFalse(MemoFolder.objects.filter(pk=self.child.pk).exists())
        self.assertTrue(Memo.objects.filter(pk=self.root_memo.pk).exists())
        self.assertEqual(DeletedItem.objects.filter(user=self.user).count(), 1)
        restore_deleted_item(DeletedItem.objects.get(user=self.user), self.user)
        self.assertEqual(Memo.objects.filter(folder=self.child).count(), 13)

    def test_deleted_memo_restores_to_root_when_folder_missing(self) -> None:
        """元のフォルダーがないメモをルートに戻す。"""
        history = archive_and_delete(self.memo, self.user)
        archive_and_delete(self.folder, self.user)
        restored = restore_deleted_item(history, self.user)
        if not isinstance(restored, Memo):
            self.fail("メモが復元されませんでした。")
        self.assertIsNone(restored.folder)

    def test_legacy_edit_preserves_folder_and_explicit_empty_moves_to_root(self) -> None:
        """旧フォームで所属を保ち空欄指定時だけルートへ移す。"""
        data = {"title": "更新", "memo_type": self.memo_type.pk, "content": "変更後"}
        self.client.post(reverse("edit_memo", args=[self.memo.pk]), data)
        self.memo.refresh_from_db()
        self.assertEqual(self.memo.folder_id, self.child.pk)
        self.client.post(reverse("edit_memo", args=[self.memo.pk]), {**data, "folder": ""})
        self.memo.refresh_from_db()
        self.assertIsNone(self.memo.folder)

    def test_invalid_folder_query(self) -> None:
        """不正なフォルダー指定を扱う。"""
        for value in ("bad", "-1", "99999999999999999999999", str(self.foreign.pk)):
            self.assertEqual(
                self.client.get(reverse("memo_list"), {"folder": value}).status_code, 404
            )

    def test_restore_collision_keeps_history_and_no_partial_tree(self) -> None:
        """復元先の衝突で履歴を残し一部だけの復元を防ぐ。"""
        history = archive_and_delete(self.folder, self.user)
        MemoFolder.objects.create(user=self.user, name="仕事")
        with self.assertRaises(RestoreError):
            restore_deleted_item(history, self.user)
        self.assertTrue(DeletedItem.objects.filter(pk=history.pk).exists())
        self.assertFalse(Memo.objects.filter(pk=self.memo.pk).exists())

    def test_depth_limit_and_get_requests_never_modify(self) -> None:
        """階層上限と参照時の変更禁止を確認する。"""
        parent = None
        for index in range(32):
            parent = MemoFolder.objects.create(user=self.user, name=f"階層{index}", parent=parent)
        if parent is None:
            self.fail("親フォルダーがありません。")
        count = MemoFolder.objects.filter(user=self.user).count()
        response = self.client.post(
            reverse("memo_folder_create"), {"name": "深すぎる", "destination": parent.pk}
        )
        self.assertContains(response, "32階層")
        self.client.get(self.action("folder", self.folder.pk, "copy"))
        self.client.get(self.action("folder", self.folder.pk, "edit"))
        self.assertEqual(MemoFolder.objects.filter(user=self.user).count(), count)

    def test_demo_navigation_is_database_independent(self) -> None:
        """デモの移動に実際のメモを使わない。"""
        self.client.logout()
        response = self.client.get(reverse("demo_memos"), {"folder": 3})
        self.assertContains(response, "Python学習メモ")
        self.assertContains(response, "demoSignupModal")
