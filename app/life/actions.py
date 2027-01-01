"""Authenticated commands from the app bar and the home cards."""
from datetime import datetime, time, timedelta
from urllib.parse import urlencode
import secrets

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import HttpRequest, JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.middleware.csrf import get_token
from django.views.decorators.http import require_GET, require_POST

from app.cooking.models import CookingDish
from app.diagrams.models import Diagram
from app.expenses.models import Category, PaymentMethod, Transaction
from app.habit.models import Habit, HabitRecord
from app.memo.models import Memo, MemoType
from app.models import JournalEntry, MealPlan, QuickTemplate
from app.memo.services import ensure_default_memo_types
from app.panels import private_data
from .delivery import deliver, session_scope
from app.shopping.models import ShoppingItem
from app.task.models import Task, TaskLabel, TempTaskItem
from app.task.selectors import get_day_view_tasks
from app.task.views import _get_or_create_default_set

INVALID = '対象が見つかりません。画面を更新してください。'


def error(message: str, status: int = 400) -> JsonResponse:
    return JsonResponse({'error': message}, status=status)


def search(request: HttpRequest) -> JsonResponse:
    restored = request.POST.get('restore')
    saved = request.session.get('life_search', {})
    if restored:
        if (saved.get('token') != restored or saved.get('user') != request.user.pk or
                saved.get('until', 0) < timezone.now().timestamp()):
            return JsonResponse({'expired': True})
        params = saved['params']
    else:
        params = {key:request.POST.get(key, '').strip() for key in ('q','group','day','folder')}
    term = params['q']
    focus = request.POST.get('more') or params['group']
    folder = params['folder']
    day = params['day']
    try:
        offset = int(request.POST.get('offset') or 0)
        if not 0 <= offset <= 1000000 or len(focus) > 20:
            raise ValueError
        if folder and not 0 < int(folder) < 2**63:
            raise ValueError
        if day:
            day = datetime.strptime(day,'%Y-%m-%d').date()
            if not 1900 <= day.year <= 9998:
                raise ValueError
    except (ValueError, OverflowError):
        return error('絞り込み条件を確認してください。')
    more = []
    if not 1 <= len(term) <= 80 or '\x00' in term:
        return error('検索語は1〜80文字で入力してください。')
    user = request.user
    results = []

    def add(group, rows, link, text=lambda obj: obj.title):
        if focus and focus != group:
            return
        if folder and group != 'メモ':
            return
        if folder:
            rows = rows.filter(folder_id=folder, folder__user=user)
        if day:
            key = {'予定':'start_date__date', '家計簿':'date__date', '献立':'day', '振り返り':'day',
                   'メモ':'updated_date__date', '買い物':'updated_date__date', '習慣':'created_at__date'
                   }.get(group, 'updated_at__date')
            rows = rows.filter(**{key: day})
        ordering = rows.query.order_by or rows.model._meta.ordering or ()
        items = list(rows.order_by(*ordering, '-pk')[offset:offset+6])
        if len(items) > 5:
            more.append(group)
        for obj in items[:5]:
            results.append({'group': group, 'title': text(obj), 'url': link(obj)})

    title = Q(title__icontains=term)
    add('メモ', Memo.objects.filter(title | Q(content__icontains=term), user=user).only('title'),
        lambda m: reverse('memo_detail', args=[m.pk]))
    add('予定', Task.objects.filter(title, user=user).exclude(start_date=None).order_by('-start_date').only('title', 'start_date'),
        lambda t: reverse('task_list') + '?view_mode=day&target_date=' + timezone.localdate(t.start_date).isoformat() + f'#hit-task-{t.pk}',
        lambda t: f'{timezone.localdate(t.start_date):%Y/%m/%d}  {t.title}')
    add('ToDo', TempTaskItem.objects.filter(title, user=user).select_related('task_set'),
        lambda t: reverse('temp_task_board') + '?' + urlencode({'set': t.task_set_id or ''}) + f'#hit-todo-{t.pk}')
    add('家計簿', Transaction.objects.filter(user=user, purpose__icontains=term).order_by('-date').only('purpose', 'amount', 'date'),
        lambda t: reverse('expense_list') + '?' + urlencode({'view_mode': 'month', 'target_date': timezone.localdate(t.date).strftime('%Y-%m'),
                                                           'focus': t.pk}) + f'#hit-bill-{t.pk}',
        lambda t: f'{timezone.localdate(t.date):%Y/%m/%d}  {t.purpose}  {t.amount:,.0f}円')
    add('買い物', ShoppingItem.objects.filter(title, user=user), lambda s: reverse('shopping_list') + f'#hit-shop-{s.pk}')
    add('習慣', Habit.objects.filter(title, user=user, is_active=True), lambda h: reverse('habit_list') + f'#hit-habit-{h.pk}')
    add('料理', CookingDish.objects.filter(title, user=user).only('title'), lambda d: reverse('cooking_detail', args=[d.pk]))
    add('Workspace', Diagram.objects.filter(title, user=user).only('title', 'public_id'),
        lambda d: reverse('workspace_edit', args=[d.public_id]))
    add('振り返り', JournalEntry.objects.filter(user=user, note__icontains=term).order_by('-day').only('day'),
        lambda j: reverse('life_journal') + f'?day={j.day}#hit-note-{j.pk}', lambda j: f'{j.day:%Y/%m/%d} の記録')
    add('献立', MealPlan.objects.filter(user=user, dish__user=user, dish__title__icontains=term)
        .select_related('dish').only('day', 'slot', 'dish__title').order_by('-day'),
        lambda m: reverse('life_meals') + f'?day={m.day}#hit-meal-{m.pk}',
        lambda m: f'{m.day:%Y/%m/%d} {m.get_slot_display()}  {m.dish.title}')
    token = restored or secrets.token_urlsafe(18)
    if not restored:
        request.session['life_search'] = {'user':user.pk, 'token':token, 'params':params,
                                          'until':int(timezone.now().timestamp())+600}
    return JsonResponse({'results': results, 'more':more, 'token':token, 'params':params})


class EntryForm(forms.Form):
    title = forms.CharField(max_length=200)
    kind = forms.ChoiceField(choices=[(k, k) for k in ('todo', 'memo', 'shopping', 'task', 'expense', 'income')])
    content = forms.CharField(max_length=10000, required=False)
    day = forms.DateField(required=False, input_formats=['%Y-%m-%d'])
    start = forms.TimeField(required=False, input_formats=['%H:%M'])
    amount = forms.DecimalField(max_digits=10, decimal_places=0, min_value=1, max_value=99999999, required=False)
    category = forms.IntegerField(min_value=1, max_value=2**63-1, required=False)
    payment = forms.IntegerField(min_value=1, max_value=2**63-1, required=False)


def templates(request: HttpRequest, op: str) -> JsonResponse:
    user = request.user
    rows = QuickTemplate.objects.filter(user=user).order_by('-pinned', 'position', '-pk')
    if op != 'templates':
        get_user_model().objects.select_for_update().only('pk').get(pk=user.pk)
    key = request.POST.get('id', '')
    selected = None
    if key or op in ('template_pin', 'template_up'):
        if not key.isascii() or not key.isdigit() or len(key) > 18:
            return error(INVALID, 404)
        selected = rows.filter(pk=int(key)).first()
        if not selected:
            return error(INVALID, 404)
    if op == 'template_pin':
        if not selected.pinned and rows.filter(pinned=True).count() >= 3:
            return error('ホームに固定できる定型は3件までです。')
        selected.pinned = not selected.pinned
        selected.position = 1 + min(65000, max(rows.filter(pinned=selected.pinned).values_list('position',flat=True),default=0))
        selected.save(update_fields=['pinned', 'position'])
    elif op == 'template_up':
        group = list(rows.filter(pinned=selected.pinned))
        pos = group.index(selected)
        if pos:
            group[pos], group[pos-1] = group[pos-1], group[pos]
        for index, item in enumerate(group, 1):
            item.position = index
        QuickTemplate.objects.bulk_update(group, ['position'])
    elif op == 'template_delete':
        key = request.POST.get('id', '')
        if not key.isascii() or not key.isdigit() or len(key) > 18 or not rows.filter(pk=int(key)).delete()[0]:
            return error(INVALID, 404)
    elif op == 'template_save':
        form = EntryForm(request.POST)
        if not form.is_valid():
            return error('タイトルや入力内容を確認してください。')
        data = form.cleaned_data
        kind, title = data['kind'], data['title']
        values = {}
        if kind in ('expense', 'income'):
            if not data['amount'] or len(title) > 100:
                return error('用途は100文字以内、金額は1〜99,999,999円で入力してください。')
            if not (Category.objects.filter(user=user, hidden=False, pk=data['category']).exists()
                    and PaymentMethod.objects.filter(user=user, hidden=False, pk=data['payment']).exists()):
                return error('カテゴリと支払方法を確認してください。')
            values.update(amount=str(int(data['amount'])), category=str(data['category']), payment=str(data['payment']))
        elif kind == 'memo':
            values['content'] = data['content']
        elif kind == 'task' and data['start']:
            values['start'] = data['start'].strftime('%H:%M')
        # Never persist a fixed date, request metadata or fields from other kinds.
        if rows.filter(kind=kind, title=title).exclude(pk=selected.pk if selected else None).exists():
            return error('同じ種類・名前の定型があります。別の名前で保存してください。', 409)
        if selected:
            selected.kind, selected.title, selected.values = kind, title, values
            selected.save(update_fields=['kind','title','values'])
        elif rows.count() >= 8:
            return error('定型は8件までです。使わない定型を削除してください。')
        else:
            QuickTemplate.objects.create(user=user, kind=kind, title=title, values=values)
    return JsonResponse({'templates': [{'id': str(row.pk), 'pinned':row.pinned, 'values': dict(row.values, kind=row.kind, title=row.title)} for row in rows[:8]]})



def batch(request):
    user = request.user
    kind = request.POST.get('kind')
    raw = request.POST.get('lines', '')
    if kind not in ('todo', 'shopping') or len(raw) > 6100 or '\x00' in raw:
        return error('入力内容を確認してください。')
    lines = [s.strip() for s in raw.splitlines() if s.strip()]
    if not 1 <= len(lines) <= 30 or any(len(s) > 200 for s in lines):
        return error('1行200文字以内で、1〜30件を入力してください。')
    get_user_model().objects.select_for_update().only('pk').get(pk=user.pk)
    if kind == 'todo':
        from app.task.models import TempTaskSet
        selected = request.POST.get('set', '')
        if selected:
            if not selected.isascii() or not selected.isdigit() or len(selected) > 18:
                return error(INVALID)
            target = TempTaskSet.objects.filter(user=user, pk=selected).first()
            if not target:
                return error(INVALID, 404)
        else:
            target = _get_or_create_default_set(user)
        rows = TempTaskItem.objects.filter(user=user, task_set=target).exclude(status='done')
    else:
        rows = ShoppingItem.objects.filter(user=user, is_checked=False)
    seen = set(rows.filter(title__in=lines).values_list('title', flat=True))
    fresh = [s for s in dict.fromkeys(lines) if s not in seen]
    if kind == 'todo':
        TempTaskItem.objects.bulk_create([TempTaskItem(user=user, task_set=target, title=s) for s in fresh])
    else:
        ShoppingItem.objects.bulk_create([ShoppingItem(user=user, frequency='one_time', title=s) for s in fresh])
    return JsonResponse({'saved':True, 'added':len(fresh), 'skipped':len(lines)-len(fresh)})

def save_entry(request: HttpRequest) -> JsonResponse:
    form = EntryForm(request.POST)
    if not form.is_valid():
        return error('タイトル・金額・日付の入力内容を確認してください。')
    data = form.cleaned_data
    user, kind, title = request.user, data['kind'], data['title']
    day = data['day'] or timezone.localdate()
    if not 1900 <= day.year <= 9998:
        return error('日付を確認してください。')
    if kind == 'todo':
        task_set = _get_or_create_default_set(user)
        TempTaskItem.objects.create(user=user, title=title, task_set=task_set)
    elif kind == 'memo':
        ensure_default_memo_types()
        # Shared defaults have no user owner.
        memo_type = MemoType.objects.filter(user__isnull=True, name='メモ').first()
        Memo.objects.create(user=user, title=title, content=data['content'], memo_type=memo_type)
    elif kind == 'shopping':
        ShoppingItem.objects.create(user=user, title=title, frequency='one_time')
    elif kind == 'task':
        start = timezone.make_aware(datetime.combine(day, data['start'] or time.min))
        label = TaskLabel.objects.filter(user=user, is_default=True).first()
        Task.objects.create(user=user, title=title, start_date=start, label=label, all_day=not data['start'],
                            end_date=start + timedelta(hours=1) if data['start'] else start.replace(hour=23, minute=59))
    else:
        if not data['amount'] or len(title) > 100:
            return error('用途は100文字以内、金額は1〜99,999,999円で入力してください。')
        category = Category.objects.filter(user=user, hidden=False, pk=data['category']).first()
        payment = PaymentMethod.objects.filter(user=user, hidden=False, pk=data['payment']).first()
        if not category or not payment:
            return error('家計簿の設定でカテゴリと支払方法を登録してください。')
        Transaction.objects.create(user=user, amount=data['amount'], category=category, payment_method=payment,
                                   transaction_type=kind, purpose=title, major_category='variable',
                                   date=timezone.make_aware(datetime.combine(day, time(12))))
    return JsonResponse({'saved': True})


def mark(request: HttpRequest) -> JsonResponse:
    data, user = request.POST, request.user
    form = forms.IntegerField(min_value=1, max_value=2**63-1)
    try:
        pk = form.clean(data.get('id'))
    except forms.ValidationError:
        return error(INVALID)
    if data.get('day') != timezone.localdate().isoformat():
        return error('日付が変わりました。ホームを更新してください。', 409)
    if data.get('done') not in ('0', '1'):
        return error(INVALID)
    done, kind = data['done'] == '1', data.get('kind')
    if kind == 'todo':
        row = TempTaskItem.objects.select_for_update().filter(user=user,pk=pk).first()
        if not row:
            return error(INVALID,404)
        restore = data.get('restore')
        if restore not in {v for v,_ in TempTaskItem._meta.get_field('status').choices} - {'done'}:
            return error(INVALID)
        row.status = 'done' if done else restore
        row.save(update_fields=['status','updated_at'])
    elif kind == 'task':
        start = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
        task = get_day_view_tasks(user, start, start.replace(hour=23, minute=59, second=59, microsecond=999999)).select_related(None).select_for_update().filter(pk=pk).first()
        if not task:
            return error(INVALID, 404)
        restore = 'in_progress' if data.get('restore') == 'in_progress' else 'not_started'
        task.status = 'completed' if done else restore
        task.save(update_fields=['status'])
    elif kind == 'habit':
        habit = Habit.objects.select_for_update().filter(user=user, pk=pk, is_active=True).first()
        if not habit:
            return error(INVALID, 404)
        if done:
            HabitRecord.objects.get_or_create(habit=habit, date=timezone.localdate())
        else:
            HabitRecord.objects.filter(habit=habit, date=timezone.localdate()).delete()
    elif kind == 'shopping':
        if not ShoppingItem.objects.filter(pk=pk, user=user).update(is_checked=done):
            return error(INVALID, 404)
    else:
        return error(INVALID)
    return JsonResponse({'done': done})


@login_required
@private_data
@require_POST
@transaction.atomic
def action(request: HttpRequest) -> JsonResponse:
    if request.POST.get('owner') != str(request.user.pk):
        return error('アカウントを確認して再読み込みしてください。', 409)
    op = request.POST.get('op')
    if op == 'batch':
        return deliver(request, batch)
    if op in ('templates', 'template_save', 'template_delete', 'template_pin', 'template_up'):
        return templates(request, op)
    if op == 'preview':
        try:
            pk = forms.IntegerField(min_value=1,max_value=2**63-1).clean(request.POST.get('id'))
        except forms.ValidationError:
            return error(INVALID)
        row = Memo.objects.filter(user=request.user,pk=pk).values('title','content').first()
        return JsonResponse(row) if row else error(INVALID,404)
    if op == 'search':
        return search(request)
    if op == 'options':
        return JsonResponse({
            'categories': list(Category.objects.filter(user=request.user, hidden=False).values_list('pk', 'name')),
            'payments': list(PaymentMethod.objects.filter(user=request.user, hidden=False).values_list('pk', 'name')),
        })
    if op == 'mark':
        return mark(request)
    if op == 'create':
        return deliver(request, save_entry) if 'submission' in request.POST else save_entry(request)
    return error(INVALID)

@login_required
@private_data
@require_GET
def reconnect(request: HttpRequest) -> JsonResponse:
    """Only disclose the destination of offline drafts to the same-origin shell."""
    if request.headers.get('X-Life-Resume') != '1' or request.headers.get('Sec-Fetch-Site', 'same-origin') != 'same-origin':
        return JsonResponse({'error': '再接続してください。'}, status=403)
    return JsonResponse({
        'owner': str(request.user.pk), 'name': request.user.username,
        'binding': session_scope(request, 'binding'), 'csrf': get_token(request),
        'categories': list(Category.objects.filter(user=request.user, hidden=False).values_list('pk', 'name')),
        'payments': list(PaymentMethod.objects.filter(user=request.user, hidden=False).values_list('pk', 'name')),
    })
