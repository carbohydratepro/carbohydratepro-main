"""package-lock.json 上のインストール位置を使った npm 依存関係の照合。"""

from __future__ import annotations

import re
from collections.abc import Mapping
from urllib.parse import quote


def package_name(path: str) -> str:
    """スコープ付きの名前を保ち、node_modules 以外の相対パスを拒否する。"""
    if not path.startswith("node_modules/"):
        raise ValueError(f"Unsupported lockfile path: {path}")
    parts = path.removeprefix("node_modules/").split("/node_modules/")
    if not all(
        re.fullmatch(r"(?:@[A-Za-z0-9_.-]+/)?[A-Za-z0-9_-][A-Za-z0-9_.-]*", part) for part in parts
    ):
        raise ValueError(f"Unsupported lockfile path: {path}")
    return parts[-1]


def resolve_ref(installed: Mapping[str, str], parent: str, child: str) -> str | None:
    """親の直下から上位を順にたどり、最も近い依存先を返す。"""
    current = parent
    while current:
        nested = installed.get(f"{current}/node_modules/{child}")
        if nested is not None:
            return nested
        current = current.rpartition("/node_modules/")[0]
    return installed.get(f"node_modules/{child}")


def component_ref(path: str, purl: str, used: set[str]) -> str:
    """同一バージョンでも別の位置にある部品には個別の識別子を付ける。"""
    if purl not in used:
        return purl
    return f"{purl}#{quote(path, safe='')}"
