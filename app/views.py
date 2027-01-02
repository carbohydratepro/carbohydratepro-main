"""共通画面と問い合わせの受付。"""

import logging
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.http import urlencode

from project.request_types import signed_in_user
from project.utils import MAIL_ERRORS

from .cooking.views import (
    cooking_create,
    cooking_delete,
    cooking_detail,
    cooking_edit,
    cooking_history_add,
    cooking_history_delete,
    cooking_history_update,
    cooking_list,
    cooking_record_today,
)
from .expenses.views import (
    budget_view,
    bulk_delete_expenses,
    create_expenses,
    create_recurring_payment,
    delete_expenses,
    delete_recurring_payment,
    edit_expenses,
    edit_recurring_payment,
    expenses_list,
    expenses_settings,
    recurring_payment_list,
    toggle_recurring_payment,
)
from .forms import ContactMessageForm
from .habit.views import (
    create_habit,
    delete_habit,
    edit_habit,
    habit_dashboard,
    habit_heatmap_json,
    habit_list,
    habit_status_json,
    toggle_habit,
)
from .home_views import dashboard
from .manage_views import (
    manage_analytics,
    manage_analytics_api,
    manage_contact_update,
    manage_contacts,
    manage_dashboard,
    manage_users,
    manage_users_stats_api,
)
from .memo.views import (
    bulk_delete_memos,
    create_memo,
    delete_memo,
    edit_memo,
    memo_list,
    memo_settings,
    toggle_memo_favorite,
)
from .models import ContactMessage
from .shopping.views import (
    bulk_delete_shopping_items,
    clear_checked_shopping_items,
    create_shopping_item,
    delete_shopping_item,
    edit_shopping_item,
    shopping_list,
    toggle_check_shopping_item,
    update_shopping_count,
)
from .task.views import (
    copy_task_to_board,
    create_task,
    delete_task,
    edit_task,
    get_day_tasks,
    task_list,
    task_settings,
    temp_task_api,
    temp_task_board,
    temp_task_clear_api,
    temp_task_detail_api,
    temp_task_set_detail_api,
    temp_task_sets_api,
)
from .trash_views import restore_deleted_item, trash

# Public imports retained for existing URL routes and callers.
logger = logging.getLogger(__name__)

__all__ = [
    "budget_view",
    "bulk_delete_expenses",
    "bulk_delete_memos",
    "bulk_delete_shopping_items",
    "clear_checked_shopping_items",
    "contact",
    "contact_detail",
    "contact_notification_recipients",
    "cooking_create",
    "cooking_delete",
    "cooking_detail",
    "cooking_edit",
    "cooking_history_add",
    "cooking_history_delete",
    "cooking_history_update",
    "cooking_list",
    "cooking_record_today",
    "copy_task_to_board",
    "create_expenses",
    "create_habit",
    "create_memo",
    "create_recurring_payment",
    "create_shopping_item",
    "create_task",
    "dashboard",
    "delete_expenses",
    "delete_habit",
    "delete_memo",
    "delete_recurring_payment",
    "delete_shopping_item",
    "delete_task",
    "edit_expenses",
    "edit_habit",
    "edit_memo",
    "edit_recurring_payment",
    "edit_shopping_item",
    "edit_task",
    "expenses_list",
    "expenses_settings",
    "get_day_tasks",
    "habit_dashboard",
    "habit_heatmap_json",
    "habit_list",
    "habit_status_json",
    "manage_analytics",
    "manage_analytics_api",
    "manage_contact_update",
    "manage_contacts",
    "manage_dashboard",
    "manage_users",
    "manage_users_stats_api",
    "memo_list",
    "memo_settings",
    "recurring_payment_list",
    "restore_deleted_item",
    "shopping_list",
    "task_list",
    "task_settings",
    "temp_task_api",
    "temp_task_board",
    "temp_task_clear_api",
    "temp_task_detail_api",
    "temp_task_set_detail_api",
    "temp_task_sets_api",
    "toggle_check_shopping_item",
    "toggle_habit",
    "toggle_memo_favorite",
    "toggle_recurring_payment",
    "trash",
    "update_shopping_count",
]


CONTACT_HISTORY_PER_PAGE = 10


def contact_notification_recipients() -> list[str]:
    """お問い合わせ通知の宛先（管理者と開発用アドレス、重複なし）。"""
    admin_email: str = getattr(settings, "SECURITY_ALERT_EMAIL", "carbohydratepro@gmail.com")
    extra: list[str] = getattr(settings, "CONTACT_NOTIFICATION_EXTRA_EMAILS", [])
    return list(
        dict.fromkeys([admin_email, *(address.strip() for address in extra if address.strip())])
    )


@login_required
def contact(request: HttpRequest) -> HttpResponse:
    """問い合わせを受け付け本人の送信履歴を表示する。"""
    if request.method == "POST":
        form = ContactMessageForm(request.POST)
        if form.is_valid():
            contact_message = form.save(commit=False)
            contact_message.user = signed_in_user(request)
            contact_message.save()

            _notify_contact(request, contact_message)
            return redirect("contact")
        messages.error(request, "フォームに入力エラーがあります。")
    else:
        form = ContactMessageForm()

    search_query = request.GET.get("q", "").strip()
    inquiry_filter = request.GET.get("inquiry_type", "")
    if inquiry_filter not in dict(ContactMessage.INQUIRY_TYPE_CHOICES):
        inquiry_filter = ""

    user_messages = ContactMessage.objects.filter(user=request.user)
    latest_id = user_messages.order_by("-pk").values_list("pk", flat=True).first()
    has_any_history = latest_id is not None
    # Rotate after a successful send or login, without exposing the session ID to JS.
    draft_scope = salted_hmac(
        "contact.draft",
        f"{request.session.session_key}:{request.user.pk}:{latest_id}",
        algorithm="sha256",
    ).hexdigest()
    if search_query:
        user_messages = user_messages.filter(
            Q(subject__icontains=search_query) | Q(message__icontains=search_query)
        )
    if inquiry_filter:
        user_messages = user_messages.filter(inquiry_type=inquiry_filter)

    page_obj = Paginator(user_messages, CONTACT_HISTORY_PER_PAGE).get_page(request.GET.get("page"))
    filter_params = {
        key: value
        for key, value in (("q", search_query), ("inquiry_type", inquiry_filter))
        if value
    }

    context = {
        "form": form,
        "page_obj": page_obj,
        "draft_scope": draft_scope,
        "user_messages": page_obj.object_list,
        "has_any_history": has_any_history,
        "search_query": search_query,
        "inquiry_filter": inquiry_filter,
        "inquiry_choices": ContactMessage.INQUIRY_TYPE_CHOICES,
        "filter_querystring": urlencode(filter_params),
    }
    return render(request, "app/contact.html", context)


@login_required
def contact_detail(request: HttpRequest, contact_id: int) -> HttpResponse:
    """自分が送信したお問い合わせの全文と返信を表示する。"""
    contact_message = get_object_or_404(ContactMessage, id=contact_id, user=request.user)
    return render(request, "app/contact_detail.html", {"contact_message": contact_message})


def _notify_contact(request: HttpRequest, contact_message: ContactMessage) -> None:
    try:
        inquiry_type_display = contact_message.get_inquiry_type_display()
        subject = f"【お問い合わせ】{inquiry_type_display}: {contact_message.subject}"
        sent_at = timezone.localtime(contact_message.created_at, ZoneInfo("Asia/Tokyo"))
        message = f"""
新しいお問い合わせが届きました。

━━━━━━━━━━━━━━━━━━━━━━━━━━━━
【お問い合わせ情報】
━━━━━━━━━━━━━━━━━━━━━━━━━━━━

種類: {inquiry_type_display}
件名: {contact_message.subject}
送信者: {contact_message.user.email}
送信日時: {sent_at.strftime("%Y年%m月%d日 %H:%M:%S")}（日本時間）

━━━━━━━━━━━━━━━━━━━━━━━━━━━━
【お問い合わせ内容】
━━━━━━━━━━━━━━━━━━━━━━━━━━━━

{contact_message.message}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━

このメールは自動送信されています。
お問い合わせへの対応が完了したら、管理画面で「対応済み」にマークしてください。
"""
        delivered = send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=contact_notification_recipients(),
            fail_silently=False,
        )
        if delivered < 1:
            raise RuntimeError("Notification not accepted")
        messages.success(request, "お問い合わせを送信しました。ご連絡ありがとうございます。")
        logger.info("お問い合わせ通知を送信しました")
    except MAIL_ERRORS:
        logger.error("お問い合わせ通知に失敗しました")
        messages.warning(request, "お問い合わせは保存されましたが、メール送信に失敗しました。")
