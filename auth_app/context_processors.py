from __future__ import annotations

from typing import Any

from django.http import HttpRequest

from . import services


def account_switcher(request: HttpRequest) -> dict[str, Any]:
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
