"""アカウントと認証履歴の管理画面。"""

from typing import TYPE_CHECKING

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DefaultUserAdmin
from django.http import HttpRequest

from project.admin_types import Inline, ModelAdmin

from .models import (
    AccountGroup,
    AccountGroupLink,
    AccountMembership,
    CustomUser,
    EmailVerificationToken,
    LoginHistory,
)


class LoginHistoryInline(Inline[LoginHistory, CustomUser]):
    """ログイン履歴のインラインビュー"""

    model = LoginHistory
    extra = 0
    readonly_fields = ("login_time", "ip_address", "user_agent", "location", "success")
    can_delete = False

    def has_add_permission(self, request: HttpRequest, obj: CustomUser | None = None) -> bool:
        return False


if TYPE_CHECKING:
    # Django の UserAdmin は実行時に独自の利用者モデルにも対応する。
    UserAdminBase = ModelAdmin[CustomUser]
else:
    UserAdminBase = DefaultUserAdmin


@admin.register(CustomUser)
class CustomUserAdmin(UserAdminBase):
    """利用者と認証履歴を管理する画面。"""

    model = CustomUser
    list_display = (
        "username",
        "email",
        "is_email_verified",
        "is_active",
        "is_superuser",
        "created_at",
        "last_login_at",
        "login_attempt_count",
        "access_count",
    )
    list_filter = ("is_active", "is_superuser", "is_email_verified", "created_at", "last_login_at")
    fieldsets = (
        (None, {"fields": ["password"]}),
        ("個人情報", {"fields": ["username", "email", "avatar", "is_email_verified"]}),
        (
            "権限",
            {"fields": ["is_active", "is_superuser", "is_staff", "groups", "user_permissions"]},
        ),
        ("重要な日時", {"fields": ["created_at", "last_login_at"]}),
        ("統計情報", {"fields": ["login_attempt_count", "access_count"]}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": [
                    "username",
                    "email",
                    "password1",
                    "password2",
                    "is_active",
                    "is_superuser",
                ],
            },
        ),
    )
    readonly_fields = ("created_at", "last_login_at", "login_attempt_count", "access_count")
    search_fields = ("username", "email")
    inlines = (LoginHistoryInline,)


@admin.register(LoginHistory)
class LoginHistoryAdmin(ModelAdmin[LoginHistory]):
    """ログイン履歴の管理画面"""

    list_display = ("user", "login_time", "ip_address", "location", "success", "short_user_agent")
    list_filter = ("success", "login_time", "user")
    search_fields = ("user__username", "user__email", "ip_address", "location")
    readonly_fields = ("user", "login_time", "ip_address", "user_agent", "location", "success")
    date_hierarchy = "login_time"
    ordering = ("-login_time",)

    @admin.display(description="User-Agent")
    def short_user_agent(self, obj: LoginHistory) -> str:
        """User-Agentの短縮表示"""
        if len(obj.user_agent) > 50:
            return obj.user_agent[:50] + "..."
        return obj.user_agent

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: LoginHistory | None = None) -> bool:
        return isinstance(request.user, CustomUser) and request.user.is_superuser


@admin.register(EmailVerificationToken)
class EmailVerificationTokenAdmin(ModelAdmin[EmailVerificationToken]):
    """メール認証トークンの管理画面"""

    list_display = ("user", "token", "created_at", "expires_at", "is_verified", "is_valid_display")
    list_filter = ("is_verified", "created_at", "expires_at")
    search_fields = ("user__username", "user__email", "token")
    readonly_fields = ("user", "token", "created_at", "expires_at", "is_verified")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)

    @admin.display(boolean=True, description="有効")
    def is_valid_display(self, obj: EmailVerificationToken) -> bool:
        """トークンが有効かどうかの表示"""
        return obj.is_valid()

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(
        self, request: HttpRequest, obj: EmailVerificationToken | None = None
    ) -> bool:
        return isinstance(request.user, CustomUser) and request.user.is_superuser


class AccountMembershipInline(Inline[AccountMembership, AccountGroup]):
    """グループ内の利用者を表示する関連一覧。"""

    model = AccountMembership
    extra = 0
    readonly_fields = ("created_at",)


@admin.register(AccountGroup)
class AccountGroupAdmin(ModelAdmin[AccountGroup]):
    """切り替えグループの管理。"""

    list_display = ("id", "created_at", "member_count")
    readonly_fields = ("created_at",)
    inlines = (AccountMembershipInline,)

    @admin.display(description="所属数")
    def member_count(self, obj: AccountGroup) -> int:
        """アカウントグループに所属する人数を表示する。"""
        return obj.memberships.count()


@admin.register(AccountMembership)
class AccountMembershipAdmin(ModelAdmin[AccountMembership]):
    """利用者の所属関係の管理。"""

    list_display = ("group", "user", "created_by", "created_at")
    list_filter = ("created_at",)
    search_fields = ("user__username", "user__email", "created_by__username", "created_by__email")
    readonly_fields = ("created_at",)


@admin.register(AccountGroupLink)
class AccountGroupLinkAdmin(ModelAdmin[AccountGroupLink]):
    """グループ間のリンクの管理。"""

    list_display = ("parent", "child", "created_by", "created_at")
    list_filter = ("created_at",)
    search_fields = ("created_by__username", "created_by__email")
    readonly_fields = ("created_at",)
