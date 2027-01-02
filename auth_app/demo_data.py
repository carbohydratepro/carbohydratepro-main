"""機能ごとのデモ画面で使用する表示データ。"""

from __future__ import annotations

import calendar as cal_module
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import TypedDict

from django import forms
from django.core.paginator import Page, Paginator
from django.utils.timezone import get_current_timezone

from app.expenses.summary import monthly_balance

from .demo_expenses import get_expenses_context, get_recurring_payments_context
from .demo_records import (
    DemoCalendarDay,
    FakeCategory,
    FakeHabitItem,
    FakeHabitManageItem,
    FakeHomeTask,
    FakeLabel,
    FakeMemo,
    FakeMemoType,
    FakePaymentMethod,
    FakeShoppingItem,
    FakeTask,
    FakeWeekHabitRow,
    FakeWeekHeaderDay,
)

__all__ = [
    "get_budget_context",
    "get_demo_board_sets_json",
    "get_demo_board_tasks_json",
    "get_demo_day_tasks_json",
    "get_demo_habit_status_json",
    "get_demo_heatmap_json",
    "get_expenses_context",
    "get_expenses_settings_context",
    "get_habit_list_context",
    "get_habits_context",
    "get_home_context",
    "get_memo_settings_context",
    "get_memos_context",
    "get_recurring_payments_context",
    "get_shopping_context",
    "get_task_settings_context",
    "get_tasks_context",
]

# ---------------------------------------------------------------------------
# タスク管理デモデータ
# ---------------------------------------------------------------------------

# カレンダー・日別タスク共通ラベル定義
_LW = FakeLabel("#e83e8c", 1, "仕事")
_LH = FakeLabel("#20c997", 2, "健康")
_LS = FakeLabel("#fd7e14", 3, "勉強")
_LP = FakeLabel("#6f42c1", 4, "プライベート")

# day/<date>/ API で使うデモタスクマップ（キー: YYYY-MM-DD）
_DEMO_DAY_TASKS: dict[str, list[dict[str, object]]] = {
    "2026-03-03": [
        {
            "id": 1,
            "title": "月次報告書作成",
            "status": "done",
            "priority": "high",
            "label": {"color": _LW.color, "name": _LW.name},
            "due_date": "2026-03-03",
            "description": None,
            "priority_display": "高",
            "status_display": "完了",
        }
    ],
    "2026-03-05": [
        {
            "id": 2,
            "title": "歯医者",
            "status": "done",
            "priority": "medium",
            "label": {"color": _LP.color, "name": _LP.name},
            "due_date": "2026-03-05",
            "description": None,
            "priority_display": "中",
            "status_display": "完了",
        }
    ],
    "2026-03-09": [
        {
            "id": 3,
            "title": "チームミーティング",
            "status": "done",
            "priority": "high",
            "label": {"color": _LW.color, "name": _LW.name},
            "due_date": "2026-03-09",
            "description": None,
            "priority_display": "高",
            "status_display": "完了",
        },
        {
            "id": 4,
            "title": "読書",
            "status": "done",
            "priority": "low",
            "label": {"color": _LS.color, "name": _LS.name},
            "due_date": "2026-03-09",
            "description": None,
            "priority_display": "低",
            "status_display": "完了",
        },
    ],
    "2026-03-10": [
        {
            "id": 5,
            "title": "ジム",
            "status": "done",
            "priority": "medium",
            "label": {"color": _LH.color, "name": _LH.name},
            "due_date": "2026-03-10",
            "description": None,
            "priority_display": "中",
            "status_display": "完了",
        }
    ],
    "2026-03-12": [
        {
            "id": 6,
            "title": "企画書提出",
            "status": "done",
            "priority": "high",
            "label": {"color": _LW.color, "name": _LW.name},
            "due_date": "2026-03-12",
            "description": None,
            "priority_display": "高",
            "status_display": "完了",
        }
    ],
    "2026-03-15": [
        {
            "id": 7,
            "title": "散歩",
            "status": "done",
            "priority": "low",
            "label": {"color": _LH.color, "name": _LH.name},
            "due_date": "2026-03-15",
            "description": None,
            "priority_display": "低",
            "status_display": "完了",
        },
        {
            "id": 8,
            "title": "Python学習",
            "status": "done",
            "priority": "medium",
            "label": {"color": _LS.color, "name": _LS.name},
            "due_date": "2026-03-15",
            "description": None,
            "priority_display": "中",
            "status_display": "完了",
        },
    ],
    "2026-03-17": [
        {
            "id": 9,
            "title": "友人と食事",
            "status": "done",
            "priority": "medium",
            "label": {"color": _LP.color, "name": _LP.name},
            "due_date": "2026-03-17",
            "description": None,
            "priority_display": "中",
            "status_display": "完了",
        }
    ],
    "2026-03-19": [
        {
            "id": 10,
            "title": "コードレビュー",
            "status": "done",
            "priority": "high",
            "label": {"color": _LW.color, "name": _LW.name},
            "due_date": "2026-03-19",
            "description": None,
            "priority_display": "高",
            "status_display": "完了",
        }
    ],
    "2026-03-20": [
        {
            "id": 11,
            "title": "ジム",
            "status": "done",
            "priority": "medium",
            "label": {"color": _LH.color, "name": _LH.name},
            "due_date": "2026-03-20",
            "description": None,
            "priority_display": "中",
            "status_display": "完了",
        }
    ],
    "2026-03-23": [
        {
            "id": 12,
            "title": "週次振り返り",
            "status": "done",
            "priority": "medium",
            "label": {"color": _LW.color, "name": _LW.name},
            "due_date": "2026-03-23",
            "description": None,
            "priority_display": "中",
            "status_display": "完了",
        },
        {
            "id": 13,
            "title": "読書",
            "status": "done",
            "priority": "low",
            "label": {"color": _LS.color, "name": _LS.name},
            "due_date": "2026-03-23",
            "description": None,
            "priority_display": "低",
            "status_display": "完了",
        },
    ],
    "2026-03-24": [
        {
            "id": 14,
            "title": "オンライン勉強会",
            "status": "done",
            "priority": "medium",
            "label": {"color": _LS.color, "name": _LS.name},
            "due_date": "2026-03-24",
            "description": None,
            "priority_display": "中",
            "status_display": "完了",
        }
    ],
    "2026-03-26": [
        {
            "id": 15,
            "title": "チームランチ",
            "status": "done",
            "priority": "low",
            "label": {"color": _LW.color, "name": _LW.name},
            "due_date": "2026-03-26",
            "description": None,
            "priority_display": "低",
            "status_display": "完了",
        }
    ],
    "2026-03-27": [
        {
            "id": 16,
            "title": "週次レポート作成",
            "status": "in_progress",
            "priority": "high",
            "label": {"color": _LW.color, "name": _LW.name},
            "due_date": "2026-03-27",
            "description": "今週の進捗をまとめる",
            "priority_display": "高",
            "status_display": "進行中",
        },
        {
            "id": 17,
            "title": "歯医者の予約確認",
            "status": "todo",
            "priority": "medium",
            "label": None,
            "due_date": "2026-03-27",
            "description": None,
            "priority_display": "中",
            "status_display": "未了",
        },
        {
            "id": 18,
            "title": "メール返信",
            "status": "todo",
            "priority": "low",
            "label": None,
            "due_date": "2026-03-27",
            "description": None,
            "priority_display": "低",
            "status_display": "未了",
        },
    ],
    "2026-03-28": [
        {
            "id": 19,
            "title": "企画書最終確認",
            "status": "todo",
            "priority": "high",
            "label": {"color": _LW.color, "name": _LW.name},
            "due_date": "2026-03-28",
            "description": None,
            "priority_display": "高",
            "status_display": "未了",
        }
    ],
    "2026-03-30": [
        {
            "id": 20,
            "title": "ジム",
            "status": "todo",
            "priority": "low",
            "label": {"color": _LH.color, "name": _LH.name},
            "due_date": "2026-03-30",
            "description": None,
            "priority_display": "低",
            "status_display": "未了",
        }
    ],
}


def get_demo_day_tasks_json() -> str:
    """デモの指定日に表示する予定を返す。"""
    return json.dumps(_DEMO_DAY_TASKS)


def get_tasks_context() -> dict[str, object]:
    """予定の例を月間カレンダーに割り当てる。"""
    year, month = 2026, 3
    today = date(2026, 3, 27)

    fake_tasks: dict[int, list[FakeTask]] = {
        3: [FakeTask(1, "月次報告書作成", _LW)],
        5: [FakeTask(2, "歯医者", _LP)],
        9: [FakeTask(3, "チームミーティング", _LW), FakeTask(4, "読書", _LS)],
        10: [FakeTask(5, "ジム", _LH)],
        12: [FakeTask(6, "企画書提出", _LW)],
        15: [FakeTask(7, "散歩", _LH), FakeTask(8, "Python学習", _LS)],
        17: [FakeTask(9, "友人と食事", _LP)],
        19: [FakeTask(10, "コードレビュー", _LW)],
        20: [FakeTask(11, "ジム", _LH)],
        23: [FakeTask(12, "週次振り返り", _LW), FakeTask(13, "読書", _LS)],
        24: [FakeTask(14, "オンライン勉強会", _LS)],
        26: [FakeTask(15, "チームランチ", _LW)],
        27: [
            FakeTask(16, "週次レポート作成", _LW),
            FakeTask(17, "歯医者の予約確認", None),
            FakeTask(18, "メール返信", None),
        ],
        28: [FakeTask(19, "企画書最終確認", _LW)],
        30: [FakeTask(20, "ジム", _LH)],
    }

    # 日曜始まりカレンダー
    cal = cal_module.Calendar(firstweekday=6)
    month_calendar = cal.monthdatescalendar(year, month)
    weekday_labels = ["日", "月", "火", "水", "木", "金", "土"]

    calendar_data: list[list[DemoCalendarDay]] = []
    for week in month_calendar:
        week_data: list[DemoCalendarDay] = []
        for d in week:
            is_current = d.month == month
            day_tasks = fake_tasks.get(d.day, []) if is_current else []
            week_data.append(
                {
                    "day": d.day,
                    "month": d.month,
                    "year": d.year,
                    "tasks": day_tasks,
                    "task_count": len(day_tasks),
                    "is_current_month": is_current,
                    "is_today": (d == today),
                }
            )
        calendar_data.append(week_data)

    return {
        "view_mode": "month",
        "target_month": "2026年3月",
        "default_target_date": "2026-03",
        "calendar_data": calendar_data,
        "weekday_labels": weekday_labels,
        "week_start": "sunday",
    }


# ---------------------------------------------------------------------------
# 習慣トラッカーデモデータ
# ---------------------------------------------------------------------------


def get_habits_context() -> dict[str, object]:
    """習慣の例から達成状況を組み立てる。"""
    today = date(2026, 3, 27)

    today_status = [
        FakeHabitItem(1, "朝のランニング", "毎日", "#28a745", True, 5, 5, True),
        FakeHabitItem(2, "読書30分", "毎日", "#28a745", True, 3, 3, True),
        FakeHabitItem(3, "筋トレ", "週3回", "#28a745", False, 8, 8, True),
        FakeHabitItem(4, "スマホ使用2時間以内", "毎日", "#dc3545", False, 4, 4, False),
        FakeHabitItem(5, "お菓子を食べない", "毎日", "#dc3545", True, 6, 6, False),
    ]

    weekday_names = ["月", "火", "水", "木", "金", "土", "日"]
    week_start_date = date(2026, 3, 23)
    week_header_data = [
        FakeWeekHeaderDay(
            (week_start_date + timedelta(days=i)).isoformat(),
            f"{weekday_names[i]}\n{(week_start_date + timedelta(days=i)).day}",
        )
        for i in range(7)
    ]

    week_data = [
        FakeWeekHabitRow(
            1, "朝のランニング", "#28a745", [True, True, True, False, True, True, True], 6, 7, False
        ),
        FakeWeekHabitRow(
            2, "読書30分", "#28a745", [True, False, True, True, True, False, True], 5, 5, True
        ),
        FakeWeekHabitRow(
            3, "筋トレ", "#28a745", [True, False, True, False, False, False, False], 2, 3, False
        ),
        FakeWeekHabitRow(
            4,
            "スマホ使用2時間以内",
            "#dc3545",
            [True, True, False, True, False, False, False],
            3,
            7,
            False,
        ),
        FakeWeekHabitRow(
            5,
            "お菓子を食べない",
            "#dc3545",
            [True, True, True, False, True, True, True],
            6,
            7,
            False,
        ),
    ]

    # ヒートマップ用のフェイク達成データ（過去1年分、決定的なパターン）
    heatmap_data: dict[str, int] = {}
    heatmap_start = today - timedelta(days=364)
    for i in range(365):
        day = heatmap_start + timedelta(days=i)
        count = (i * 7 + day.day) % 6  # 0〜5件の達成数を決定的に散らす
        if count:
            heatmap_data[day.isoformat()] = count

    return {
        "selected_date": today.isoformat(),
        "min_date": "2025-01-01",
        "today": today.isoformat(),
        "today_status": today_status,
        "week_header_data": week_header_data,
        "week_data": week_data,
        "selected_year": None,
        "year_choices": [2025, 2026],
        "heatmap_data_json": json.dumps(heatmap_data),
    }


# ---------------------------------------------------------------------------
# メモデモデータ
# ---------------------------------------------------------------------------


class DemoMemoContext(TypedDict):
    """デモのメモ一覧とフォルダー表示で共有する検索条件。"""

    page_obj: Page[FakeMemo]
    search_query: str
    memo_type_filter: str
    favorite_filter: str
    memo_type_choices: list[FakeMemoType]
    per_page: int
    per_page_options: list[str]


def get_memos_context() -> DemoMemoContext:
    """メモの例と分類の選択肢を用意する。"""
    type_work = FakeMemoType(1, "仕事", "#6f42c1")
    type_idea = FakeMemoType(2, "アイデア", "#20c997")
    type_study = FakeMemoType(3, "学習", "#fd7e14")
    type_private = FakeMemoType(4, "プライベート", "#e83e8c")

    memos = [
        FakeMemo(
            1,
            "Q1振り返りと次期目標",
            (
                "- 売上目標：達成率108%\n- "
                "次期はマーケット拡大に注力\n- 重点課題：カスタマーサクセス強化"
            ),
            datetime(2026, 3, 26, 16, 20, tzinfo=get_current_timezone()),
            True,
            type_work,
        ),
        FakeMemo(
            2,
            "新しいルーティンのアイデア",
            (
                "朝6時起床 → ストレッチ10分 → ランニング30分 → シャワー "
                "→ 読書30分 → 朝食\n\nこのルーティンを1ヶ月続けてみる"
            ),
            datetime(2026, 3, 24, 9, 0, tzinfo=get_current_timezone()),
            False,
            type_idea,
        ),
        FakeMemo(
            3,
            "Python学習メモ",
            (
                "## デコレータ\n"
                "`@property` を使うと getter/setter をシンプルに書ける\n"
                "\n"
                "```python\n"
                "class Circle:\n"
                "    @property\n"
                "    def area(self):\n"
                "        return 3.14 * self.r ** 2\n"
                "```"
            ),
            datetime(2026, 3, 20, 22, 15, tzinfo=get_current_timezone()),
            False,
            type_study,
        ),
        FakeMemo(
            4,
            "旅行計画（京都・大阪）",
            (
                "4月上旬予定。新幹線は早割で購入済み。\nホテルは要予約。"
                "\n\n行きたい場所:\n- 伏見稲荷大社\n- 嵐山\n- 道頓堀"
            ),
            datetime(2026, 3, 15, 18, 45, tzinfo=get_current_timezone()),
            True,
            type_private,
        ),
        FakeMemo(
            5,
            "プロジェクトX メモ",
            "要件定義 完了\nUI設計 進行中\nバックエンド開発 未着手\n\n納期: 5月末",
            datetime(2026, 3, 10, 10, 0, tzinfo=get_current_timezone()),
            False,
            type_work,
        ),
        FakeMemo(
            6,
            "おすすめ本リスト",
            (
                "- アトミック・ハビッツ（ジェームズ・クリアー）\n- "
                "ファクトフルネス（ハンス・ロスリング）\n"
                "- エッセンシャル思考（グレッグ・マキューン）"
            ),
            datetime(2026, 3, 8, 20, 0, tzinfo=get_current_timezone()),
            False,
            type_study,
        ),
    ]

    paginator = Paginator(memos, 20)
    page_obj = paginator.get_page(1)

    return {
        "page_obj": page_obj,
        "search_query": "",
        "memo_type_filter": "",
        "favorite_filter": "",
        "memo_type_choices": [type_work, type_idea, type_study, type_private],
        "per_page": 20,
        "per_page_options": ["10", "20", "50", "100"],
    }


# ---------------------------------------------------------------------------
# 買い物リストデモデータ
# ---------------------------------------------------------------------------


def get_shopping_context() -> dict[str, object]:
    """買い物の例と残数を一覧用にまとめる。"""
    one_time_items = [
        FakeShoppingItem(1, "ケーキ（誕生日用）", None, "3月28日 誕生日", False),
        FakeShoppingItem(2, "電池（単3・4本）", None, None, False),
        FakeShoppingItem(3, "ノート（A5）", 350, None, True),
        FakeShoppingItem(4, "傘", 1500, None, False),
    ]
    recurring_items = [
        FakeShoppingItem(5, "牛乳", None, None, False, 0, "insufficient"),
        FakeShoppingItem(6, "卵（10個入り）", 228, None, False, 1, "insufficient"),
        FakeShoppingItem(7, "シャンプー", None, None, False, 1, "insufficient"),
        FakeShoppingItem(8, "米（5kg）", 2500, None, False, 3, "available"),
        FakeShoppingItem(9, "洗剤（液体）", 380, None, False, 2, "available"),
        FakeShoppingItem(10, "トイレットペーパー（12ロール）", 698, None, False, 4, "available"),
    ]

    return {
        "one_time_items": one_time_items,
        "recurring_items": recurring_items,
        "has_checked_one_time": True,
        "search_query": "",
    }


# ---------------------------------------------------------------------------
# 各画面向け API レスポンス用フェイク JSON（JS の fetch 差し替えに使用）
# ---------------------------------------------------------------------------


def get_demo_habit_status_json() -> str:
    """デモの達成状況を日付ごとに返す。"""
    status = [
        {
            "id": 1,
            "title": "朝のランニング",
            "frequency": "毎日",
            "coefficient": 5,
            "default_coefficient": 5,
            "used_coefficient": 5,
            "color": "#28a745",
            "is_positive": True,
            "completed": True,
        },
        {
            "id": 2,
            "title": "読書30分",
            "frequency": "毎日",
            "coefficient": 3,
            "default_coefficient": 3,
            "used_coefficient": 3,
            "color": "#28a745",
            "is_positive": True,
            "completed": True,
        },
        {
            "id": 3,
            "title": "筋トレ",
            "frequency": "週3回",
            "coefficient": 8,
            "default_coefficient": 8,
            "used_coefficient": 8,
            "color": "#28a745",
            "is_positive": True,
            "completed": False,
        },
        {
            "id": 4,
            "title": "スマホ使用2時間以内",
            "frequency": "毎日",
            "coefficient": -4,
            "default_coefficient": 4,
            "used_coefficient": 4,
            "color": "#dc3545",
            "is_positive": False,
            "completed": False,
        },
        {
            "id": 5,
            "title": "お菓子を食べない",
            "frequency": "毎日",
            "coefficient": -6,
            "default_coefficient": 6,
            "used_coefficient": 6,
            "color": "#dc3545",
            "is_positive": False,
            "completed": True,
        },
    ]
    return json.dumps({"status": status, "date": "2026-03-27"})


def get_demo_heatmap_json() -> str:
    """習慣の点数の例を日付別に返す。"""
    pattern = [
        5,
        3,
        4,
        5,
        5,
        0,
        0,
        4,
        3,
        5,
        4,
        5,
        0,
        0,
        5,
        4,
        3,
        5,
        4,
        5,
        0,
        0,
        3,
        5,
        4,
        3,
        5,
        5,
        0,
        0,
    ]
    base = date(2025, 4, 1)
    end = date(2026, 3, 27)
    data = {}
    idx = 0
    d = base
    while d <= end:
        score = pattern[idx % len(pattern)]
        if score > 0:
            data[d.isoformat()] = float(score)
        d += timedelta(days=1)
        idx += 1
    return json.dumps(data)


def get_demo_board_sets_json() -> str:
    """デモ用ToDoセットを返す。"""
    return json.dumps({"sets": [{"id": 1, "name": "デフォルト", "order": 0}]})


def get_expenses_settings_context() -> dict[str, object]:
    """家計簿の分類と支払方法の例を用意する。"""
    payments = [
        FakePaymentMethod(1, "現金"),
        FakePaymentMethod(2, "カード"),
        FakePaymentMethod(3, "銀行振込"),
        FakePaymentMethod(4, "口座振替"),
    ]
    purposes = [
        FakeCategory(1, "食費", "#4e79a7"),
        FakeCategory(2, "外食", "#f28e2b"),
        FakeCategory(3, "光熱費", "#e15759"),
        FakeCategory(4, "住居費", "#76b7b2"),
        FakeCategory(5, "教育", "#59a14f"),
        FakeCategory(6, "健康", "#edc948"),
        FakeCategory(7, "娯楽", "#b07aa1"),
        FakeCategory(8, "日用品", "#ff9da7"),
        FakeCategory(9, "交通", "#9c755f"),
        FakeCategory(10, "ギフト", "#bab0ac"),
        FakeCategory(11, "保険", "#86bcb6"),
        FakeCategory(12, "収入", "#76b7b2"),
    ]

    return {
        "payments": payments,
        "purposes": purposes,
        "payment_form": forms.Form(),
        "purpose_form": forms.Form(),
    }


@dataclass(eq=False)
class FakeExternalCalendar:
    """外部カレンダー（ICS購読）のフェイク"""

    id: int
    name: str
    color: str
    last_error: str = ""
    last_synced_at: datetime = field(
        init=False,
        default_factory=lambda: datetime.now(tz=get_current_timezone()) - timedelta(minutes=12),
    )


def get_task_settings_context() -> dict[str, object]:
    """予定ラベルと購読設定の例を用意する。"""
    calendar_feed_url = (
        "https://carbohydratepro.com/calendar/xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx.ics"
    )
    labels = [
        FakeLabel("#e83e8c", 1, "仕事"),
        FakeLabel("#20c997", 2, "健康"),
        FakeLabel("#fd7e14", 3, "勉強"),
        FakeLabel("#6f42c1", 4, "プライベート"),
    ]
    external_calendars = [
        FakeExternalCalendar(1, "Googleカレンダー", "#4285f4"),
        FakeExternalCalendar(2, "家族の予定", "#20c997"),
    ]
    return {
        "labels": labels,
        "current_week_start": "sunday",
        "calendar_feed_url": calendar_feed_url,
        "external_calendars": external_calendars,
    }


def get_memo_settings_context() -> dict[str, object]:
    """個人用・共通のメモ種別の例を返す。"""
    _sentinel = object()  # truthy な非None値（ユーザー作成を示す）
    memo_types = [
        FakeMemoType(0, "その他", "#6c757d", user=None),
        FakeMemoType(1, "仕事", "#6f42c1", user=_sentinel),
        FakeMemoType(2, "アイデア", "#20c997", user=_sentinel),
        FakeMemoType(3, "学習", "#fd7e14", user=_sentinel),
        FakeMemoType(4, "プライベート", "#e83e8c", user=_sentinel),
    ]
    return {
        "memo_types": memo_types,
        "form": None,
    }


def get_habit_list_context() -> dict[str, object]:
    """習慣の管理一覧に表示する項目を作る。"""
    habits = [
        FakeHabitManageItem(1, "朝のランニング", "daily", "#28a745", True, 5, 0, 0),
        FakeHabitManageItem(2, "読書30分", "daily", "#28a745", True, 3, 0, 0),
        FakeHabitManageItem(3, "筋トレ", "weekly", "#28a745", True, 8, 3, 0),
        FakeHabitManageItem(4, "スマホ使用2時間以内", "daily", "#dc3545", False, 4, 0, 0),
        FakeHabitManageItem(5, "お菓子を食べない", "daily", "#dc3545", False, 6, 0, 0),
    ]
    return {
        "habits": habits,
        "form": None,
    }


def get_demo_board_tasks_json() -> str:
    """セットに含まれるToDoの例を返す。"""
    tasks = [
        {"id": 1, "title": "資料のPDF化", "status": "todo", "order": 0},
        {"id": 2, "title": "ミーティング議事録まとめ", "status": "todo", "order": 1},
        {"id": 3, "title": "競合調査", "status": "todo", "order": 2},
        {"id": 4, "title": "ランディングページの修正", "status": "doing", "order": 0},
        {"id": 5, "title": "バグ調査 #142", "status": "doing", "order": 1},
        {"id": 6, "title": "週次レポート送付", "status": "done", "order": 0},
        {"id": 7, "title": "デプロイ手順書の更新", "status": "done", "order": 1},
        {"id": 8, "title": "コードレビュー #88", "status": "done", "order": 2},
        {"id": 9, "title": "テストケース追加", "status": "done", "order": 3},
    ]
    return json.dumps({"tasks": tasks})


# ---------------------------------------------------------------------------
# 定期支払いデモデータ
# ---------------------------------------------------------------------------


def _demo_budget_row(
    category: FakeCategory, limit: int, used: int, has_budget: bool = True
) -> dict[str, object]:
    """予算画面/ダッシュボード用のフェイク予算行（build_budget_overview と同形）を返す。"""
    percent = round(used / limit * 100, 1) if limit > 0 else 0.0
    status = "over" if percent > 100 else ("warning" if percent >= 80 else "ok")
    return {
        "category": category,
        "has_budget": has_budget,
        "limit": limit,
        "used": used,
        "remaining": limit - used,
        "percent": percent,
        "percent_bar": min(percent, 100.0),
        "status": status,
    }


def _demo_budget_overview() -> dict[str, object]:
    """デモ用の予算消化サマリー。"""
    rows = [
        _demo_budget_row(FakeCategory(1, "食費", "#4e79a7"), 40000, 33000),
        _demo_budget_row(FakeCategory(2, "外食", "#f28e2b"), 15000, 18200),
        _demo_budget_row(FakeCategory(3, "光熱費", "#e15759"), 20000, 12800),
        _demo_budget_row(FakeCategory(8, "日用品", "#ff9da7"), 10000, 4200),
        _demo_budget_row(FakeCategory(7, "娯楽", "#b07aa1"), 0, 6500, has_budget=False),
    ]
    overall = _demo_budget_row(FakeCategory(0, "全体", ""), 150000, 132450)
    over_count = sum(1 for r in rows if r["has_budget"] and r["status"] == "over")
    return {
        "overall": overall,
        "category_rows": rows,
        "over_count": over_count,
        "has_any_budget": True,
    }


def get_budget_context() -> dict[str, object]:
    """予算と利用額を比較できる例を用意する。"""
    return {"target_month": "2026年03月", "is_demo": True, **_demo_budget_overview()}


def get_home_context() -> dict[str, object]:
    """各機能の例をホーム表示用にまとめる。"""
    today = date(2026, 3, 27)

    today_tasks = [
        FakeHomeTask(1, "燃えるゴミの日", None, all_day=True, status="completed"),
        FakeHomeTask(
            2, "歯医者の予約", datetime(2026, 3, 27, 10, 0, tzinfo=get_current_timezone())
        ),
        FakeHomeTask(
            3,
            "プレゼン資料の作成",
            datetime(2026, 3, 27, 14, 0, tzinfo=get_current_timezone()),
            status="in_progress",
        ),
        FakeHomeTask(
            4, "ジムでトレーニング", datetime(2026, 3, 27, 19, 0, tzinfo=get_current_timezone())
        ),
    ]

    habit_status = [
        FakeHabitItem(1, "朝のランニング", "毎日", "#28a745", True, 5, 5, True),
        FakeHabitItem(2, "読書30分", "毎日", "#28a745", True, 3, 3, True),
        FakeHabitItem(3, "筋トレ", "週3回", "#28a745", False, 8, 8, True),
        FakeHabitItem(4, "スマホ使用2時間以内", "毎日", "#dc3545", False, 4, 4, False),
    ]
    habits_completed = sum(1 for habit in habit_status if habit.completed)

    shopping_items = [
        FakeShoppingItem(1, "ティッシュペーパー", remaining_count=1, status="insufficient"),
        FakeShoppingItem(
            2, "ケーキ（誕生日用）", memo="3月28日 誕生日", remaining_count=0, status="insufficient"
        ),
        FakeShoppingItem(3, "シャンプー", remaining_count=2, status="available"),
    ]

    type_work = FakeMemoType(1, "仕事", "#6f42c1")
    type_idea = FakeMemoType(2, "アイデア", "#20c997")
    recent_memos = [
        FakeMemo(
            1,
            "4月の目標整理",
            "",
            datetime(2026, 3, 26, 21, 30, tzinfo=get_current_timezone()),
            True,
            type_idea,
        ),
        FakeMemo(
            2,
            "会議メモ（新プロジェクト）",
            "",
            datetime(2026, 3, 26, 15, 0, tzinfo=get_current_timezone()),
            False,
            type_work,
        ),
        FakeMemo(
            3,
            "読みたい本リスト",
            "",
            datetime(2026, 3, 25, 22, 10, tzinfo=get_current_timezone()),
            False,
            type_idea,
        ),
    ]

    budget = _demo_budget_overview()

    return {
        "today": today,
        "today_tasks": today_tasks,
        "today_tasks_count": len(today_tasks),
        "habit_status": habit_status,
        "habits_completed": habits_completed,
        "habits_total": len(habit_status),
        **monthly_balance(today, 285000, 163450),
        "budget_overall": budget["overall"],
        "budget_over_count": budget["over_count"],
        "shopping_items": shopping_items,
        "shopping_count": len(shopping_items),
        "shopping_insufficient_count": sum(
            1 for item in shopping_items if item.status == "insufficient"
        ),
        "recent_memos": recent_memos,
    }
