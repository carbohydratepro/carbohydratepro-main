"""生活管理アプリの公開モジュール。"""

from collections.abc import Callable, Sequence
from importlib import import_module


def view_exports(package: str, public: Sequence[str]) -> Callable[[str], object]:
    """従来の公開名を維持しつつ、モデル登録時には画面を読み込まない。"""

    def resolve(name: str) -> object:
        if name not in public:
            raise AttributeError(f"{package} has no attribute {name}")
        return getattr(import_module(".views", package), name)

    return resolve
