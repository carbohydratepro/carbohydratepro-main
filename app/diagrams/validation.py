"""Workspace v1 の入力境界。通常保存・ファイル取込・複製・復元で共用する。"""

import json
import math
import re
from typing import TypeGuard

from project.json_types import is_json_array, is_json_object

MAX_BYTES = 1024 * 1024
MAX_DIAGRAMS = 100
KINDS = frozenset(
    "rect round ellipse diamond triangle cylinder note frame bubble text icon line ink edge".split()
)
ICONS = frozenset(
    (
        "user device server storage network database cloud "
        "ec2 lightsail lambda s3 rds dynamodb vpc alb route53 cloudfront apigateway sqs"
    ).split()
)
BASE = frozenset(
    (
        "id kind x y w h angle text font bold align stroke "
        "fill color weight dashed alpha locked group"
    ).split()
)
EXTRA = {
    "icon": {"icon"},
    "ink": {"points"},
    "line": {"points", "arrow"},
    "edge": {"start", "end", "route", "arrow"},
}
IDENT = re.compile(r"[A-Za-z0-9_-]{1,48}")
COLOR = re.compile(r"#[a-fA-F0-9]{6}")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\ud800-\udfff]")


class Invalid(ValueError):
    """Workspaceで扱えないデータの検証エラー。"""


def require(condition: bool) -> None:
    """図面の制約を満たさない場合は検証を中断する。"""
    if not condition:
        raise Invalid("図の形式または入力値を確認してください。")


def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """同じキーが重複するオブジェクトを拒否する。"""
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def decode(raw: bytes) -> dict[str, object]:
    """入力サイズを確認しJSONの内容を読み取る。"""
    require(0 < len(raw) <= MAX_BYTES)
    try:
        text = raw.decode("utf-8")
        # 大き過ぎる配列や深い入れ子は、オブジェクト化する前に打ち切る。
        depth = tokens = 0
        quoted = escape = False
        for char in text:
            if escape:
                escape = False
            elif quoted and char == "\\":
                escape = True
            elif char == '"':
                quoted = not quoted
            elif not quoted:
                if char in "[{":
                    depth += 1
                    require(depth <= 12)
                elif char in "]}":
                    depth -= 1
                if char in "[{,:":
                    tokens += 1
                    require(tokens <= 180000)
        result = json.loads(text, object_pairs_hook=unique)
        return diagram_object(result)
    except (ValueError, RecursionError, OverflowError) as exc:
        raise Invalid("対応するUTF-8のWorkspaceファイルを指定してください。") from exc


def number(n: object, low: float, high: float) -> TypeGuard[int | float]:
    """真偽値と範囲外の座標を除外する。"""
    return (
        isinstance(n, (int, float))
        and type(n) in (int, float)
        and low <= n <= high
        and math.isfinite(n)
    )


def identifier(value: object) -> TypeGuard[str]:
    """図形の参照に使用できる識別子を判定する。"""
    return isinstance(value, str) and IDENT.fullmatch(value) is not None


def check_title(title: object) -> None:
    """タイトルの長さと使用できる文字を確認する。"""
    if not isinstance(title, str):
        raise Invalid("タイトルを文字列で指定してください。")
    require(0 < len(title) <= 100 and bool(title.strip()))
    require(not CONTROL.search(title) and "\n" not in title and "\t" not in title)


def diagram_object(value: object) -> dict[str, object]:
    """辞書以外の JSON 値を、キー参照の前に拒否する。"""
    if not is_json_object(value):
        raise Invalid("図の形式を確認してください。")
    return value


def array(value: object) -> list[object]:
    """座標・図形・差分に利用する JSON 配列を確認する。"""
    if not is_json_array(value):
        raise Invalid("配列を指定してください。")
    return value


def _id(value: object) -> str:
    if not identifier(value):
        raise Invalid("図形の識別子を確認してください。")
    return value


def _geometry(item: dict[str, object]) -> None:
    for pos, size in (("x", "w"), ("y", "h")):
        start, length = item[pos], item[size]
        if not number(start, -100000, 100000) or not number(length, 1, 200000):
            raise Invalid("図形の位置とサイズを確認してください。")
        require(start + length <= 100000)
    require(number(item["angle"], -360, 360) and number(item["alpha"], 0.05, 1))
    require(number(item["weight"], 1, 16) and number(item["font"], 8, 96))


def _appearance(item: dict[str, object]) -> int:
    require(item["align"] in ("left", "center", "right"))
    require(all(isinstance(item[key], bool) for key in ("bold", "dashed", "locked")))
    for key in ("stroke", "fill", "color"):
        color = item[key]
        require(
            isinstance(color, str)
            and (COLOR.fullmatch(color) is not None or (key == "fill" and color == "none"))
        )
    text = item["text"]
    if not isinstance(text, str) or len(text) > 2000 or CONTROL.search(text):
        raise Invalid("図形内の文字を確認してください。")
    return len(text)


def _check_path(kind: str, item: dict[str, object]) -> int:
    if kind in ("line", "edge"):
        require(item["arrow"] in ("none", "end", "both"))
    if kind not in ("line", "ink"):
        return 0
    path = array(item["points"])
    require(2 <= len(path) <= 20000)
    if kind == "line":
        require(len(path) == 2)
    for value in path:
        point = array(value)
        require(len(point) == 2 and all(number(v, 0, 1) for v in point))
    return len(path)


def _check_item(item: dict[str, object]) -> str:
    kind = item.get("kind")
    if not isinstance(kind, str) or kind not in KINDS:
        raise Invalid("図形の種類を確認してください。")
    require(frozenset(item) == BASE | EXTRA.get(kind, set()))
    if kind == "icon":
        icon = item["icon"]
        require(isinstance(icon, str) and icon in ICONS)
    return kind


def _check_items(items: list[object]) -> None:
    """全要素を確認した後に接続先を照合し、後続の図形への接続も許可する。"""
    require(len(items) <= 1000)
    ids: set[str] = set()
    targets: set[str] = set()
    ends: set[str] = set()
    groups: dict[str, bool] = {}
    points = chars = 0
    for value in items:
        item = diagram_object(value)
        kind = _check_item(item)
        key = _id(item["id"])
        require(key not in ids)
        ids.add(key)
        if kind not in ("edge", "ink", "line"):
            targets.add(key)
        _geometry(item)
        chars += _appearance(item)
        points += _check_path(kind, item)
        group = item["group"]
        if group is not None:
            locked = item["locked"] is True
            require(groups.setdefault(_id(group), locked) == locked)
        if kind == "edge":
            require(group is None and item["route"] in ("straight", "elbow"))
            start, end = _id(item["start"]), _id(item["end"])
            require(start != end)
            ends.update((start, end))
    if len(items) + len(groups) > 1000:
        raise Invalid("グループを含めて1,000要素までです。")
    if chars > 50000:
        raise Invalid("図の合計文字数は50,000文字までです。")
    if points > 20000:
        raise Invalid("線の座標点は合計20,000点までです。")
    require(ends <= targets)


def validate(doc: object) -> None:
    """保存・取込・復元に共通の形式と上限を検証する。"""
    data = diagram_object(doc)
    require(set(data) == {"format", "version", "title", "grid", "snap", "items"})
    require(
        data["format"] == "workspace"
        and isinstance(data["version"], int)
        and not isinstance(data["version"], bool)
        and data["version"] == 1
    )
    check_title(data["title"])
    require(isinstance(data["grid"], bool) and isinstance(data["snap"], bool))
    _check_items(array(data["items"]))
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    require(len(encoded.encode()) <= MAX_BYTES)
