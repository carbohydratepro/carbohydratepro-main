import json

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from app.deletion import RestoreError, archive_and_delete, restore_deleted_item
from app.diagrams.models import Diagram, DiagramImportWindow
from app.diagrams.services import create_diagram
from app.diagrams.validation import MAX_BYTES, Invalid, decode, validate
from app.models import DeletedItem
from tests.factories import UserFactory


def shape(key="a", kind="rect", **options):
    return dict(id=key, kind=kind, x=-100, y=0, w=120, h=60, angle=0, text="図形", font=16, bold=False,
                align="center", stroke="#123456", fill="none", color="#000000", weight=2, dashed=False,
                alpha=1, locked=False, group=None, **options)


def drawing():
    return dict(format="workspace", version=1, grid=True, snap=True, title="個人用の図", items=[
        shape(), shape("b", "icon", icon="ec2"),
        shape("c", "edge", start="a", end="b", arrow="end", route="elbow"),
        shape("d", "ink", points=[[0, 1], [0.5, 0.5], [1, 0]]),
    ])


@override_settings(WORKSPACE_IMPORT_ENABLED=True)
class WorkspaceTests(TestCase):
    def setUp(self):
        self.owner, self.other = UserFactory(), UserFactory()
        self.client.force_login(self.owner)
        self.base = reverse("workspace_list")
        self.doc = drawing()

    def post(self, path, obj, revision=1, user=None):
        return self.client.post(self.base + path, obj, content_type="application/json",
                                HTTP_X_WORKSPACE_USER=str((user or self.owner).pk), HTTP_IF_MATCH=f'"{revision}"')

    def test_partial_save_preserves_order_and_checks_owner_revision_and_limits(self):
        diagram = create_diagram(self.owner, self.doc)
        path = f"{diagram.public_id}/patch/"
        delta = dict(self.doc, items=[1, dict(shape(), x=20), 2], grid=False)
        self.assertEqual(self.post(path, delta, user=self.other).status_code, 403)
        self.client.force_login(self.other)
        self.assertEqual(self.post(path, delta, user=self.other).status_code, 404)
        self.client.force_login(self.owner)
        for invalid in ([0, 0], [False], [-1], [4], [2], [None], [0] * 1001,
                        [dict(shape(), text="x" * 2001)], [dict(shape(), extra="bad")]):
            with self.subTest(invalid=str(invalid)[:40]):
                self.assertEqual(self.post(path, dict(delta, items=invalid)).status_code, 400)
        diagram.refresh_from_db()
        self.assertEqual(diagram.document, self.doc)
        self.assertEqual(self.post(path, delta).json()["revision"], 2)
        self.assertEqual(self.post(path, delta).status_code, 409)
        diagram.refresh_from_db()
        self.assertEqual(diagram.document, dict(delta, items=[
            self.doc["items"][1], dict(shape(), x=20), self.doc["items"][2],
        ]))
        self.assertEqual(self.post("create/", delta).status_code, 400)
        self.assertEqual(self.post("import/", delta).status_code, 400)

    def test_create_list_edit_conflict_rename_copy_delete_restore(self):
        self.assertEqual(self.client.get(self.base+"new/").status_code, 200)
        self.assertFalse(Diagram.objects.exists())
        r = self.post("create/", self.doc)
        self.assertEqual(r.status_code, 201)
        url = r.json()["url"]
        path = url[len(self.base):]
        for page in (self.base, url):
            response = self.client.get(page)
            self.assertIn("no-store", response["Cache-Control"])
            self.assertIn("private", response["Cache-Control"])
        self.assertEqual(self.post(path+"save/", dict(self.doc, grid=False)).json()["revision"], 2)
        self.assertEqual(self.post(path+"save/", self.doc).status_code, 409)
        self.assertEqual(self.post(path+"rename/", {"title":"更新"}, 2).status_code, 200)
        self.assertEqual(self.post(path+"duplicate/", {}, 3).status_code, 201)
        self.assertEqual(Diagram.objects.count(), 2)
        self.assertEqual(self.post(path+"delete/", {}, 2).status_code, 409)
        self.assertEqual(self.post(path+"delete/", {}, 3).status_code, 200)
        self.assertEqual(self.post(path+"save/", self.doc, 3).status_code, 404)
        deleted = DeletedItem.objects.get(user=self.owner)
        with self.assertRaises(RestoreError):
            restore_deleted_item(deleted, self.other)
        restored = restore_deleted_item(deleted, self.owner)
        self.assertEqual(restored.document, dict(self.doc, grid=False, title="更新"))
        self.assertEqual(restored.revision, 4)
        self.assertEqual(self.post(path+"save/", self.doc, 3).status_code, 409)

    def test_owner_identity_required_everywhere(self):
        diagram = create_diagram(self.other, self.doc)
        path = str(diagram.public_id)+"/"
        self.assertNotContains(self.client.get(self.base), self.doc["title"])
        self.assertEqual(self.client.get(self.base+path).status_code, 404)
        for op, obj in (("save", self.doc), ("delete", {}), ("duplicate", {}), ("rename", {"title":"別名"})):
            self.assertEqual(self.post(path+op+"/", obj).status_code, 404)
        for url in ("create/", "import/", "import/confirm/"):
            self.assertEqual(self.post(url, self.doc, user=self.other).status_code, 403)
        self.assertEqual(self.client.get(self.base+"session/", HTTP_X_WORKSPACE_USER=str(self.other.pk)).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.base).status_code, 302)
        self.assertEqual(self.post("create/", self.doc).status_code, 401)
        self.assertEqual(Diagram.objects.get().user, self.other)

    def test_csrf_required(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        for url in ("create/", "import/", "import/confirm/"):
            self.assertEqual(client.post(self.base+url, self.doc, content_type="application/json",
                                         HTTP_X_WORKSPACE_USER=str(self.owner.pk)).status_code, 403)

    def test_preview_and_confirm_round_trip(self):
        original = create_diagram(self.other, self.doc)
        preview = self.post("import/", self.doc)
        self.assertEqual(preview.json()["preview"], original.document)
        self.assertEqual(Diagram.objects.count(), 1)
        self.assertEqual(self.post("import/confirm/", self.doc).status_code, 201)
        new = Diagram.objects.get(user=self.owner)
        self.assertNotEqual(original.public_id, new.public_id)
        self.assertEqual(original.document, new.document)

    @override_settings(WORKSPACE_IMPORT_ENABLED=False)
    def test_import_can_be_disabled(self):
        self.assertNotContains(self.client.get(self.base), 'id="ws-file"')
        for op in ("import/", "import/confirm/"):
            self.assertEqual(self.post(op, self.doc).status_code, 404)
        self.assertFalse(Diagram.objects.exists())
        self.assertEqual(self.post("create/", self.doc).status_code, 201)

    def test_rate_limit_is_scoped(self):
        self.post("import/", self.doc)
        DiagramImportWindow.objects.update(attempts=20)
        self.assertEqual(self.post("import/confirm/", self.doc).status_code, 429)
        self.assertFalse(Diagram.objects.exists())
        self.client.force_login(self.other)
        self.assertEqual(self.post("import/", self.doc, user=self.other).status_code, 200)

    def test_invalid_input_is_atomic(self):
        path = self.post("create/", self.doc).json()["url"][len(self.base):]
        for invalid in (dict(self.doc, user=2), dict(self.doc, version=2), dict(self.doc, public_id="a"),
                        dict(self.doc, items=[shape(url="https://example.invalid")])):
            for op in ("create/", "import/", "import/confirm/", path+"save/"):
                self.assertEqual(self.post(op, invalid).status_code, 400)
        self.assertEqual(Diagram.objects.get().document, self.doc)
        self.assertFalse(DeletedItem.objects.exists())

    def test_strict_json_and_values(self):
        for raw in (b'{"k":1,"k":2}', b'{"a":{"b":1,"b":2}}', b'\xff', b'PK\x03\x04', b'['*14+b']'*14):
            with self.assertRaises(Invalid):
                decode(raw)
        for item in (dict(shape(), angle=True), dict(shape(), w=float("inf")), dict(shape(), x=float("nan")),
                     dict(shape(), text="\ud800"), dict(shape(), font=100), dict(shape(), text="a"*2001),
                     dict(shape(), fill="url(file)"), dict(shape(), group=["a"]), dict(shape(), id=""),
                     shape(kind="icon", icon="missing"), shape(kind="ink", points=[[0, -1], [1, 2]]),
                     shape(kind="edge", start="lost", end="b", route="elbow", arrow="none")):
            with self.assertRaises(Invalid):
                validate(dict(self.doc, items=[item]))
        with self.assertRaises(Invalid):
            validate(dict(self.doc, items=[shape(), shape()]))

    def test_size_boundary_and_limits(self):
        raw = json.dumps(self.doc).encode().ljust(MAX_BYTES)
        self.assertEqual(self.post("import/", raw).status_code, 200)
        self.assertEqual(self.post("import/confirm/", raw+b" ").status_code, 413)
        items = [shape(str(i)) for i in range(1000)]
        self.assertEqual(self.post("create/", dict(self.doc, items=items)).status_code, 201)
        for bad in (items+[shape("extra")], [shape(kind="ink", points=[[0,0]]*20001)],
                    [dict(shape(str(i)), text="字"*2000) for i in range(26)]):
            with self.assertRaises(Invalid):
                validate(dict(self.doc, items=bad))

    def test_capacity_prevents_restore_and_creation(self):
        trash = archive_and_delete(create_diagram(self.owner, self.doc), self.owner)
        Diagram.objects.bulk_create([Diagram(user=self.owner, title=self.doc["title"], document=self.doc)
                                     for _ in range(100)])
        self.assertEqual(self.post("import/confirm/", self.doc).status_code, 400)
        self.assertEqual(self.post("create/", self.doc).status_code, 400)
        with self.assertRaises(RestoreError):
            restore_deleted_item(trash, self.owner)
        self.assertEqual(DeletedItem.objects.count(), 1)

    def test_text_escaped_in_script_and_list(self):
        marker = "</script><example>"
        self.doc["items"][0]["text"] = marker
        url = self.post("create/", dict(self.doc, title=marker)).json()["url"]
        for page in (self.base, url):
            self.assertNotContains(self.client.get(page), marker)

    def test_full_size_export_can_be_reopened_and_saved(self):
        # 空白の水増しをせず、座標・要素・文字だけでちょうど1 MiBにする。
        points = [[0.1234567890123456, 0.2345678901234567]] * 20000
        items = [shape("ink", "ink", points=points)]
        doc = dict(self.doc, items=items)

        def encode():
            return json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode()

        remaining = MAX_BYTES - len(encode())
        while remaining > 50000:
            entry = dict(shape(str(len(items))), text="")
            items.append(entry)
            remaining -= 1 + len(json.dumps(entry, ensure_ascii=False, separators=(",", ":")).encode())
        self.assertLessEqual(len(items), 1000)
        for item in items[1:]:
            item["text"] = "a" * min(2000, remaining)
            remaining -= len(item["text"])
            if not remaining:
                break
        raw = encode()
        self.assertEqual(len(raw), MAX_BYTES)
        self.assertEqual(self.post("import/", raw).json()["preview"], doc)
        path = self.post("import/confirm/", raw).json()["url"][len(self.base):]
        self.assertEqual(self.post(path+"save/", raw).status_code, 200)
        self.assertEqual(Diagram.objects.get().document, doc)

    def test_invalid_restore_keeps_history(self):
        trash = archive_and_delete(create_diagram(self.owner, self.doc), self.owner)
        trash.payload["object"]["fields"]["document"]["version"] = 0
        trash.save(update_fields=["payload"])
        with self.assertRaises(RestoreError):
            restore_deleted_item(trash, self.owner)
        self.assertFalse(Diagram.objects.exists())
        self.assertEqual(DeletedItem.objects.count(), 1)

    def test_wrong_content_or_missing_revision_cannot_modify(self):
        owner = {"HTTP_X_WORKSPACE_USER": str(self.owner.pk)}
        path = self.post("create/", self.doc).json()["url"]
        self.assertEqual(self.client.post(path+"save/", self.doc, content_type="application/json", **owner).status_code, 409)
        self.assertEqual(self.client.post(self.base+"import/", {"doc": "{}"}, **owner).status_code, 400)
        self.assertEqual(self.client.post(self.base+"import/", self.doc, content_type="application/json",
                                          HTTP_CONTENT_ENCODING="gzip", **owner).status_code, 400)
        self.assertEqual(Diagram.objects.get().revision, 1)
