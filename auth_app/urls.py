"""ログインとアカウント管理のルーティング。"""

from django.urls import path

from app.diagrams.views import demo as demo_workspace
from app.life.goals import demo_goals

from . import demo_views, device_security, views

urlpatterns = [
    path("accounts/security/", device_security.security, name="device_security"),
    path("accounts/security/key/", device_security.passkey_action, name="passkey_action"),
    path("", views.Login.as_view(), name="login"),
    path("login/", views.Login.as_view(), name="login"),
    path("logout/", views.account_logout_current, name="logout"),
    path("logout/all/", views.account_logout_all, name="logout_all"),
    path("accounts/edit/", views.account_edit, name="account_edit"),
    path("accounts/select/", views.account_select, name="account_select"),
    path("accounts/add/", views.account_add, name="account_add"),
    path("accounts/switch/<int:pk>/", views.account_switch, name="account_switch"),
    path("accounts/remove/<int:pk>/", views.account_remove, name="account_remove"),
    path("top/", views.TopView.as_view(), name="top"),
    # デモ画面
    path("demo/", demo_views.demo_redirect, name="demo"),
    path("demo/home/", demo_views.demo_home, name="demo_home"),
    path("demo/expenses/", demo_views.demo_expenses, name="demo_expenses"),
    path("demo/budget/", demo_views.demo_budget, name="demo_budget"),
    path("demo/tasks/", demo_views.demo_tasks, name="demo_tasks"),
    path("demo/goals/", demo_goals, name="demo_goals"),
    path("demo/habits/", demo_views.demo_habits, name="demo_habits"),
    path("demo/workspace/", demo_workspace, name="demo_workspace"),
    path("demo/memos/", demo_views.demo_memos, name="demo_memos"),
    path("demo/shopping/", demo_views.demo_shopping, name="demo_shopping"),
    path("demo/cooking/", demo_views.demo_cooking, name="demo_cooking"),
    path("demo/board/", demo_views.demo_board, name="demo_board"),
    path(
        "demo/settings/expenses/", demo_views.demo_expenses_settings, name="demo_expenses_settings"
    ),
    path("demo/settings/tasks/", demo_views.demo_task_settings, name="demo_task_settings"),
    path("demo/settings/memos/", demo_views.demo_memo_settings, name="demo_memo_settings"),
    path("demo/habits/list/", demo_views.demo_habit_list, name="demo_habit_list"),
    path(
        "demo/expenses/recurring/",
        demo_views.demo_recurring_payments,
        name="demo_recurring_payments",
    ),
    path("my_page/<int:pk>/", views.MyPage.as_view(), name="my_page"),
    path("signup/", views.Signup.as_view(), name="signup"),
    path("signup_done/", views.SignupDone.as_view(), name="signup_done"),
    path("edit/<int:pk>", views.Edit.as_view(), name="edit"),
    path(
        "password_change/", views.PasswordChange.as_view(), name="password_change"
    ),  # パスワード変更
    path(
        "password_change_done/", views.PasswordChangeDone.as_view(), name="password_change_done"
    ),  # パスワード変更完了
    # パスワードリセット機能
    path("password_reset/", views.PasswordReset.as_view(), name="password_reset"),
    path("password_reset_done/", views.PasswordResetDone.as_view(), name="password_reset_done"),
    path(
        "password_reset_confirm/<uidb64>/<token>/",
        views.PasswordResetConfirm.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "password_reset_complete/",
        views.PasswordResetComplete.as_view(),
        name="password_reset_complete",
    ),
    # メール認証機能
    path("verify-email/<uuid:token>/", views.verify_email, name="verify_email"),
    path("resend-verification/", views.resend_verification_email, name="resend_verification"),
]
