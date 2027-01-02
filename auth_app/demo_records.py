"""デモ画面で使用する表示用データの型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import ClassVar, TypedDict

# ---------------------------------------------------------------------------
# 汎用フェイクオブジェクトクラス
# ---------------------------------------------------------------------------


@dataclass(eq=False)
class DemoPayment:
    """取引と定期支払いで共通の金額・用途・支払い方法。"""

    _TRANS_TYPE: ClassVar[dict[str, str]] = {
        "income": "収入",
        "expense": "支出",
        "no_change": "変動なし",
    }

    id: int
    purpose: str
    amount: int
    transaction_type: str
    category: str
    payment_method: str

    def get_transaction_type_display(self) -> str:
        """取引種別の表示名を返す。"""
        return self._TRANS_TYPE.get(self.transaction_type, self.transaction_type)


@dataclass(eq=False)
class FakeTransaction(DemoPayment):
    """家計簿の取引のデモ表示用データ。"""

    _MAJOR_CAT: ClassVar[dict[str, str]] = {
        "variable": "変動費",
        "fixed": "固定費",
        "special": "特別費",
    }
    date: date
    major_category: str
    purpose_description: str | None = None
    payment_method_id: int = 0
    category_id: int = 0

    def get_major_category_display(self) -> str:
        """大分類の表示名を返す。"""
        return self._MAJOR_CAT.get(self.major_category, self.major_category)


@dataclass(eq=False)
class FakeLabel:
    """予定ラベルのデモ表示用データ。"""

    color: str
    id: int = 0
    name: str = ""


@dataclass(eq=False)
class FakeTask:
    """予定のデモ表示用データ。"""

    id: int
    title: str
    label: FakeLabel | None = None


class DemoCalendarDay(TypedDict):
    """月表示で前後の月を含む各日の予定と表示状態。"""

    day: int
    month: int
    year: int
    tasks: list[FakeTask]
    task_count: int
    is_current_month: bool
    is_today: bool


@dataclass(eq=False)
class FakeHomeTask:
    """ホームの予定のデモ表示用データ。"""

    id: int
    title: str
    start_date: datetime | None
    all_day: bool = False
    status: str = "not_started"


@dataclass(eq=False)
class FakeMemoType:
    """メモの種類のデモ表示用データ。"""

    id: int
    name: str
    color: str
    user: object = None


@dataclass(frozen=True)
class DemoFolder:
    """メモデモの親子関係を表すフォルダー。"""

    pk: int
    name: str
    parent_id: int | None


@dataclass(eq=False)
class FakeMemo:
    """メモのデモ表示用データ。"""

    id: int
    title: str
    content: str
    updated_date: datetime
    is_favorite: bool
    memo_type: FakeMemoType
    folder: DemoFolder | None = None


@dataclass(eq=False)
class FakeShoppingItem:
    """買いもののデモ表示用データ。"""

    _STATUSES: ClassVar[dict[str, str]] = {"insufficient": "不足", "available": "あり"}

    id: int
    title: str
    price: int | None = None
    memo: str | None = None
    is_checked: bool = False
    remaining_count: int = 0
    status: str = "available"

    def get_status_display(self) -> str:
        """買い物の状態を表示名に変える。"""
        return self._STATUSES.get(self.status, self.status)


@dataclass(eq=False)
class FakeCategory:
    """家計簿のカテゴリのデモ表示用データ。"""

    id: int
    name: str
    chart_color: str = "#4ECDC4"

    @property
    def effective_chart_color(self) -> str:
        """デモでは各カテゴリにグラフ用の色が設定されている。"""
        return self.chart_color


@dataclass(eq=False)
class FakePaymentMethod:
    """支払方法のデモ表示用データ。"""

    id: int
    name: str


@dataclass(eq=False)
class FakeRecurringPayment(DemoPayment):
    """定期支払いのデモ表示用データ。"""

    _FREQ_DISPLAY: ClassVar[dict[str, str]] = {
        "daily": "毎日",
        "weekly": "毎週",
        "monthly": "毎月",
        "yearly": "毎年",
    }
    frequency: str
    days_of_week: list[int] = field(default_factory=list[int])
    days_of_month: list[int] = field(default_factory=list[int])
    month_of_year: int | None = None
    is_active: bool = True
    last_executed: date | None = None

    def get_frequency_display(self) -> str:
        """実行頻度の表示名を返す。"""
        return self._FREQ_DISPLAY.get(self.frequency, self.frequency)


@dataclass(eq=False)
class DemoHabit:
    """習慣の記録と管理画面に共通する表示項目。"""

    id: int
    title: str
    frequency: str
    color: str


@dataclass(eq=False)
class FakeHabitItem(DemoHabit):
    """当日の達成状況と記録した係数。"""

    completed: bool
    default_coefficient: int
    used_coefficient: int
    is_positive: bool


@dataclass(eq=False)
class FakeHabitManageItem(DemoHabit):
    """習慣管理一覧ページ（habit/list.html）用フェイク。
    frequency は機械値（'daily' 等）で保持し、get_frequency_display() で表示文字を返す。"""

    _FREQ_DISPLAY: ClassVar[dict[str, str]] = {"daily": "毎日", "weekly": "毎週", "monthly": "毎月"}

    is_positive: bool
    coefficient: int = 1
    weekly_goal: int = 0
    monthly_goal: int = 0

    def get_frequency_display(self) -> str:
        """習慣の頻度の表示名を返す。"""
        return self._FREQ_DISPLAY.get(self.frequency, self.frequency)


@dataclass(eq=False)
class FakeWeekHabitRow:
    """習慣の週別集計のデモ表示用データ。"""

    id: int
    title: str
    color: str
    days: list[bool]
    done_count: int
    weekly_goal: int
    goal_met: bool


@dataclass(eq=False)
class FakeWeekHeaderDay:
    """曜日の見出しのデモ表示用データ。"""

    date: str
    display: str
