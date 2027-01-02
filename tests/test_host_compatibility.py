"""コンテナ外の運用ツールがホスト側の Python で構文解析できることを確認する。"""

import ast
from pathlib import Path
from unittest import TestCase


class HostSyntaxTests(TestCase):
    """サーバーのシステム Python とアプリの Python の差を検出する。"""

    def test_host_tools_parse_with_python_39_grammar(self) -> None:
        """運用スクリプトに Python 3.14 専用構文を混入させない。"""
        scripts = Path(__file__).resolve().parents[1] / "scripts"
        for name in (
            "collect-host-security.py",
            "prepare-origin-security.py",
            "sync-origin-ranges.py",
            "db_backup/backup.py",
            "db_backup/policies.py",
        ):
            with self.subTest(script=name):
                ast.parse(
                    (scripts / name).read_text(encoding="utf-8"),
                    filename=name,
                    feature_version=(3, 9),
                )
