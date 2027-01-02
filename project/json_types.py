"""JSONから受け取った値の形を確認し、要素の検証は各機能で行う。"""

from typing import TypeGuard, cast


def is_json_object(value: object) -> TypeGuard[dict[str, object]]:
    """キーがすべて文字列の辞書を判定する。"""
    return isinstance(value, dict) and all(
        isinstance(key, str) for key in cast(dict[object, object], value)
    )


def is_json_array(value: object) -> TypeGuard[list[object]]:
    """文字列や辞書を配列として扱わない。"""
    return isinstance(value, list)
