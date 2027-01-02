"""Django の設定に使用する環境変数と、環境間で継承する値。"""

from __future__ import annotations

import builtins
from types import ModuleType
from typing import Protocol, cast

import environ


class Environment(Protocol):
    """このアプリで使用する django-environ の読み込み方法。"""

    def __call__(self, name: str, /, *, default: str = ...) -> str:
        """未指定時は必須項目として取得する。"""
        ...

    def read_env(self, path: str, /) -> None:
        """環境変数に未設定の値をファイルから補う。"""
        ...

    def bool(self, name: str, /, *, default: builtins.bool) -> builtins.bool:
        """真偽値で取得する。"""
        ...

    def int(self, name: str, /, *, default: builtins.int) -> builtins.int:
        """整数で取得する。"""
        ...

    def list(self, name: str, /, *, default: builtins.list[str] = ...) -> builtins.list[str]:
        """文字列の一覧を取得する。"""
        ...


env = cast(Environment, environ.Env())


def settings_from(source: ModuleType) -> dict[str, object]:
    """Django が設定として読む大文字の名前だけを引き継ぐ。"""
    return {key: value for key, value in vars(source).items() if key.isupper()}
