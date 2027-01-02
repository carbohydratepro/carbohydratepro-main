"""配信対象のアイコンと、画面から参照する名前の整合性。"""

import re
from pathlib import Path
from unittest import TestCase


class LocalIconTests(TestCase):
    """外部からフォントを取得せずにアイコンを表示できることを確認する。"""

    def test_templates_and_scripts_have_local_icon_definitions(self) -> None:
        """配信用の書き出し忘れがあればアイコン名を報告する。"""
        root = Path(__file__).resolve().parents[1]
        css = (root / "static/app/vendor/icons.css").read_text(encoding="utf-8")
        available = set(re.findall(r"\.fa-([a-z0-9-]+):before", css))
        names: set[str] = set()
        for folder in ("app/templates", "auth_app/templates", "templates", "src/ts"):
            for source in (root / folder).rglob("*"):
                if source.suffix in (".html", ".ts"):
                    names.update(
                        re.findall(r"\bfa-([a-z0-9-]+)", source.read_text(encoding="utf-8"))
                    )
        self.assertTrue(names)
        self.assertEqual(
            names - {"lg", "2x"} - available,
            set(),
            "scripts/build_icons.py で配信用ファイルを更新してください",
        )
