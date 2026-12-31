import json
from datetime import datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.utils.timezone import make_aware

from django.db import IntegrityError, transaction

from app.ordering import move_owned_item, next_sort_order

from app.panels import panel, private_data, with_list

from .forms import ExternalCalendarForm, TaskForm, TaskLabelForm
from .models import CalendarToken, ExternalCalendar, Task, TaskLabel, TempTaskItem, TempTaskSet
from . import selectors, services


@login_required
@panel
def task_list(request: HttpRequest) -> HttpResponse:
    """タスク一覧表示"""
    view_mode = request.GET.get('view_mode', 'month')
    target_date_str = request.GET.get('target_date', None)
    week_start = request.session.get('task_week_start', 'sunday')

    if target_date_str:
        try:
            pattern = '%Y-%m-%d' if view_mode == 'day' else '%Y-%m'
            target_date = make_aware(datetime.strptime(target_date_str, pattern))
        except ValueError as exc:
            raise Http404 from exc
        if not 1900 <= target_date.year <= 9998:
            raise Http404
    else:
        if view_mode == 'day':
            target_date = timezone.localtime()
        else:
            target_date = timezone.localtime().replace(
                day=1,
                hour=0,
                minute=0,
                second=0,
                microsecond=0,
            )
            view_mode = 'month'

    if view_mode == 'day':
        day_start = make_aware(datetime(target_date.year, target_date.month, target_date.day, 0, 0, 0))
        day_end = make_aware(datetime(target_date.year, target_date.month, target_date.day, 23, 59, 59))

        tasks_qs = selectors.get_day_view_tasks(request.user, day_start, day_end)
        tasks_qs = tasks_qs.order_by('start_date', 'priority')

        external_events = selectors.get_external_events(request.user, day_start, day_end)
        day_items = list(tasks_qs) + external_events
        gantt_data = selectors.build_gantt_data(day_items, day_start, day_end)

        return render(request, 'app/task/list.html', {
            'view_mode': 'day',
            'tasks_count': len(day_items),
            'gantt_data': gantt_data,
            'target_date': target_date.strftime('%Y-%m-%d'),
            'target_date_display': target_date.strftime('%Y年%m月%d日'),
            'week_start': week_start,
        })

    # 月表示モード
    start_date = target_date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end_date = (start_date + timedelta(days=32)).replace(day=1, hour=0, minute=0, second=0, microsecond=0) - timedelta(microseconds=1)

    # カレンダーの前後週（最大7日分）を含むようにタスク取得範囲を拡張
    extended_start = start_date - timedelta(days=7)
    extended_end = end_date + timedelta(days=7)
    month_tasks = selectors.get_month_tasks(request.user, extended_start, extended_end)
    external_events = selectors.get_external_events(request.user, extended_start, extended_end)
    calendar_data, weekday_labels = selectors.build_calendar_data(
        month_tasks, target_date.year, target_date.month, week_start,
        external_events=external_events,
    )

    return render(request, 'app/task/list.html', {
        'view_mode': 'month',
        'target_month': target_date.strftime('%Y年%m月'),
        'default_target_date': target_date.strftime('%Y-%m'),
        'calendar_data': calendar_data,
        'weekday_labels': weekday_labels,
        'week_start': week_start,
    })


@login_required
@with_list(task_list)
def create_task(request: HttpRequest) -> HttpResponse:
    """タスク新規作成"""
    if request.method == 'POST':
        form = TaskForm(request.POST, user=request.user)
        if form.is_valid():
            task = form.save(commit=False)
            task.user = request.user
            task.save()

            if task.frequency and task.frequency != '':
                services.create_recurring_tasks(task)

            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': True})
            return redirect('task_list')
        else:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': False, 'errors': form.errors})
    else:
        form = TaskForm(user=request.user)

    return render(request, 'app/task/create_modal.html', {'form': form})


@login_required
@with_list(task_list)
def edit_task(request: HttpRequest, task_id: int) -> HttpResponse:
    """タスク編集"""
    task = get_object_or_404(Task, id=task_id, user=request.user)

    if request.method == 'POST':
        form = TaskForm(request.POST, instance=task, user=request.user)
        if form.is_valid():
            updated_task = form.save()

            if updated_task.frequency and updated_task.frequency != '':
                Task.objects.filter(parent_task=updated_task).delete()
                services.create_recurring_tasks(updated_task)

            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': True})
            return redirect('task_list')
        else:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': False, 'errors': form.errors})
    else:
        form = TaskForm(instance=task, user=request.user)

    return render(request, 'app/task/edit_modal.html', {
        'form': form, 'task': task,
        'todo_sets': TempTaskSet.objects.filter(user=request.user).only('id', 'name'),
    })


@login_required
@require_POST
@transaction.atomic
def copy_task_to_board(request: HttpRequest, task_id: int) -> JsonResponse:
    """保存済みの予定名だけを本人のToDoリストへ複製する。"""
    task = get_object_or_404(Task, pk=task_id, user=request.user)
    value = request.POST.get('set_id')
    if value == 'default':
        target = _get_or_create_default_set(request.user)
    elif value and value.isascii() and value.isdigit() and len(value) <= 18:
        target = get_object_or_404(TempTaskSet, pk=int(value), user=request.user)
    else:
        return JsonResponse({'error': '追加先を選択してください。'}, status=400)
    order = TempTaskItem.objects.filter(user=request.user, task_set=target).count()
    TempTaskItem.objects.create(
        user=request.user, task_set=target, title=task.title, status='todo', order=order,
    )
    return JsonResponse({'success': True, 'set_name': target.name}, status=201)


@login_required
@with_list(task_list)
def delete_task(request: HttpRequest, task_id: int) -> HttpResponse:
    """タスク削除"""
    from ..deletion import archive_and_delete

    task = get_object_or_404(Task, id=task_id, user=request.user)

    if request.method == 'POST':
        archive_and_delete(task, request.user)
        if request.headers.get('X-App-View') == '1':
            return JsonResponse({'success': True})
        messages.success(request, '予定を削除しました。ごみ箱から元に戻せます。')
        return redirect('task_list')

    return redirect('task_list')


@login_required
@private_data
def get_day_tasks(request: HttpRequest, date: str) -> JsonResponse:
    """指定日のタスクを取得（API）"""
    try:
        target_date = datetime.strptime(date, '%Y-%m-%d')
        day_start = make_aware(datetime(target_date.year, target_date.month, target_date.day, 0, 0, 0))
        day_end = make_aware(datetime(target_date.year, target_date.month, target_date.day, 23, 59, 59))

        tasks = selectors.get_day_view_tasks(request.user, day_start, day_end).order_by('start_date')
        tasks_data = selectors.build_task_api_json(tasks)
        external_events = selectors.get_external_events(request.user, day_start, day_end)
        tasks_data.extend(selectors.build_external_api_json(external_events))

        return JsonResponse({'success': True, 'tasks': tasks_data})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)})


@login_required
@panel
def temp_task_board(request: HttpRequest) -> HttpResponse:
    """一時タスク管理ボード"""
    default = _get_or_create_default_set(request.user)
    sets = list(TempTaskSet.objects.filter(user=request.user).values('id', 'name', 'order'))
    preferred = request.GET.get('set') or request.headers.get('X-Task-Set', '')
    selected = next((item['id'] for item in sets if str(item['id']) == preferred), default.pk)
    tasks = list(TempTaskItem.objects.filter(user=request.user, task_set_id=selected)
                 .values('id', 'title', 'status', 'order'))
    return render(request, 'app/task/board.html', {
        'initial_board': {'sets': sets, 'selected': selected, 'tasks': tasks},
    })


def _get_or_create_default_set(user: object) -> 'TempTaskSet':
    """デフォルトセットを取得または作成し、未割り当てタスクをそこへ移す"""
    first_set = TempTaskSet.objects.filter(user=user).first()
    if first_set is None:
        first_set = TempTaskSet.objects.create(user=user, name='デフォルト', order=0)
    # 既存の未割り当てタスクを最初のセットへ移す
    TempTaskItem.objects.filter(user=user, task_set__isnull=True).update(task_set=first_set)
    return first_set


@login_required
@private_data
def temp_task_sets_api(request: HttpRequest) -> JsonResponse:
    """一時タスクセット一覧取得・新規作成 API"""
    if request.method == 'GET':
        _get_or_create_default_set(request.user)
        sets = TempTaskSet.objects.filter(user=request.user)
        data = [{'id': s.id, 'name': s.name, 'order': s.order} for s in sets]
        return JsonResponse({'sets': data})

    if request.method == 'POST':
        try:
            body = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({'error': '不正なリクエストです'}, status=400)

        name = body.get('name', '').strip()
        if not name:
            return JsonResponse({'error': 'セット名は必須です'}, status=400)
        if len(name) > 50:
            return JsonResponse({'error': 'セット名は50文字以内にしてください'}, status=400)

        order = TempTaskSet.objects.filter(user=request.user).count()
        task_set = TempTaskSet.objects.create(user=request.user, name=name, order=order)
        return JsonResponse({'id': task_set.id, 'name': task_set.name, 'order': task_set.order}, status=201)

    return JsonResponse({'error': 'メソッドが許可されていません'}, status=405)


@login_required
def temp_task_set_detail_api(request: HttpRequest, set_id: int) -> JsonResponse:
    """一時タスクセット更新・削除 API"""
    from ..deletion import archive_and_delete
    from ..trash_views import restore_url

    task_set = get_object_or_404(TempTaskSet, id=set_id, user=request.user)

    if request.method == 'PUT':
        try:
            body = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({'error': '不正なリクエストです'}, status=400)

        name = body.get('name', '').strip()
        if not name:
            return JsonResponse({'error': 'セット名は必須です'}, status=400)
        if len(name) > 50:
            return JsonResponse({'error': 'セット名は50文字以内にしてください'}, status=400)

        task_set.name = name
        task_set.save()
        return JsonResponse({'id': task_set.id, 'name': task_set.name, 'order': task_set.order})

    if request.method == 'DELETE':
        # 最後の1セットは削除不可
        if TempTaskSet.objects.filter(user=request.user).count() <= 1:
            return JsonResponse({'error': '最後のセットは削除できません'}, status=400)
        deleted_item = archive_and_delete(task_set, request.user)
        return JsonResponse({
            'success': True,
            'restore_url': restore_url(deleted_item),
        })

    return JsonResponse({'error': 'メソッドが許可されていません'}, status=405)


@login_required
@private_data
def temp_task_api(request: HttpRequest) -> JsonResponse:
    """一時タスク一覧取得・新規作成 API"""
    if request.method == 'GET':
        set_id = request.GET.get('set_id')
        qs = TempTaskItem.objects.filter(user=request.user)
        if set_id:
            qs = qs.filter(task_set_id=set_id)
        data = list(qs.values('id', 'title', 'status', 'order', 'task_set_id'))
        return JsonResponse({'tasks': data})

    if request.method == 'POST':
        try:
            body = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({'error': '不正なリクエストです'}, status=400)

        title = body.get('title', '').strip()
        status = body.get('status', 'todo')
        set_id = body.get('set_id')

        if not title:
            return JsonResponse({'error': 'タイトルは必須です'}, status=400)
        if status not in ('todo', 'doing', 'done'):
            return JsonResponse({'error': '不正なステータスです'}, status=400)

        task_set = None
        if set_id:
            task_set = get_object_or_404(TempTaskSet, id=set_id, user=request.user)

        order = TempTaskItem.objects.filter(user=request.user, task_set=task_set).count()
        task = TempTaskItem.objects.create(user=request.user, task_set=task_set, title=title, status=status, order=order)
        return JsonResponse({'id': task.id, 'title': task.title, 'status': task.status, 'order': task.order}, status=201)

    return JsonResponse({'error': 'メソッドが許可されていません'}, status=405)


@login_required
def temp_task_detail_api(request: HttpRequest, task_id: int) -> JsonResponse:
    """一時タスク更新・削除 API"""
    from ..deletion import archive_and_delete
    from ..trash_views import restore_url

    task = get_object_or_404(TempTaskItem, id=task_id, user=request.user)

    if request.method == 'PUT':
        try:
            body = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({'error': '不正なリクエストです'}, status=400)

        if 'title' in body:
            title = body['title'].strip()
            if not title:
                return JsonResponse({'error': 'タイトルは必須です'}, status=400)
            task.title = title

        if 'status' in body:
            status = body['status']
            if status not in ('todo', 'doing', 'done'):
                return JsonResponse({'error': '不正なステータスです'}, status=400)
            task.status = status

        task.save()
        return JsonResponse({'id': task.id, 'title': task.title, 'status': task.status, 'order': task.order})

    if request.method == 'DELETE':
        deleted_item = archive_and_delete(task, request.user)
        return JsonResponse({
            'success': True,
            'restore_url': restore_url(deleted_item),
        })

    return JsonResponse({'error': 'メソッドが許可されていません'}, status=405)


@login_required
def temp_task_clear_api(request: HttpRequest) -> JsonResponse:
    """一時タスク全削除 API（現在のセットのみ）"""
    from ..deletion import archive_and_delete_queryset

    if request.method == 'DELETE':
        try:
            body = json.loads(request.body)
            set_id = body.get('set_id')
        except (json.JSONDecodeError, AttributeError):
            set_id = None

        qs = TempTaskItem.objects.filter(user=request.user)
        if set_id:
            qs = qs.filter(task_set_id=set_id)
        deleted_count = archive_and_delete_queryset(qs, request.user)
        return JsonResponse({'success': True, 'deleted': deleted_count})
    return JsonResponse({'error': 'メソッドが許可されていません'}, status=405)


@login_required
def task_settings(request: HttpRequest) -> HttpResponse:
    """タスク設定画面（ラベル管理・週の開始曜日設定）"""
    labels = selectors.get_labels(request.user)
    current_week_start = request.session.get('task_week_start', 'sunday')

    if request.method == 'POST':
        if 'create_label' in request.POST:
            form = TaskLabelForm(request.POST)
            if form.is_valid():
                label = form.save(commit=False)
                label.user = request.user
                label.sort_order = next_sort_order(TaskLabel, request.user)
                label.save()
                request.settings_saved = True
                messages.success(request, 'ラベルを作成しました。')
                return redirect('task_settings')

        elif 'edit_label' in request.POST:
            label_id = request.POST.get('label_id')
            label = get_object_or_404(TaskLabel, id=label_id, user=request.user)
            form = TaskLabelForm(request.POST, instance=label)
            if form.is_valid():
                form.save()
                request.settings_saved = True
                messages.success(request, 'ラベルを更新しました。')
                return redirect('task_settings')

        elif 'delete_label' in request.POST:
            label_id = request.POST.get('label_id')
            label = get_object_or_404(TaskLabel, id=label_id, user=request.user)
            label.delete()
            request.settings_saved = True
            messages.success(request, 'ラベルを削除しました。')
            return redirect('task_settings')

        elif 'move_label' in request.POST:
            label = get_object_or_404(
                TaskLabel,
                id=request.POST.get('label_id'),
                user=request.user,
            )
            request.settings_saved = move_owned_item(
                TaskLabel,
                request.user,
                label.pk,
                request.POST.get('direction', ''),
            )
            return redirect('task_settings')

        elif 'set_default_label' in request.POST:
            label = get_object_or_404(
                TaskLabel,
                id=request.POST.get('label_id'),
                user=request.user,
            )
            with transaction.atomic():
                TaskLabel.objects.select_for_update().filter(user=request.user).update(
                    is_default=False
                )
                label.is_default = True
                label.save(update_fields=['is_default'])
                request.settings_saved = True
            messages.success(request, f'「{label.name}」を既定のラベルにしました。')
            return redirect('task_settings')

        elif 'update_week_start' in request.POST:
            selected = request.POST.get('week_start', 'sunday')
            if selected in ['sunday', 'monday']:
                request.session['task_week_start'] = selected
                request.settings_saved = True
                messages.success(request, '週の開始曜日を更新しました。')
            else:
                messages.error(request, '不正な入力です。')
            return redirect('task_settings')

        elif 'regenerate_calendar_token' in request.POST:
            calendar_token, _ = CalendarToken.objects.get_or_create(user=request.user)
            calendar_token.regenerate()
            request.settings_saved = True
            messages.success(request, 'カレンダー配信URLを再生成しました。以前のURLは無効になります。')
            return redirect('task_settings')

        elif 'add_external_calendar' in request.POST:
            form = ExternalCalendarForm(request.POST)
            if form.is_valid():
                external_calendar = form.save(commit=False)
                external_calendar.user = request.user
                try:
                    with transaction.atomic():
                        external_calendar.save()
                        request.settings_saved = True
                except IntegrityError:
                    messages.error(request, 'このURLの外部カレンダーは既に登録されています。')
                    return redirect('task_settings')
                success, sync_message = services.sync_external_calendar_safe(external_calendar)
                if success:
                    messages.success(request, f'外部カレンダーを追加しました。{sync_message}')
                else:
                    messages.warning(request, f'外部カレンダーを追加しましたが、同期に失敗しました: {sync_message}')
            else:
                first_error = next(iter(form.errors.values()))[0]
                messages.error(request, f'外部カレンダーを追加できませんでした: {first_error}')
            return redirect('task_settings')

        elif 'sync_external_calendar' in request.POST:
            external_calendar = get_object_or_404(
                ExternalCalendar,
                id=request.POST.get('external_calendar_id'),
                user=request.user,
            )
            success, sync_message = services.sync_external_calendar_safe(external_calendar)
            if success:
                messages.success(request, f'「{external_calendar.name}」を同期しました。{sync_message}')
            else:
                messages.error(request, f'「{external_calendar.name}」の同期に失敗しました: {sync_message}')
            return redirect('task_settings')

        elif 'delete_external_calendar' in request.POST:
            external_calendar = get_object_or_404(
                ExternalCalendar,
                id=request.POST.get('external_calendar_id'),
                user=request.user,
            )
            external_calendar.delete()
            request.settings_saved = True
            messages.success(request, f'外部カレンダー「{external_calendar.name}」を削除しました。')
            return redirect('task_settings')

    calendar_token, _ = CalendarToken.objects.get_or_create(user=request.user)
    calendar_feed_url = request.build_absolute_uri(
        reverse('calendar_feed', kwargs={'token': calendar_token.token})
    )

    return render(request, 'app/task/settings.html', {
        'labels': labels,
        'current_week_start': current_week_start,
        'calendar_feed_url': calendar_feed_url,
        'external_calendars': ExternalCalendar.objects.filter(user=request.user),
        'external_calendar_form': ExternalCalendarForm(),
    })


def calendar_feed(request: HttpRequest, token: str) -> HttpResponse:
    """ICSカレンダーフィードを配信する（トークンURLを知っている人のみアクセス可能）。"""
    calendar_token = get_object_or_404(CalendarToken, token=token)
    content = services.build_calendar_feed(calendar_token.user)
    response = HttpResponse(content, content_type='text/calendar; charset=utf-8')
    response['Cache-Control'] = 'private, no-store'
    return response
