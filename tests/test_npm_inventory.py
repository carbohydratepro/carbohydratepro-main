"""ソフトウェア部品表で同じ名前の依存先を混同しないことを確認する。"""

from unittest import TestCase

from scripts.npm_inventory import component_ref, package_name, resolve_ref


class LockfileTests(TestCase):
    """npm の入れ子とトップレベルにある依存先の解決を検証する。"""

    def test_nearest_version_and_parent_fallback(self) -> None:
        """別の依存元が使用している同名のパッケージを取り違えない。"""
        installed = {
            "node_modules/fsevents": "2.3.2",
            "node_modules/pyright/node_modules/fsevents": "2.3.3",
        }
        parent = "node_modules/pyright"
        self.assertEqual(resolve_ref(installed, parent, "fsevents"), "2.3.3")
        self.assertEqual(
            resolve_ref(installed, parent + "/node_modules/@scope/tool", "fsevents"), "2.3.3"
        )
        self.assertEqual(resolve_ref(installed, "node_modules/playwright", "fsevents"), "2.3.2")
        self.assertIsNone(resolve_ref(installed, parent, "missing"))

    def test_scopes_and_duplicate_versions(self) -> None:
        """スコープを維持し、同じ版が複数あっても参照先を区別する。"""
        path = "node_modules/@tools/cli/node_modules/@tools/lib"
        self.assertEqual(package_name(path), "@tools/lib")
        ref = "pkg:npm/%40tools/lib@1.0.0"
        self.assertEqual(component_ref(path, ref, set()), ref)
        self.assertNotEqual(component_ref(path, ref, {ref}), ref)
        for invalid in (
            "workspace/module",
            "node_modules/../lib",
            "node_modules/dep/node_modules/",
        ):
            with self.assertRaises(ValueError):
                package_name(invalid)
