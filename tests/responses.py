"""Django テストクライアントのうち JSON 操作で参照する応答。"""

from typing import Protocol, TypedDict


class SavedTemplate(TypedDict):
    """定型入力に含まれる識別子と保存値。"""

    id: str
    pinned: bool
    values: dict[str, str]


class LifeResult(TypedDict):
    """生活管理の各操作についてテストで確認する応答項目。"""

    added: int
    replayed: bool
    results: list[dict[str, str]]
    more: list[str]
    token: str
    expired: bool
    categories: list[list[int | str]]
    templates: list[SavedTemplate]


class DrawingResult(TypedDict):
    """図の作成、プレビュー、保存時の応答項目。"""

    url: str
    preview: dict[str, object]
    revision: int


class ClientResponse[Result](Protocol):
    """テストクライアントの応答から必要なデータを読む。"""

    @property
    def status_code(self) -> int:
        """HTTP ステータスを返す。"""
        ...

    def __getitem__(self, key: str, /) -> str:
        """応答のヘッダーを取得する。"""
        ...

    def json(self) -> Result:
        """操作ごとに返される JSON を読み取る。"""
        ...
