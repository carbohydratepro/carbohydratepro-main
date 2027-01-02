"""ホームの表示項目と個人設定。"""

from typing import TypedDict, TypeGuard, cast

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from app.models import HomePreference
from app.panels import private_data
from project.json_types import is_json_array

CARDS = {
    "context": "今日のひとこと・天気",
    "money": "今月の収支",
    "tasks": "今日のタスク",
    "habits": "今日の習慣",
    "shopping": "買い物リスト",
    "memos": "最近のメモ",
}
THEMES = {"light": "ライト", "dark": "ダーク", "auto": "端末に合わせる"}


# Only server-defined URL names, labels and SVG paths can reach the navigation.
TABS = {
    "expense_list": ("家計簿", "家計簿", "M5 6h14q2 0 2 2v9q0 2-2 2H5q-2 0-2-2V8q0-2 2-2ZM3 10h18"),
    "task_list": ("予定", "スケジュール", "M4 5h16v15H4zM4 10h16M8 3v4M16 3v4"),
    "habit_dashboard": (
        "習慣",
        "習慣",
        "M20.5 12a8.5 8.5 0 1 1-17 0 8.5 8.5 0 0 1 17 0ZM8.5 12.5l2.4 2.4 4.6-5.3",
    ),
    "temp_task_board": ("ToDo", "ToDoリスト", "M4 5l2 2 3-4M12 5h8M4 13l2 2 3-4M12 13h8M12 20h8"),
    "memo_list": ("メモ", "メモ", "M4 3h16v12l-5 6H4zM15 21v-6h5M8 8h8M8 12h5"),
    "workspace_list": ("作図", "Workspace", "M3 3h7v7H3zM14 14h7v7h-7zM10 6h7v8M6 10v7h8"),
    "shopping_list": ("買い物", "買いものリスト", "M3 4h3l2 11h10l3-8H7M9 19h1M17 19h1"),
    "cooking_list": ("料理", "料理記録", "M3 11h18q-2 9-9 9t-9-9ZM8 7l1-3M13 7l1-3"),
    "life_meals": ("献立", "週間献立", "M5 3v6h6V3M8 3v18M18 21V3q-4 2-4 10h4"),
    "life_goals": ("目標", "目標", "M5 21V3m0 1c5-4 9 4 15 0v10c-6 4-10-4-15 0"),
    "life_journal": ("日記", "日記", "M3 5q4-2 9 1 5-3 9-1v15q-5-2-9 0-4-2-9 0zM12 6v14"),
    "life_report": ("集計", "生活レポート", "M4 19V9h4v10zM10 19V4h4v15zM16 19v-6h4v6z"),
}
DEFAULT_TABS = ["expense_list", "task_list", "habit_dashboard"]


def valid_tabs(keys: object) -> TypeGuard[list[str]]:
    """ナビゲーションに使える項目の組み合わせを確認する。"""
    return (
        is_json_array(keys)
        and len(keys) == 3
        and all(isinstance(k, str) and k in TABS for k in keys)
        and len(set(keys)) == 3
    )


DEFAULT_SIDE = ["life_meals", "life_journal", "life_report"]
SUMMARY = {
    "todos": "未完了のToDo",
    "next": "この後の予定",
    "checks": "習慣と買い物",
    "pending": "未送信件数",
}


class Navigation(TypedDict):
    """ナビゲーションに表示する項目と配置。"""

    side: list[tuple[str, str, str]]
    sidebar_keys: list[str]
    summary: list[str]
    tabs: list[tuple[str, str, str, str]]
    more: list[tuple[str, str]]


class HomeSettings(Navigation):
    """表示テーマとカードを含むホームの設定。"""

    theme: str
    cards: list[str]


def _allowed(value: object, options: dict[str, str], default: list[str]) -> list[str]:
    if not is_json_array(value):
        return default
    return [key for key in value if isinstance(key, str) and key in options]


def navigation(pref: HomePreference | None) -> Navigation:
    """保存済みの表示項目を現在の選択肢と照合する。"""
    keys = pref.navigation if pref and valid_tabs(pref.navigation) else DEFAULT_TABS
    side = pref.sidebar if pref and is_json_array(pref.sidebar) else DEFAULT_SIDE
    side = [key for key in side if isinstance(key, str) and key in TABS][:3]
    return {
        "side": [(key, TABS[key][1], TABS[key][2]) for key in side],
        "sidebar_keys": side,
        "summary": _allowed(pref.summary if pref else None, SUMMARY, list(SUMMARY)),
        "tabs": [(key, *TABS[key]) for key in keys],
        "more": [(key, TABS[key][1]) for key in dict.fromkeys([*side, *TABS]) if key not in keys],
    }


def settings_for(request: HttpRequest) -> HomeSettings:
    """リクエスト内でホーム設定を再利用する。"""
    cache = vars(request)
    if "_home_pref" in cache:
        return cast(HomeSettings, cache["_home_pref"])
    pref: HomePreference | None = None
    if request.user.is_authenticated and not request.path.startswith("/demo/"):
        pref = getattr(request.user, "home_preference", None)
    settings: HomeSettings = {
        **navigation(pref),
        "theme": pref.theme if pref and pref.theme in THEMES else "light",
        "cards": _allowed(pref.cards if pref else None, CARDS, list(CARDS)),
    }
    cache["_home_pref"] = settings
    return settings


@login_required
@private_data
@require_http_methods(["GET", "POST"])
def appearance(request: HttpRequest) -> HttpResponse:
    """ホームの表示項目と順序を保存する。"""
    current = settings_for(request)
    error = ""
    if request.method == "POST":
        if request.POST.get("owner") != str(request.user.pk):
            return HttpResponse("アカウントを確認してください。", status=409)
        side = list(dict.fromkeys(request.POST.getlist("sidebar")))
        summary = request.POST.getlist("summary")
        keys = request.POST.getlist("order")
        visible = set(request.POST.getlist("show"))
        theme = request.POST.get("theme")
        tabs = request.POST.getlist("navigation")
        if request.POST.get("reset") == "1":
            HomePreference.objects.filter(user=request.user).delete()
        elif len(side) > 3 or set(side) - TABS.keys() or set(summary) - SUMMARY.keys():
            error = "固定する画面は3件まで選択できます。"
        elif "navigation" in request.POST and not valid_tabs(tabs):
            error = "下部メニューには異なる画面を3つ選んでください。"
        elif (
            sorted(keys) != sorted(CARDS)
            or not visible
            or visible - CARDS.keys()
            or theme not in THEMES
        ):
            error = "表示するカードを1つ以上選んでください。"
        else:
            changes = {"theme": theme, "cards": [key for key in keys if key in visible]}
            if "customize" in request.POST:
                changes.update(sidebar=side, summary=summary)
            if tabs:
                changes["navigation"] = tabs
            HomePreference.objects.update_or_create(user=request.user, defaults=changes)
        if not error:
            messages.success(request, "表示設定を保存しました。")
            return redirect("dashboard")
    keys = current["cards"] + [k for k in CARDS if k not in current["cards"]]
    return render(
        request,
        "app/life/appearance.html",
        {
            "summary_choices": SUMMARY.items(),
            "home": current,
            "choices": TABS.items(),
            "selected_tabs": current["tabs"],
            "rows": [(key, CARDS[key], key in current["cards"]) for key in keys],
            "theme": current["theme"],
            "themes": THEMES.items(),
            "error": error,
        },
    )
