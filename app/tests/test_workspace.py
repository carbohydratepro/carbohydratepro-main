"""図の保存・検証・復元のテスト。"""

import json

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from app.deletion import RestoreError, archive_and_delete, restore_deleted_item
from app.diagrams.models import Diagram, DiagramImportWindow
from app.diagrams.services import create_diagram
from app.diagrams.validation import MAX_BYTES, Invalid, decode, validate
from app.models import DeletedItem
from auth_app.models import CustomUser
from project.json_types import is_json_array, is_json_object
from tests.factories import UserFactory
from tests.responses import ClientResponse, DrawingResult


def shape(key: str = "a", kind: str = "rect", **options: object) -> dict[str, object]:
    """テスト用の図形を作る。"""
    return {
        "id": key,
        "kind": kind,
        "x": -100,
        "y": 0,
        "w": 120,
        "h": 60,
        "angle": 0,
        "text": "図形",
        "font": 16,
        "bold": False,
        "align": "center",
        "stroke": "#123456",
        "fill": "none",
        "color": "#000000",
        "weight": 2,
        "dashed": False,
        "alpha": 1,
        "locked": False,
        "group": None,
        **options,
    }


def drawing() -> dict[str, object]:
    """指定した図形を図面にまとめる。"""
    return {
        "format": "workspace",
        "version": 1,
        "grid": True,
        "snap": True,
        "title": "個人用の図",
        "items": [
            shape(),
            shape("b", "icon", icon="ec2"),
            shape("c", "edge", start="a", end="b", arrow="end", route="elbow"),
            shape("d", "ink", points=[[0, 1], [0.5, 0.5], [1, 0]]),
        ],
    }


@override_settings(WORKSPACE_IMPORT_ENABLED=True)
class WorkspaceTests(TestCase):
    """図の保存・共有・履歴と入力制限を検証する。"""

    def setUp(self) -> None:
        self.owner, self.other = UserFactory(), UserFactory()
        self.client.force_login(self.owner)
        self.base = reverse("workspace_list")
        self.doc = drawing()
        raw_items = self.doc["items"]
        if not is_json_array(raw_items):
            self.fail("図形の配列がありません。")
        self.items = [item for item in raw_items if is_json_object(item)]
        self.assertEqual(len(self.items), len(raw_items))

    def post(
        self, path: str, obj: object, revision: int = 1, user: CustomUser | None = None
    ) -> ClientResponse[DrawingResult]:
        """図の操作をJSONで送信する。"""
        return self.client.post(
            self.base + path,
            obj,
            content_type="application/json",
            HTTP_X_WORKSPACE_USER=str((user or self.owner).pk),
            HTTP_IF_MATCH=f'"{revision}"',
        )

    def test_partial_save_preserves_order_and_checks_owner_revision_and_limits(self) -> None:
        """差分保存の順序・所有者・版番号・上限を確認する。"""
        diagram = create_diagram(self.owner, self.doc)
        path = f"{diagram.public_id}/patch/"
        delta = dict(self.doc, items=[1, dict(shape(), x=20), 2], grid=False)
        self.assertEqual(self.post(path, delta, user=self.other).status_code, 403)
        self.client.force_login(self.other)
        self.assertEqual(self.post(path, delta, user=self.other).status_code, 404)
        self.client.force_login(self.owner)
        for invalid in (
            [0, 0],
            [False],
            [-1],
            [4],
            [2],
            [None],
            [0] * 1001,
            [dict(shape(), text="x" * 2001)],
            [dict(shape(), extra="bad")],
        ):
            with self.subTest(invalid=str(invalid)[:40]):
                self.assertEqual(self.post(path, dict(delta, items=invalid)).status_code, 400)
        diagram.refresh_from_db()
        self.assertEqual(diagram.document, self.doc)
        self.assertEqual(self.post(path, delta).json()["revision"], 2)
        self.assertEqual(self.post(path, delta).status_code, 409)
        diagram.refresh_from_db()
        self.assertEqual(
            diagram.document,
            dict(
                delta,
                items=[
                    self.items[1],
                    dict(shape(), x=20),
                    self.items[2],
                ],
            ),
        )
        self.assertEqual(self.post("create/", delta).status_code, 400)
        self.assertEqual(self.post("import/", delta).status_code, 400)

    def test_create_list_edit_conflict_rename_copy_delete_restore(self) -> None:
        """作成から競合処理と削除後の復元までを確認する。"""
        self.assertEqual(self.client.get(self.base + "new/").status_code, 200)
        self.assertFalse(Diagram.objects.exists())
        r = self.post("create/", self.doc)
        self.assertEqual(r.status_code, 201)
        url = r.json()["url"]
        path = url[len(self.base) :]
        for page in (self.base, url):
            response = self.client.get(page)
            self.assertIn("no-store", response["Cache-Control"])
            self.assertIn("private", response["Cache-Control"])
        self.assertEqual(
            self.post(path + "save/", dict(self.doc, grid=False)).json()["revision"], 2
        )
        self.assertEqual(self.post(path + "save/", self.doc).status_code, 409)
        self.assertEqual(self.post(path + "rename/", {"title": "更新"}, 2).status_code, 200)
        self.assertEqual(self.post(path + "duplicate/", {}, 3).status_code, 201)
        self.assertEqual(Diagram.objects.count(), 2)
        self.assertEqual(self.post(path + "delete/", {}, 2).status_code, 409)
        self.assertEqual(self.post(path + "delete/", {}, 3).status_code, 200)
        self.assertEqual(self.post(path + "save/", self.doc, 3).status_code, 404)
        deleted = DeletedItem.objects.get(user=self.owner)
        with self.assertRaises(RestoreError):
            restore_deleted_item(deleted, self.other)
        restored = restore_deleted_item(deleted, self.owner)
        if not isinstance(restored, Diagram):
            self.fail("図が復元されませんでした。")
        self.assertEqual(restored.document, dict(self.doc, grid=False, title="更新"))
        self.assertEqual(restored.revision, 4)
        self.assertEqual(self.post(path + "save/", self.doc, 3).status_code, 409)

    def test_owner_identity_required_everywhere(self) -> None:
        """図の全操作で所有者情報を求める。"""
        diagram = create_diagram(self.other, self.doc)
        path = str(diagram.public_id) + "/"
        self.assertNotContains(self.client.get(self.base), str(self.doc["title"]))
        self.assertEqual(self.client.get(self.base + path).status_code, 404)
        for op, obj in (
            ("save", self.doc),
            ("delete", {}),
            ("duplicate", {}),
            ("rename", {"title": "別名"}),
        ):
            self.assertEqual(self.post(path + op + "/", obj).status_code, 404)
        for url in ("create/", "import/", "import/confirm/"):
            self.assertEqual(self.post(url, self.doc, user=self.other).status_code, 403)
        self.assertEqual(
            self.client.get(
                self.base + "session/", HTTP_X_WORKSPACE_USER=str(self.other.pk)
            ).status_code,
            403,
        )
        self.client.logout()
        self.assertEqual(self.client.get(self.base).status_code, 302)
        self.assertEqual(self.post("create/", self.doc).status_code, 401)
        self.assertEqual(Diagram.objects.get().user, self.other)

    def test_csrf_required(self) -> None:
        """書き込みにはCSRF検証を求める。"""
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        for url in ("create/", "import/", "import/confirm/"):
            self.assertEqual(
                client.post(
                    self.base + url,
                    self.doc,
                    content_type="application/json",
                    HTTP_X_WORKSPACE_USER=str(self.owner.pk),
                ).status_code,
                403,
            )

    def test_preview_and_confirm_round_trip(self) -> None:
        """プレビューから読み込みを確定できる。"""
        original = create_diagram(self.other, self.doc)
        preview = self.post("import/", self.doc)
        self.assertEqual(preview.json()["preview"], original.document)
        self.assertEqual(Diagram.objects.count(), 1)
        self.assertEqual(self.post("import/confirm/", self.doc).status_code, 201)
        new = Diagram.objects.get(user=self.owner)
        self.assertNotEqual(original.public_id, new.public_id)
        self.assertEqual(original.document, new.document)

    @override_settings(WORKSPACE_IMPORT_ENABLED=False)
    def test_import_can_be_disabled(self) -> None:
        """インポートを設定で無効にできる。"""
        self.assertNotContains(self.client.get(self.base), 'id="ws-file"')
        for op in ("import/", "import/confirm/"):
            self.assertEqual(self.post(op, self.doc).status_code, 404)
        self.assertFalse(Diagram.objects.exists())
        self.assertEqual(self.post("create/", self.doc).status_code, 201)

    def test_rate_limit_is_scoped(self) -> None:
        """利用制限を利用者ごとに適用する。"""
        self.post("import/", self.doc)
        DiagramImportWindow.objects.update(attempts=20)
        self.assertEqual(self.post("import/confirm/", self.doc).status_code, 429)
        self.assertFalse(Diagram.objects.exists())
        self.client.force_login(self.other)
        self.assertEqual(self.post("import/", self.doc, user=self.other).status_code, 200)

    def test_invalid_input_is_atomic(self) -> None:
        """不正な入力で途中の状態を残さない。"""
        path = self.post("create/", self.doc).json()["url"][len(self.base) :]
        for invalid in (
            dict(self.doc, user=2),
            dict(self.doc, version=2),
            dict(self.doc, public_id="a"),
            dict(self.doc, items=[shape(url="https://example.invalid")]),
        ):
            for op in ("create/", "import/", "import/confirm/", path + "save/"):
                self.assertEqual(self.post(op, invalid).status_code, 400)
        self.assertEqual(Diagram.objects.get().document, self.doc)
        self.assertFalse(DeletedItem.objects.exists())

    def test_edges_can_precede_shapes_but_must_target_distinct_shapes(self) -> None:
        """接続線の保存順序に依存せず、未定義の接続先と自己参照を拒否する。"""
        edge = shape("c", "edge", start="a", end="b", arrow="end", route="elbow")
        validate({**self.doc, "items": [edge, shape("a"), shape("b")]})
        for end in ("a", "c", "missing"):
            with self.subTest(end=end), self.assertRaises(Invalid):
                validate({**self.doc, "items": [{**edge, "end": end}, shape("a")]})

    def test_patch_rejects_invalid_arrays_and_boolean_indexes(self) -> None:
        """差分内の不正な配列や真偽値の添字で元の図を壊さない。"""
        diagram = create_diagram(self.owner, self.doc)
        path = f"{diagram.public_id}/patch/"
        cases: tuple[object, ...] = ([True], [False], [None], {}, "0", [[0]])
        for items in cases:
            with self.subTest(items=items):
                reply = self.post(path, {**self.doc, "items": items})
                self.assertEqual(reply.status_code, 400)
        self.assertEqual(Diagram.objects.get().document, self.doc)

    def test_strict_json_and_values(self) -> None:
        """JSONと図形の値を厳格に検証する。"""
        for raw in (
            b'{"k":1,"k":2}',
            b'{"a":{"b":1,"b":2}}',
            b"\xff",
            b"PK\x03\x04",
            b"[" * 14 + b"]" * 14,
        ):
            with self.assertRaises(Invalid):
                decode(raw)
        for item in (
            dict(shape(), angle=True),
            dict(shape(), w=float("inf")),
            dict(shape(), x=float("nan")),
            dict(shape(), text="\ud800"),
            dict(shape(), font=100),
            dict(shape(), text="a" * 2001),
            dict(shape(), fill="url(file)"),
            dict(shape(), group=["a"]),
            dict(shape(), id=""),
            shape(kind="icon", icon="missing"),
            shape(kind="ink", points=[[0, -1], [1, 2]]),
            shape(kind="edge", start="lost", end="b", route="elbow", arrow="none"),
        ):
            with self.assertRaises(Invalid):
                validate(dict(self.doc, items=[item]))
        with self.assertRaises(Invalid):
            validate(dict(self.doc, items=[shape(), shape()]))

    def test_size_boundary_and_limits(self) -> None:
        """保存量の境界と上限を確認する。"""
        raw = json.dumps(self.doc).encode().ljust(MAX_BYTES)
        self.assertEqual(self.post("import/", raw).status_code, 200)
        self.assertEqual(self.post("import/confirm/", raw + b" ").status_code, 413)
        items = [shape(str(i)) for i in range(1000)]
        self.assertEqual(self.post("create/", dict(self.doc, items=items)).status_code, 201)
        for bad in (
            [*items, shape("extra")],
            [shape(kind="ink", points=[[0, 0]] * 20001)],
            [dict(shape(str(i)), text="字" * 2000) for i in range(26)],
        ):
            with self.assertRaises(Invalid):
                validate(dict(self.doc, items=bad))

    def test_capacity_prevents_restore_and_creation(self) -> None:
        """上限到達時は新規作成も復元も拒否する。"""
        trash = archive_and_delete(create_diagram(self.owner, self.doc), self.owner)
        Diagram.objects.bulk_create(
            [
                Diagram(user=self.owner, title=self.doc["title"], document=self.doc)
                for _ in range(100)
            ]
        )
        self.assertEqual(self.post("import/confirm/", self.doc).status_code, 400)
        self.assertEqual(self.post("create/", self.doc).status_code, 400)
        with self.assertRaises(RestoreError):
            restore_deleted_item(trash, self.owner)
        self.assertEqual(DeletedItem.objects.count(), 1)

    def test_text_escaped_in_script_and_list(self) -> None:
        """図の文字を一覧とスクリプトに安全に埋め込む。"""
        marker = "</script><example>"
        self.items[0]["text"] = marker
        url = self.post("create/", dict(self.doc, title=marker)).json()["url"]
        for page in (self.base, url):
            self.assertNotContains(self.client.get(page), marker)

    def test_full_size_export_can_be_reopened_and_saved(self) -> None:
        # 空白の水増しをせず、座標・要素・文字だけでちょうど1 MiBにする。
        """最大サイズの書き出し結果を開いて保存できる。"""
        points = [[0.1234567890123456, 0.2345678901234567]] * 20000
        items = [shape("ink", "ink", points=points)]
        doc = dict(self.doc, items=items)

        def encode() -> bytes:
            return json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode()

        remaining = MAX_BYTES - len(encode())
        while remaining > 50000:
            entry = dict(shape(str(len(items))), text="")
            items.append(entry)
            remaining -= 1 + len(
                json.dumps(entry, ensure_ascii=False, separators=(",", ":")).encode()
            )
        self.assertLessEqual(len(items), 1000)
        for item in items[1:]:
            item["text"] = "a" * min(2000, remaining)
            remaining -= len(item["text"])
            if not remaining:
                break
        raw = encode()
        self.assertEqual(len(raw), MAX_BYTES)
        self.assertEqual(self.post("import/", raw).json()["preview"], doc)
        path = self.post("import/confirm/", raw).json()["url"][len(self.base) :]
        self.assertEqual(self.post(path + "save/", raw).status_code, 200)
        self.assertEqual(Diagram.objects.get().document, doc)

    def test_invalid_restore_keeps_history(self) -> None:
        """不正な図を復元せず履歴を保つ。"""
        trash = archive_and_delete(create_diagram(self.owner, self.doc), self.owner)
        trash.payload["object"]["fields"]["document"]["version"] = 0
        trash.save(update_fields=["payload"])
        with self.assertRaises(RestoreError):
            restore_deleted_item(trash, self.owner)
        self.assertFalse(Diagram.objects.exists())
        self.assertEqual(DeletedItem.objects.count(), 1)

    def test_wrong_content_or_missing_revision_cannot_modify(self) -> None:
        """形式や版番号が不正な要求では更新しない。"""
        owner = {"X-Workspace-User": str(self.owner.pk)}
        path = self.post("create/", self.doc).json()["url"]
        self.assertEqual(
            self.client.post(
                path + "save/", self.doc, content_type="application/json", headers=owner
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.post(self.base + "import/", {"doc": "{}"}, headers=owner).status_code, 400
        )
        self.assertEqual(
            self.client.post(
                self.base + "import/",
                self.doc,
                content_type="application/json",
                HTTP_CONTENT_ENCODING="gzip",
                headers=owner,
            ).status_code,
            400,
        )
        self.assertEqual(Diagram.objects.get().revision, 1)
