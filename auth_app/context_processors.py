"""切り替え可能なアカウントの表示情報。"""

from __future__ import annotations

from typing import NotRequired, TypedDict

from django.http import HttpRequest

from . import services
from .models import AccountMembership


class AccountSwitcher(TypedDict):
    """切り替え可能なアカウントの表示情報。"""

    account_switcher_memberships: list[AccountMembership]
    account_switcher_other_memberships: list[AccountMembership]
    account_switcher_can_switch: NotRequired[bool]


def account_switcher(request: HttpRequest) -> AccountSwitcher:
    """ヘッダー用のアカウント切替情報を追加する。"""
    if not request.user.is_authenticated:
        return {
            'account_switcher_memberships': [],
            'account_switcher_other_memberships': [],
        }

    memberships = services.get_account_memberships(request)
    others = [membership for membership in memberships if membership.user_id != request.user.pk]
    # 表示の判定だけに使い、切替時の認証状態はサーバー側で再検証する。
    active_ids = request.session.get(services.ACCOUNT_ACTIVE_USER_IDS_SESSION_KEY, [])
    return {
        'account_switcher_memberships': memberships,
        'account_switcher_other_memberships': others,
        'account_switcher_can_switch': any(item.user_id in active_ids for item in others),
    }
