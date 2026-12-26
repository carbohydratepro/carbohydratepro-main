"""Workspace v1 の入力境界。通常保存・ファイル取込・複製・復元で共用する。"""
import json
import math
import re
from typing import Any

MAX_BYTES = 1024 * 1024
MAX_DIAGRAMS = 100
KINDS = frozenset("rect round ellipse diamond triangle cylinder note frame bubble text icon line ink edge".split())
ICONS = frozenset((
    "user device server storage network database cloud "
    "ec2 lightsail lambda s3 rds dynamodb vpc alb route53 cloudfront apigateway sqs"
).split())
BASE = frozenset("id kind x y w h angle text font bold align stroke fill color weight dashed alpha locked group".split())
EXTRA = {
    "icon": {"icon"}, "ink": {"points"}, "line": {"points", "arrow"},
    "edge": {"start", "end", "route", "arrow"},
}
IDENT = re.compile(r"[A-Za-z0-9_-]{1,48}")
COLOR = re.compile(r"#[a-fA-F0-9]{6}")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\ud800-\udfff]")


class Invalid(ValueError):
    pass


def require(condition: bool) -> None:
    if not condition:
        raise Invalid("図の形式または入力値を確認してください。")


def unique(pairs: list[tuple[str, Any]]) -> dict:
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def decode(raw: bytes) -> dict:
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
        require(isinstance(result, dict))
        return result
    except (ValueError, RecursionError, OverflowError) as exc:
        raise Invalid("対応するUTF-8のWorkspaceファイルを指定してください。") from exc


def number(n: Any, low: float, high: float) -> bool:
    return type(n) in (int, float) and low <= n <= high and math.isfinite(n)


def identifier(value: Any) -> bool:
    return isinstance(value, str) and IDENT.fullmatch(value) is not None


def check_title(title: Any) -> None:
    require(isinstance(title, str) and 0 < len(title) <= 100 and bool(title.strip()))
    require(not CONTROL.search(title) and "\n" not in title and "\t" not in title)


def validate(doc: Any) -> None:
    require(isinstance(doc, dict) and set(doc) == {"format", "version", "title", "grid", "snap", "items"})
    require(doc["format"] == "workspace" and type(doc["version"]) is int and doc["version"] == 1)
    check_title(doc["title"])
    require(type(doc["grid"]) is bool and type(doc["snap"]) is bool)
    items = doc["items"]
    require(isinstance(items, list) and len(items) <= 1000)
    ids: set[str] = set()
    targets: set[str] = set()
    groups: dict[str, bool] = {}
    points = chars = 0
    for item in items:
        require(isinstance(item, dict))
        kind = item.get("kind")
        require(isinstance(kind, str) and kind in KINDS and set(item) == BASE | EXTRA.get(kind, set()))
        require(identifier(item["id"]) and item["id"] not in ids)
        ids.add(item["id"])
        if kind not in ("edge", "ink", "line"):
            targets.add(item["id"])
        for pos, size in (("x", "w"), ("y", "h")):
            require(number(item[pos], -100000, 100000) and number(item[size], 1, 200000))
            require(item[pos] + item[size] <= 100000)
        require(number(item["angle"], -360, 360) and number(item["alpha"], 0.05, 1))
        require(number(item["weight"], 1, 16) and number(item["font"], 8, 96))
        require(item["align"] in ("left", "center", "right"))
        require(all(type(item[k]) is bool for k in ("bold", "dashed", "locked")))
        for k in ("stroke", "fill", "color"):
            require(isinstance(item[k], str) and (COLOR.fullmatch(item[k]) is not None or
                    (k == "fill" and item[k] == "none")))
        text = item["text"]
        require(isinstance(text, str) and len(text) <= 2000 and not CONTROL.search(text))
        chars += len(text)
        group = item["group"]
        if group is not None:
            require(identifier(group) and groups.setdefault(group, item["locked"]) == item["locked"])
        if kind == "icon":
            require(isinstance(item["icon"], str) and item["icon"] in ICONS)
        if kind in ("line", "edge"):
            require(item["arrow"] in ("none", "end", "both"))
        if kind == "edge":
            require(item["group"] is None and item["route"] in ("straight", "elbow"))
            require(identifier(item["start"]) and identifier(item["end"]) and item["start"] != item["end"])
        if kind in ("line", "ink"):
            path = item["points"]
            require(isinstance(path, list) and len(path) >= 2)
            if kind == "line":
                require(len(path) == 2)
            points += len(path)
            for point in path:
                require(isinstance(point, list) and len(point) == 2 and all(number(v, 0, 1) for v in point))
    if len(items) + len(groups) > 1000:
        raise Invalid("グループを含めて1,000要素までです。")
    if chars > 50000:
        raise Invalid("図の合計文字数は50,000文字までです。")
    if points > 20000:
        raise Invalid("線の座標点は合計20,000点までです。")
    for item in items:
        if item["kind"] == "edge":
            require(item["start"] in targets and item["end"] in targets)
    require(len(json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()) <= MAX_BYTES)
