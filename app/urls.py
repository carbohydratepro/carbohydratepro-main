"""生活管理機能のルーティング。"""

from django.urls import include, path
from django.views.generic import RedirectView

from . import views
from .life import actions, goals, links, overview, preferences, reports, weekly
from .life.history import history
from .memo import directory_views as memo_directory_views

urlpatterns = [
    path("life/history/memo/<int:source>/", history, {"kind": "memo"}, name="memo_history"),
    path(
        "life/history/diagram/<uuid:source>/", history, {"kind": "diagram"}, name="drawing_history"
    ),
    path("workspace/", include("app.diagrams.urls")),
    path("", RedirectView.as_view(url="home/", permanent=False), name="app_root"),
    # ホーム（統合ダッシュボード）
    path("life/link/<str:kind>/", links.link, name="life_link"),
    path("life/from/<str:kind>/<int:source>/", links.link, name="life_from"),
    path("life/appearance/", preferences.appearance, name="life_appearance"),
    path("life/report/", reports.report, name="life_report"),
    path("life/goals/", goals.goals, name="life_goals"),
    path("life/journal/", overview.journal, name="life_journal"),
    path("life/weekly-list/", weekly.weekly_list, name="life_weekly_list"),
    path("life/meals/", overview.meals, name="life_meals"),
    path("life/reconnect/", actions.reconnect, name="life_reconnect"),
    path("life/action/", actions.action, name="life_action"),
    path("home/", views.dashboard, name="dashboard"),
    path("trash/", views.trash, name="trash"),
    path(
        "trash/<int:deleted_item_id>/restore/",
        views.restore_deleted_item,
        name="restore_deleted_item",
    ),
    # 料理記録
    path("cooking/", views.cooking_list, name="cooking_list"),
    path("cooking/new/", views.cooking_create, name="cooking_create"),
    path("cooking/<int:dish_id>/", views.cooking_detail, name="cooking_detail"),
    path("cooking/<int:dish_id>/edit/", views.cooking_edit, name="cooking_edit"),
    path("cooking/<int:dish_id>/delete/", views.cooking_delete, name="cooking_delete"),
    path("cooking/<int:dish_id>/today/", views.cooking_record_today, name="cooking_record_today"),
    path(
        "cooking/<int:dish_id>/history/add/", views.cooking_history_add, name="cooking_history_add"
    ),
    path(
        "cooking/<int:dish_id>/history/<int:history_id>/update/",
        views.cooking_history_update,
        name="cooking_history_update",
    ),
    path(
        "cooking/<int:dish_id>/history/<int:history_id>/delete/",
        views.cooking_history_delete,
        name="cooking_history_delete",
    ),
    # 支出管理
    path("expenses/", views.expenses_list, name="expense_list"),
    path("expenses/create/", views.create_expenses, name="create_expenses"),
    path("expenses/settings/", views.expenses_settings, name="expenses_settings"),
    path("expenses/edit/<int:transaction_id>/", views.edit_expenses, name="edit_expenses"),
    path("expenses/delete/<int:transaction_id>/", views.delete_expenses, name="delete_expenses"),
    path("expenses/bulk-delete/", views.bulk_delete_expenses, name="bulk_delete_expenses"),
    path("budget/", views.budget_view, name="budget"),
    # 定期支払い
    path("expenses/recurring/", views.recurring_payment_list, name="recurring_payment_list"),
    path(
        "expenses/recurring/create/",
        views.create_recurring_payment,
        name="create_recurring_payment",
    ),
    path(
        "expenses/recurring/edit/<int:recurring_id>/",
        views.edit_recurring_payment,
        name="edit_recurring_payment",
    ),
    path(
        "expenses/recurring/delete/<int:recurring_id>/",
        views.delete_recurring_payment,
        name="delete_recurring_payment",
    ),
    path(
        "expenses/recurring/toggle/<int:recurring_id>/",
        views.toggle_recurring_payment,
        name="toggle_recurring_payment",
    ),
    # タスク管理
    path("tasks/", views.task_list, name="task_list"),
    path("tasks/create/", views.create_task, name="create_task"),
    path("tasks/edit/<int:task_id>/", views.edit_task, name="edit_task"),
    path("tasks/delete/<int:task_id>/", views.delete_task, name="delete_task"),
    path("tasks/day/<str:date>/", views.get_day_tasks, name="get_day_tasks"),
    path("tasks/settings/", views.task_settings, name="task_settings"),
    path("tasks/<int:task_id>/copy-to-board/", views.copy_task_to_board, name="copy_task_to_board"),
    path("tasks/board/", views.temp_task_board, name="temp_task_board"),
    path("tasks/board/api/sets/", views.temp_task_sets_api, name="temp_task_sets_api"),
    path(
        "tasks/board/api/sets/<int:set_id>/",
        views.temp_task_set_detail_api,
        name="temp_task_set_detail_api",
    ),
    path("tasks/board/api/", views.temp_task_api, name="temp_task_api"),
    path("tasks/board/api/<int:task_id>/", views.temp_task_detail_api, name="temp_task_detail_api"),
    path("tasks/board/api/clear/", views.temp_task_clear_api, name="temp_task_clear_api"),
    # メモ管理
    path("memos/", views.memo_list, name="memo_list"),
    path("memos/detail/<int:memo_id>/", memo_directory_views.memo_detail, name="memo_detail"),
    path(
        "memos/folders/new/",
        memo_directory_views.directory_action,
        {"kind": "folder", "action": "create"},
        name="memo_folder_create",
    ),
    path(
        "memos/entries/<str:kind>/<int:object_id>/<str:action>/",
        memo_directory_views.directory_action,
        name="memo_directory_action",
    ),
    path("memos/create/", views.create_memo, name="create_memo"),
    path("memos/edit/<int:memo_id>/", views.edit_memo, name="edit_memo"),
    path("memos/delete/<int:memo_id>/", views.delete_memo, name="delete_memo"),
    path("memos/bulk-delete/", views.bulk_delete_memos, name="bulk_delete_memos"),
    path(
        "memos/toggle-favorite/<int:memo_id>/",
        views.toggle_memo_favorite,
        name="toggle_memo_favorite",
    ),
    path("memos/settings/", views.memo_settings, name="memo_settings"),
    # 買うものリスト
    path("shopping/", views.shopping_list, name="shopping_list"),
    path("shopping/create/", views.create_shopping_item, name="create_shopping_item"),
    path("shopping/edit/<int:item_id>/", views.edit_shopping_item, name="edit_shopping_item"),
    path("shopping/delete/<int:item_id>/", views.delete_shopping_item, name="delete_shopping_item"),
    path(
        "shopping/bulk-delete/", views.bulk_delete_shopping_items, name="bulk_delete_shopping_items"
    ),
    path(
        "shopping/update-count/<int:item_id>/",
        views.update_shopping_count,
        name="update_shopping_count",
    ),
    path(
        "shopping/toggle-check/<int:item_id>/",
        views.toggle_check_shopping_item,
        name="toggle_check_shopping",
    ),
    path(
        "shopping/clear-checked/", views.clear_checked_shopping_items, name="clear_checked_shopping"
    ),
    # 習慣トラッカー
    path("habits/", views.habit_dashboard, name="habit_dashboard"),
    path("habits/create/", views.create_habit, name="create_habit"),
    path("habits/edit/<int:habit_id>/", views.edit_habit, name="edit_habit"),
    path("habits/delete/<int:habit_id>/", views.delete_habit, name="delete_habit"),
    path("habits/toggle/", views.toggle_habit, name="toggle_habit"),
    path("habits/status/", views.habit_status_json, name="habit_status_json"),
    path("habits/heatmap/", views.habit_heatmap_json, name="habit_heatmap_json"),
    path("habits/list/", views.habit_list, name="habit_list"),
    # お問い合わせ
    path("contact/", views.contact, name="contact"),
    path("contact/<int:contact_id>/", views.contact_detail, name="contact_detail"),
    # 管理パネル（スタッフ専用）
    path("manage/", views.manage_dashboard, name="manage_dashboard"),
    path("manage/contacts/", views.manage_contacts, name="manage_contacts"),
    path(
        "manage/contacts/<int:contact_id>/",
        views.manage_contact_update,
        name="manage_contact_update",
    ),
    path("manage/users/", views.manage_users, name="manage_users"),
    path("manage/users/stats/", views.manage_users_stats_api, name="manage_users_stats_api"),
    path("manage/analytics/", views.manage_analytics, name="manage_analytics"),
    path("manage/analytics/api/", views.manage_analytics_api, name="manage_analytics_api"),
]
