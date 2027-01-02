"""予定とToDoの画面処理。"""

import json
from datetime import datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.timezone import get_current_timezone
from django.views.decorators.http import require_POST

from app.ordering import move_owned_item, next_sort_order
from app.panels import panel, private_data, with_list
from auth_app.models import CustomUser
from project.json_types import is_json_object
from project.request_types import SettingsRequest, signed_in_user

from ..deletion import archive_and_delete, archive_and_delete_queryset
from ..trash_views import restore_url
from . import selectors, services
from .forms import ExternalCalendarForm, TaskForm, TaskLabelForm
from .models import CalendarToken, ExternalCalendar, Task, TaskLabel, TempTaskItem, TempTaskSet
from .services import get_or_create_default_set


@login_required
@panel
def task_list(request: HttpRequest) -> HttpResponse:
    """タスク一覧表示"""
    owner = signed_in_user(request)
    view_mode = request.GET.get("view_mode", "month")
    target_date_str = request.GET.get("target_date", None)
    week_start = request.session.get("task_week_start", "sunday")

    if target_date_str:
        try:
            pattern = "%Y-%m-%d" if view_mode == "day" else "%Y-%m"
            target_date = datetime.strptime(target_date_str, pattern).replace(
                tzinfo=get_current_timezone()
            )
        except ValueError as exc:
            raise Http404 from exc
        if not 1900 <= target_date.year <= 9998:
            raise Http404
    else:
        if view_mode == "day":
            target_date = timezone.localtime()
        else:
            target_date = timezone.localtime().replace(
                day=1,
                hour=0,
                minute=0,
                second=0,
                microsecond=0,
            )
            view_mode = "month"

    if view_mode == "day":
        return _day_view(request, owner, target_date, week_start)
    return _month_view(request, owner, target_date, week_start)


def _day_view(
    request: HttpRequest, owner: CustomUser, target_date: datetime, week_start: str
) -> HttpResponse:
    day_start = datetime(
        target_date.year,
        target_date.month,
        target_date.day,
        0,
        0,
        0,
        tzinfo=get_current_timezone(),
    )
    day_end = datetime(
        target_date.year,
        target_date.month,
        target_date.day,
        23,
        59,
        59,
        999999,
        tzinfo=get_current_timezone(),
    )

    tasks_qs = selectors.get_day_view_tasks(owner, day_start, day_end)
    tasks_qs = tasks_qs.order_by("start_date", "priority")

    external_events = selectors.get_external_events(owner, day_start, day_end)
    day_items = list(tasks_qs) + external_events
    gantt_data = selectors.build_gantt_data(day_items, day_start, day_end)

    return render(
        request,
        "app/task/list.html",
        {
            "view_mode": "day",
            "tasks_count": len(day_items),
            "gantt_data": gantt_data,
            "target_date": target_date.strftime("%Y-%m-%d"),
            "target_date_display": target_date.strftime("%Y年%m月%d日"),
            "week_start": week_start,
        },
    )


def _month_view(
    request: HttpRequest, owner: CustomUser, target_date: datetime, week_start: str
) -> HttpResponse:
    # 月表示モード
    start_date = target_date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end_date = (start_date + timedelta(days=32)).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    ) - timedelta(microseconds=1)

    # カレンダーの前後週（最大7日分）を含むようにタスク取得範囲を拡張
    extended_start = start_date - timedelta(days=7)
    extended_end = end_date + timedelta(days=7)
    month_tasks = selectors.get_month_tasks(owner, extended_start, extended_end)
    external_events = selectors.get_external_events(owner, extended_start, extended_end)
    calendar_data, weekday_labels = selectors.build_calendar_data(
        month_tasks,
        target_date.year,
        target_date.month,
        week_start,
        external_events=external_events,
    )

    return render(
        request,
        "app/task/list.html",
        {
            "view_mode": "month",
            "target_month": target_date.strftime("%Y年%m月"),
            "default_target_date": target_date.strftime("%Y-%m"),
            "calendar_data": calendar_data,
            "weekday_labels": weekday_labels,
            "week_start": week_start,
        },
    )


@login_required
@with_list(task_list)
def create_task(request: HttpRequest) -> HttpResponse:
    """タスク新規作成"""
    owner = signed_in_user(request)
    if request.method == "POST":
        form = TaskForm(request.POST, user=owner)
        if form.is_valid():
            task = form.save(commit=False)
            task.user = owner
            task.save()

            if task.frequency:
                services.create_recurring_tasks(task)

            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"success": True})
            return redirect("task_list")
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"success": False, "errors": form.errors})
    else:
        form = TaskForm(user=owner)

    return render(request, "app/task/create_modal.html", {"form": form})


@login_required
@with_list(task_list)
def edit_task(request: HttpRequest, task_id: int) -> HttpResponse:
    """タスク編集"""
    owner = signed_in_user(request)
    task = get_object_or_404(Task, id=task_id, user=owner)

    if request.method == "POST":
        form = TaskForm(request.POST, instance=task, user=owner)
        if form.is_valid():
            updated_task = form.save()

            if updated_task.frequency:
                Task.objects.filter(parent_task=updated_task).delete()
                services.create_recurring_tasks(updated_task)

            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"success": True})
            return redirect("task_list")
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"success": False, "errors": form.errors})
    else:
        form = TaskForm(instance=task, user=owner)

    return render(
        request,
        "app/task/edit_modal.html",
        {
            "form": form,
            "task": task,
            "todo_sets": TempTaskSet.objects.filter(user=owner).only("id", "name"),
        },
    )


@login_required
@require_POST
@transaction.atomic
def copy_task_to_board(request: HttpRequest, task_id: int) -> JsonResponse:
    """保存済みの予定名だけを本人のToDoリストへ複製する。"""
    owner = signed_in_user(request)
    task = get_object_or_404(Task, pk=task_id, user=owner)
    value = request.POST.get("set_id")
    if value == "default":
        target = get_or_create_default_set(owner)
    elif value and value.isascii() and value.isdigit() and len(value) <= 18:
        target = get_object_or_404(TempTaskSet, pk=int(value), user=owner)
    else:
        return JsonResponse({"error": "追加先を選択してください。"}, status=400)
    order = TempTaskItem.objects.filter(user=owner, task_set=target).count()
    TempTaskItem.objects.create(
        user=owner,
        task_set=target,
        title=task.title,
        status="todo",
        order=order,
    )
    return JsonResponse({"success": True, "set_name": target.name}, status=201)


@login_required
@with_list(task_list)
def delete_task(request: HttpRequest, task_id: int) -> HttpResponse:
    """タスク削除"""
    owner = signed_in_user(request)

    task = get_object_or_404(Task, id=task_id, user=owner)

    if request.method == "POST":
        archive_and_delete(task, owner)
        if request.headers.get("X-App-View") == "1":
            return JsonResponse({"success": True})
        messages.success(request, "予定を削除しました。ごみ箱から元に戻せます。")
        return redirect("task_list")

    return redirect("task_list")


@login_required
@private_data
def get_day_tasks(request: HttpRequest, date: str) -> JsonResponse:
    """指定日のタスクを取得（API）"""
    owner = signed_in_user(request)
    try:
        day_start = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=get_current_timezone())
    except ValueError:
        return JsonResponse({"success": False, "error": "日付を確認してください。"})
    if not 1900 <= day_start.year <= 9998:
        return JsonResponse({"success": False, "error": "日付を確認してください。"})
    day_end = day_start.replace(hour=23, minute=59, second=59, microsecond=999999)
    tasks = selectors.get_day_view_tasks(owner, day_start, day_end).order_by("start_date")
    tasks_data = selectors.build_task_api_json(tasks)
    external_events = selectors.get_external_events(owner, day_start, day_end)
    tasks_data.extend(selectors.build_external_api_json(external_events))
    return JsonResponse({"success": True, "tasks": tasks_data})


@login_required
@panel
def temp_task_board(request: HttpRequest) -> HttpResponse:
    """一時タスク管理ボード"""
    owner = signed_in_user(request)
    default = get_or_create_default_set(owner)
    sets = list(TempTaskSet.objects.filter(user=owner).values("id", "name", "order"))
    preferred = request.GET.get("set") or request.headers.get("X-Task-Set", "")
    selected = next((item["id"] for item in sets if str(item["id"]) == preferred), default.pk)
    tasks = list(
        TempTaskItem.objects.filter(user=owner, task_set_id=selected).values(
            "id", "title", "status", "order"
        )
    )
    return render(
        request,
        "app/task/board.html",
        {
            "initial_board": {"sets": sets, "selected": selected, "tasks": tasks},
        },
    )


def _read_task_body(request: HttpRequest) -> dict[str, object] | None:
    try:
        body: object = json.loads(request.body)
    except ValueError, RecursionError:
        return None
    return body if is_json_object(body) else None


def _invalid_text(value: str) -> bool:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return True
    return "\x00" in value


def _set_name(request: HttpRequest) -> str | JsonResponse:
    body = _read_task_body(request)
    raw = body.get("name", "") if body is not None else None
    if not isinstance(raw, str) or _invalid_text(raw):
        return JsonResponse({"error": "不正なリクエストです"}, status=400)
    name = raw.strip()
    if not name:
        return JsonResponse({"error": "セット名は必須です"}, status=400)
    if len(name) > 50:
        return JsonResponse({"error": "セット名は50文字以内にしてください"}, status=400)
    return name


def _task_title(raw: object) -> str | JsonResponse:
    if not isinstance(raw, str) or not raw.strip():
        return JsonResponse({"error": "タイトルは必須です"}, status=400)
    title = raw.strip()
    if len(title) > 200 or _invalid_text(title):
        return JsonResponse({"error": "タイトルは200文字以内で入力してください"}, status=400)
    return title


def _set_id(raw: object) -> int | None:
    if isinstance(raw, str) and raw.isascii() and raw.isdigit() and len(raw) <= 19:
        raw = int(raw)
    if isinstance(raw, bool) or not isinstance(raw, int) or not 0 < raw < 2**63:
        return None
    return raw


def _invalid_set() -> JsonResponse:
    return JsonResponse({"error": "対象のセットを確認してください"}, status=400)


@login_required
@private_data
def temp_task_sets_api(request: HttpRequest) -> JsonResponse:
    """一時タスクセット一覧取得・新規作成 API"""
    owner = signed_in_user(request)
    if request.method == "GET":
        get_or_create_default_set(owner)
        sets = TempTaskSet.objects.filter(user=owner)
        data = [{"id": s.id, "name": s.name, "order": s.order} for s in sets]
        return JsonResponse({"sets": data})

    if request.method == "POST":
        name = _set_name(request)
        if isinstance(name, JsonResponse):
            return name

        order = TempTaskSet.objects.filter(user=owner).count()
        task_set = TempTaskSet.objects.create(user=owner, name=name, order=order)
        return JsonResponse(
            {"id": task_set.id, "name": task_set.name, "order": task_set.order}, status=201
        )

    return JsonResponse({"error": "メソッドが許可されていません"}, status=405)


@login_required
def temp_task_set_detail_api(request: HttpRequest, set_id: int) -> JsonResponse:
    """一時タスクセット更新・削除 API"""
    owner = signed_in_user(request)

    task_set = get_object_or_404(TempTaskSet, id=set_id, user=owner)

    if request.method == "PUT":
        name = _set_name(request)
        if isinstance(name, JsonResponse):
            return name

        task_set.name = name
        task_set.save()
        return JsonResponse({"id": task_set.id, "name": task_set.name, "order": task_set.order})

    if request.method == "DELETE":
        # 最後の1セットは削除不可
        if TempTaskSet.objects.filter(user=owner).count() <= 1:
            return JsonResponse({"error": "最後のセットは削除できません"}, status=400)
        deleted_item = archive_and_delete(task_set, owner)
        return JsonResponse(
            {
                "success": True,
                "restore_url": restore_url(deleted_item),
            }
        )

    return JsonResponse({"error": "メソッドが許可されていません"}, status=405)


@login_required
@private_data
def temp_task_api(request: HttpRequest) -> JsonResponse:
    """一時タスク一覧取得・新規作成 API"""
    if request.method == "GET":
        set_id = request.GET.get("set_id")
        qs = TempTaskItem.objects.filter(user=request.user)
        if set_id:
            checked_id = _set_id(set_id)
            if checked_id is None:
                return _invalid_set()
            qs = qs.filter(task_set_id=checked_id)
        data = list(qs.values("id", "title", "status", "order", "task_set_id"))
        return JsonResponse({"tasks": data})

    if request.method == "POST":
        return _create_temp_task(request)
    return JsonResponse({"error": "メソッドが許可されていません"}, status=405)


def _create_temp_task(request: HttpRequest) -> JsonResponse:
    body = _read_task_body(request)
    if body is None:
        return JsonResponse({"error": "不正なリクエストです"}, status=400)

    title = _task_title(body.get("title"))
    if isinstance(title, JsonResponse):
        return title
    status = body.get("status", "todo")
    if not isinstance(status, str) or status not in ("todo", "doing", "done"):
        return JsonResponse({"error": "不正なステータスです"}, status=400)

    task_set = None
    if "set_id" in body:
        set_id = _set_id(body["set_id"])
        if set_id is None:
            return _invalid_set()
        task_set = get_object_or_404(TempTaskSet, id=set_id, user=request.user)

    order = TempTaskItem.objects.filter(user=request.user, task_set=task_set).count()
    task = TempTaskItem.objects.create(
        user=request.user, task_set=task_set, title=title, status=status, order=order
    )
    return JsonResponse(
        {"id": task.id, "title": task.title, "status": task.status, "order": task.order},
        status=201,
    )


@login_required
def temp_task_detail_api(request: HttpRequest, task_id: int) -> JsonResponse:
    """一時タスク更新・削除 API"""
    owner = signed_in_user(request)

    task = get_object_or_404(TempTaskItem, id=task_id, user=owner)

    if request.method == "PUT":
        body = _read_task_body(request)
        if body is None:
            return JsonResponse({"error": "不正なリクエストです"}, status=400)

        if "title" in body:
            title = _task_title(body["title"])
            if isinstance(title, JsonResponse):
                return title
            task.title = title

        if "status" in body:
            status = body["status"]
            if not isinstance(status, str) or status not in ("todo", "doing", "done"):
                return JsonResponse({"error": "不正なステータスです"}, status=400)
            task.status = status

        task.save()
        return JsonResponse(
            {"id": task.id, "title": task.title, "status": task.status, "order": task.order}
        )

    if request.method == "DELETE":
        deleted_item = archive_and_delete(task, owner)
        return JsonResponse(
            {
                "success": True,
                "restore_url": restore_url(deleted_item),
            }
        )

    return JsonResponse({"error": "メソッドが許可されていません"}, status=405)


@login_required
def temp_task_clear_api(request: HttpRequest) -> JsonResponse:
    """一時タスク全削除 API（現在のセットのみ）"""
    owner = signed_in_user(request)

    if request.method == "DELETE":
        # セット指定のない旧クライアントでは未分類の項目だけが対象。
        body = _read_task_body(request) if request.body else {}
        if body is None or set(body) - {"set_id"}:
            return _invalid_set()
        set_id = _set_id(body.get("set_id"))
        if "set_id" in body and set_id is None:
            return _invalid_set()
        qs = TempTaskItem.objects.filter(user=owner, task_set_id=set_id)
        deleted_count = archive_and_delete_queryset(qs, owner)
        return JsonResponse({"success": True, "deleted": deleted_count})
    return JsonResponse({"error": "メソッドが許可されていません"}, status=405)


def _edit_labels(request: SettingsRequest, owner: CustomUser) -> HttpResponse | None:
    if "create_label" in request.POST:
        form = TaskLabelForm(request.POST)
        if form.is_valid():
            label = form.save(commit=False)
            label.user = owner
            label.sort_order = next_sort_order(TaskLabel, owner)
            label.save()
            request.settings_saved = True
            messages.success(request, "ラベルを作成しました。")
            return redirect("task_settings")

    elif "edit_label" in request.POST:
        label_id = request.POST.get("label_id")
        label = get_object_or_404(TaskLabel, id=label_id, user=owner)
        form = TaskLabelForm(request.POST, instance=label)
        if form.is_valid():
            form.save()
            request.settings_saved = True
            messages.success(request, "ラベルを更新しました。")
            return redirect("task_settings")

    elif "delete_label" in request.POST:
        label_id = request.POST.get("label_id")
        label = get_object_or_404(TaskLabel, id=label_id, user=owner)
        label.delete()
        request.settings_saved = True
        messages.success(request, "ラベルを削除しました。")
        return redirect("task_settings")

    elif "move_label" in request.POST:
        label = get_object_or_404(
            TaskLabel,
            id=request.POST.get("label_id"),
            user=owner,
        )
        request.settings_saved = move_owned_item(
            TaskLabel,
            owner,
            label.pk,
            request.POST.get("direction", ""),
        )
        return redirect("task_settings")

    elif "set_default_label" in request.POST:
        label = get_object_or_404(
            TaskLabel,
            id=request.POST.get("label_id"),
            user=owner,
        )
        with transaction.atomic():
            TaskLabel.objects.select_for_update().filter(user=owner).update(is_default=False)
            label.is_default = True
            label.save(update_fields=["is_default"])
            request.settings_saved = True
        messages.success(request, f"「{label.name}」を既定のラベルにしました。")
        return redirect("task_settings")

    return None


def _calendar_preferences(request: SettingsRequest, owner: CustomUser) -> HttpResponse | None:
    if "update_week_start" in request.POST:
        selected = request.POST.get("week_start", "sunday")
        if selected in ["sunday", "monday"]:
            request.session["task_week_start"] = selected
            request.settings_saved = True
            messages.success(request, "週の開始曜日を更新しました。")
        else:
            messages.error(request, "不正な入力です。")
        return redirect("task_settings")

    if "regenerate_calendar_token" in request.POST:
        calendar_token, _ = CalendarToken.objects.get_or_create(user=owner)
        calendar_token.regenerate()
        request.settings_saved = True
        messages.success(request, "カレンダー配信URLを再生成しました。以前のURLは無効になります。")
        return redirect("task_settings")

    return None


def _edit_subscriptions(request: SettingsRequest, owner: CustomUser) -> HttpResponse | None:
    if "add_external_calendar" in request.POST:
        form = ExternalCalendarForm(request.POST)
        if form.is_valid():
            external_calendar = form.save(commit=False)
            external_calendar.user = owner
            try:
                with transaction.atomic():
                    external_calendar.save()
                    request.settings_saved = True
            except IntegrityError:
                messages.error(request, "このURLの外部カレンダーは既に登録されています。")
                return redirect("task_settings")
            success, sync_message = services.sync_external_calendar_safe(external_calendar)
            if success:
                messages.success(request, f"外部カレンダーを追加しました。{sync_message}")
            else:
                messages.warning(
                    request,
                    f"外部カレンダーを追加しましたが、同期に失敗しました: {sync_message}",
                )
        else:
            first_error = next(iter(form.errors.values()))[0]
            messages.error(request, f"外部カレンダーを追加できませんでした: {first_error}")
        return redirect("task_settings")

    if "sync_external_calendar" in request.POST:
        external_calendar = get_object_or_404(
            ExternalCalendar,
            id=request.POST.get("external_calendar_id"),
            user=owner,
        )
        success, sync_message = services.sync_external_calendar_safe(external_calendar)
        if success:
            messages.success(request, f"「{external_calendar.name}」を同期しました。{sync_message}")
        else:
            messages.error(
                request, f"「{external_calendar.name}」の同期に失敗しました: {sync_message}"
            )
        return redirect("task_settings")

    if "delete_external_calendar" in request.POST:
        external_calendar = get_object_or_404(
            ExternalCalendar,
            id=request.POST.get("external_calendar_id"),
            user=owner,
        )
        external_calendar.delete()
        request.settings_saved = True
        messages.success(request, f"外部カレンダー「{external_calendar.name}」を削除しました。")
        return redirect("task_settings")

    return None


@login_required
def task_settings(request: SettingsRequest) -> HttpResponse:
    """タスク設定画面（ラベル管理・週の開始曜日設定）"""
    owner = signed_in_user(request)
    labels = selectors.get_labels(owner)
    current_week_start = request.session.get("task_week_start", "sunday")

    if request.method == "POST":
        if any(
            name in request.POST
            for name in (
                "create_label",
                "edit_label",
                "delete_label",
                "move_label",
                "set_default_label",
            )
        ):
            response = _edit_labels(request, owner)
        elif "update_week_start" in request.POST or "regenerate_calendar_token" in request.POST:
            response = _calendar_preferences(request, owner)
        else:
            response = _edit_subscriptions(request, owner)
        if response is not None:
            return response

    calendar_token, _ = CalendarToken.objects.get_or_create(user=owner)
    calendar_feed_url = request.build_absolute_uri(
        reverse("calendar_feed", kwargs={"token": calendar_token.token})
    )

    return render(
        request,
        "app/task/settings.html",
        {
            "labels": labels,
            "current_week_start": current_week_start,
            "calendar_feed_url": calendar_feed_url,
            "external_calendars": ExternalCalendar.objects.filter(user=owner),
            "external_calendar_form": ExternalCalendarForm(),
        },
    )


def calendar_feed(request: HttpRequest, token: str) -> HttpResponse:
    """ICSカレンダーフィードを配信する（トークンURLを知っている人のみアクセス可能）。"""
    calendar_token = get_object_or_404(CalendarToken, token=token)
    content = services.build_calendar_feed(calendar_token.user)
    response = HttpResponse(content, content_type="text/calendar; charset=utf-8")
    response["Cache-Control"] = "private, no-store"
    return response
