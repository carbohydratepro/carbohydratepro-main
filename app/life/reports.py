"""Personal monthly and annual summaries. Aggregate at the database before rendering."""
from calendar import monthrange
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.db.models.functions import ExtractDay, ExtractMonth
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from app.models import CookingHistory, HabitRecord, JournalEntry, Memo, Task, Transaction
from app.panels import private_data
from .overview import selected_day, target


def period_link(day: date, mode: str) -> str:
    return reverse('life_report') + '?' + urlencode({'day': day.isoformat(), 'mode': mode})


def midnight(day: date) -> datetime:
    return timezone.make_aware(datetime.combine(day, time.min))


def change_month(day: date, step: int) -> date:
    year, month = divmod(day.month - 1 + step, 12)
    return date(day.year + year, month + 1, 1)


def breakdown(user, first: date, end: date, annual: bool) -> dict:
    group = ExtractMonth if annual else ExtractDay
    count = 12 if annual else monthrange(first.year, first.month)[1]
    zero = Decimal(0)
    rows = {}
    for index in range(1, count + 1):
        day = first.replace(month=index) if annual else first.replace(day=index)
        rows[index] = {
            'day': day, 'income': zero, 'expense': zero, 'balance': zero, 'entries': 0,
            'tasks': 0, 'done': 0, 'habits': 0, 'cooked': 0, 'notes': 0, 'memos': 0,
            'link': period_link(day, 'month') if annual else target('life_journal', day),
        }
    start_at, end_at = midnight(first), midnight(end)
    money = Transaction.objects.filter(user=user, date__gte=start_at, date__lt=end_at)
    for part in money.order_by().values(period=group('date')).annotate(
            inc=Sum('amount', filter=Q(transaction_type='income')),
            out=Sum('amount', filter=Q(transaction_type='expense')), records=Count('pk')):
        inc, out = part['inc'] or zero, part['out'] or zero
        rows[part['period']].update(income=inc, expense=out, balance=inc - out, entries=part['records'])
    tasks = Task.objects.filter(user=user, start_date__gte=start_at, start_date__lt=end_at)
    for part in tasks.order_by().values(period=group('start_date')).annotate(
            records=Count('pk'), completed=Count('pk', filter=Q(status='completed'))):
        rows[part['period']].update(tasks=part['records'], done=part['completed'])
    habits = HabitRecord.objects.filter(habit__user=user, date__gte=first, date__lt=end)
    for key, field, items in [
        ('habits', 'date', habits),
        ('cooked', 'cooked_on', CookingHistory.objects.filter(dish__user=user, cooked_on__gte=first, cooked_on__lt=end)),
        ('notes', 'day', JournalEntry.objects.filter(user=user, day__gte=first, day__lt=end).exclude(note__regex=r'^\s*$')),
        ('memos', 'created_date', Memo.objects.filter(user=user, created_date__gte=start_at, created_date__lt=end_at)),
    ]:
        metric = Sum('count') if key == 'cooked' else Count('pk')
        for part in items.order_by().values(period=group(field)).annotate(records=metric):
            rows[part['period']][key] = part['records']
    summary = {key: sum(row[key] for row in rows.values())
               for key in ('income', 'expense', 'balance', 'tasks', 'done', 'habits', 'cooked', 'notes', 'memos')}
    for row in rows.values():
        row['active'] = any(row[key] for key in ('entries', 'tasks', 'habits', 'cooked', 'notes', 'memos'))
    categories = money.filter(transaction_type='expense', category__user=user).values(
        'category__name').annotate(total=Sum('amount')).order_by('-total', 'category__name')[:5]
    top_habits = habits.values('habit__title', 'habit__is_positive', 'habit_id').annotate(
        total=Count('pk')).order_by('-total', 'habit__title', 'habit_id')[:5]
    return {'summary': summary, 'rows': list(rows.values()), 'has_activity': any(r['active'] for r in rows.values()),
            'categories': categories, 'top_habits': top_habits}


def spending(user, start: date, stop: date) -> dict:
    totals = Transaction.objects.filter(user=user, date__gte=midnight(start), date__lt=midnight(stop),
        category__user=user, transaction_type__in=('income', 'expense')).order_by().values(
            'transaction_type', 'category__name').annotate(total=Sum('amount'))
    by_category = {}
    income = Decimal(0)
    for item in totals:
        if item['transaction_type'] == 'expense':
            by_category[item['category__name']] = item['total']
        else:
            income += item['total']
    expense = sum(by_category.values(), Decimal(0))
    return {'income': income, 'expense': expense, 'balance': income-expense, 'by_category': by_category,
            'available': bool(totals)}


def comparisons(user, first: date, end: date, annual: bool) -> list[dict]:
    today = timezone.localdate()
    if first > today:
        return []
    stop = min(end, today + timedelta(days=1))
    current = spending(user, first, stop)
    if not current['available']:
        return []
    periods = [('前年比', -12)] if annual else [('前月比', -1), ('前年同月比', -12)]
    result = []
    for label, months in periods:
        prior = change_month(first, months)
        if prior.year < 1900:
            continue
        limit = change_month(end, months)
        if stop < end:
            start = change_month(today.replace(day=1), months)
            limit = start.replace(day=min(today.day, monthrange(start.year, start.month)[1])) + timedelta(days=1)
        previous = spending(user, prior, limit)
        delta = current['expense'] - previous['expense']
        rate = delta * 100 / previous['expense'] if previous['expense'] else None
        now, before = current['by_category'], previous['by_category']
        changes = [(name, now.get(name, 0) - before.get(name, 0)) for name in now.keys() | before.keys()
                   if now.get(name, 0) != before.get(name, 0)]
        result.append({
            'label': label, 'previous': prior, 'last': limit - timedelta(days=1),
            'through': stop - timedelta(days=1), 'available': previous['available'],
            'rate': rate, 'delta': delta, 'income': current['income'] - previous['income'],
            'balance': current['balance'] - previous['balance'],
            'changes': sorted(changes, key=lambda item: (-abs(item[1]), item[0]))[:3],
            'url': period_link(prior, 'year' if annual else 'month'),
        })
    return result


@login_required
@private_data
@require_GET
def report(request: HttpRequest) -> HttpResponse:
    mode = request.GET.get('mode', 'month')
    if mode not in ('month', 'year'):
        raise Http404
    day = selected_day(request)
    annual = mode == 'year'
    first = day.replace(month=1 if annual else day.month, day=1)
    step = 12 if annual else 1
    prior, end = change_month(first, -step), change_month(first, step)
    # Keep the selected month when moving between yearly summaries.
    next_day = end.replace(month=day.month) if annual else end
    prev_day = prior.replace(month=day.month) if annual else prior
    return render(request, 'app/life/report.html', {
        'annual': annual, 'first': first,
        'month_url': period_link(day, 'month'), 'year_url': period_link(day, 'year'),
        'previous': period_link(prev_day, mode) if prior.year >= 1900 else '',
        'next': period_link(next_day, mode) if end.year <= 9998 else '',
        'current': period_link(timezone.localdate(), mode),
        'expenses': reverse('expense_list') + '?' + urlencode({
            'view_mode': mode, 'target_date': first.strftime('%Y' if annual else '%Y-%m')}),
        'comparisons': comparisons(request.user, first, end, annual),
        **breakdown(request.user, first, end, annual),
    })
