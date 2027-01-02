"""テストで作成したファイルの後片付けを共通化する。"""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


@contextmanager
def temporary_storage() -> Generator[Path]:
    """テストごとに独立した保存先を用意し、例外発生時にも削除する。"""
    with TemporaryDirectory(prefix="carbohydrate-test-") as folder:
        yield Path(folder)
