"""デモ画面用ビュー。ログイン不要でフェイクデータを使って各機能を表示する。"""
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render

from . import demo_data
from .demo_cooking import get_cooking_context
from .demo_memo_directories import get_directory_context


def demo_cooking(request: HttpRequest) -> HttpResponse:
    """料理の例を公開する。"""
    return render(request, 'app/cooking/list.html', get_cooking_context(request.GET))


def demo_redirect(request: HttpRequest) -> HttpResponse:
    """デモの入り口から対象画面へ移動する。"""
    return redirect('demo_expenses')


def demo_home(request: HttpRequest) -> HttpResponse:
    """各機能の概要をサンプルで表示する。"""
    context = demo_data.get_home_context()
    context['is_demo'] = True
    return render(request, 'app/dashboard.html', context)


def demo_expenses(request: HttpRequest) -> HttpResponse:
    """デモの収支を指定条件で絞り込む。"""
    context = demo_data.get_expenses_context(request.GET)
    context['is_demo'] = True
    template_name = (
        'app/expenses/_transaction_list.html'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        else 'app/expenses/list.html'
    )
    return render(request, template_name, context)


def demo_budget(request: HttpRequest) -> HttpResponse:
    """サンプルの予算消化状況を表示する。"""
    context = demo_data.get_budget_context()
    context['is_demo'] = True
    return render(request, 'app/expenses/budget.html', context)


def demo_tasks(request: HttpRequest) -> HttpResponse:
    """予定を月間表示の例で確認できるようにする。"""
    context = demo_data.get_tasks_context()
    context['is_demo'] = True
    context['demo_day_tasks_json'] = demo_data.get_demo_day_tasks_json()
    return render(request, 'app/task/list.html', context)


def demo_habits(request: HttpRequest) -> HttpResponse:
    """習慣の達成履歴の例を表示する。"""
    context = demo_data.get_habits_context()
    context['is_demo'] = True
    context['demo_habit_status_json'] = demo_data.get_demo_habit_status_json()
    context['demo_heatmap_json'] = demo_data.get_demo_heatmap_json()
    return render(request, 'app/habit/dashboard.html', context)


def demo_memos(request: HttpRequest) -> HttpResponse:
    """メモとフォルダーの例を表示する。"""
    context = get_directory_context(request.GET)
    context['is_demo'] = True
    return render(request, 'app/memo/list.html', context)


def demo_shopping(request: HttpRequest) -> HttpResponse:
    """買い物の例を表示する。"""
    context = demo_data.get_shopping_context()
    context['is_demo'] = True
    return render(request, 'app/shopping/list.html', context)


def demo_board(request: HttpRequest) -> HttpResponse:
    """ToDoの操作を体験できる画面を返す。"""
    context = {
        'is_demo': True,
        'demo_board_sets_json': demo_data.get_demo_board_sets_json(),
        'demo_board_tasks_json': demo_data.get_demo_board_tasks_json(),
    }
    return render(request, 'app/task/board.html', context)


def demo_expenses_settings(request: HttpRequest) -> HttpResponse:
    """家計簿の設定画面を例示する。"""
    context = demo_data.get_expenses_settings_context()
    context['is_demo'] = True
    return render(request, 'app/expenses/settings.html', context)


def demo_task_settings(request: HttpRequest) -> HttpResponse:
    """予定ラベルの設定画面を例示する。"""
    context = demo_data.get_task_settings_context()
    context['is_demo'] = True
    return render(request, 'app/task/settings.html', context)


def demo_memo_settings(request: HttpRequest) -> HttpResponse:
    """メモ種別の設定画面を例示する。"""
    context = demo_data.get_memo_settings_context()
    context['is_demo'] = True
    return render(request, 'app/memo/settings.html', context)


def demo_habit_list(request: HttpRequest) -> HttpResponse:
    """習慣の管理画面を例示する。"""
    context = demo_data.get_habit_list_context()
    context['is_demo'] = True
    return render(request, 'app/habit/list.html', context)


def demo_recurring_payments(request: HttpRequest) -> HttpResponse:
    """定期支払いの例を表示する。"""
    context = demo_data.get_recurring_payments_context()
    context['is_demo'] = True
    return render(request, 'app/expenses/recurring_list.html', context)
