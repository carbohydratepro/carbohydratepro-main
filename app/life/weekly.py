"""A weekly shopping preview built exclusively from the current owner's meal plan."""
from datetime import date, timedelta
from decimal import Decimal
import re
import unicodedata

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.http import require_http_methods

from app.models import MealPlan, ShoppingItem
from app.panels import private_data
from .overview import selected_day, target


# Only sum explicit, unambiguous amounts. Ranges, fractions and "適量" remain literal.
AMOUNT = re.compile(r'(.+?)\s+([0-9]{1,6}(?:\.[0-9]{1,3})?)\s*(g|kg|mg|ml|mL|L|個|本|枚|袋|玉|缶|束|丁|切れ|パック|合)')
SPOON = re.compile(r'(.+?)\s+(大さじ|小さじ)\s*([0-9]{1,4}(?:\.[0-9]{1,3})?)')


def ingredient(line: str) -> tuple[str, str, Decimal]:
    match = AMOUNT.fullmatch(line)
    if match:
        return match[1], (match[3] if match[3] == 'L' else match[3].lower()), Decimal(match[2])
    match = SPOON.fullmatch(line)
    if match:
        return match[1], match[2], Decimal(match[3])
    return line, '', Decimal(1)


def preview(user, monday: date) -> tuple[list[dict], int, int]:
    plans = MealPlan.objects.filter(user=user, dish__user=user, day__gte=monday,
        day__lt=monday + timedelta(days=7)).select_related('dish').only('day', 'slot', 'dish__title', 'dish__ingredients')
    combined = {}
    units: dict[str, set[str]] = {}
    skipped = 0
    for meal in plans:
        for raw in meal.dish.ingredients.splitlines():
            if not raw.strip():
                continue
            if len(raw) > 200:
                skipped += 1
                continue
            text = ' '.join(unicodedata.normalize('NFKC', raw).split())
            name, unit, amount = ingredient(text)
            units.setdefault(name, set()).add(unit)
            if (name, unit) not in combined and len(combined) >= 300:
                skipped += 1
                continue
            row = combined.setdefault((name, unit), {'qty': Decimal(0), 'uses': []})
            row['qty'] += amount
            row['uses'].append(f'{meal.day:%m/%d} {meal.get_slot_display()}・{meal.dish.title}')
    rows = []
    for (name, unit), item in combined.items():
        qty = format(item['qty'].normalize(), 'f')
        title = name
        if unit:
            title += ' ' + (unit + qty if unit in ('大さじ', '小さじ') else qty + unit)
        if len(title) > 200:
            skipped += 1
            continue
        sources = list(dict.fromkeys(item['uses']))
        rows.append({'title': title, 'mixed': len(units[name]) > 1, 'sources': sources,
                     'times': len(item['uses']), 'measured': bool(unit)})
    present = set(ShoppingItem.objects.filter(user=user, is_checked=False, title__in=[
        r['title'] for r in rows]).values_list('title', flat=True))
    return [r for r in rows if r['title'] not in present], len(present), skipped


@login_required
@private_data
@require_http_methods(['GET', 'POST'])
@transaction.atomic
def weekly_list(request: HttpRequest) -> HttpResponse:
    day = selected_day(request)
    first = day - timedelta(days=day.weekday())
    user = request.user
    if request.method == 'POST':
        if request.POST.get('owner') != str(user.pk):
            return HttpResponse('アカウントを確認してください。', status=409)
        get_user_model().objects.select_for_update().only('pk').get(pk=user.pk)
    rows, existing, skipped = preview(user, first)
    # A changed list must never silently remap a selected row to a different product.
    revision = salted_hmac('meal.weekly.v1', repr((user.pk, first, rows)), algorithm='sha256').hexdigest()
    error = ''
    if request.method == 'POST':
        chosen = set(request.POST.getlist('items'))
        if not constant_time_compare(revision, request.POST.get('version', '')):
            error = '献立や買い物リストが変わりました。最新の一覧から選び直してください。'
        elif not chosen or not chosen.issubset({str(i) for i in range(len(rows))}):
            error = '追加する材料を選択してください。'
        else:
            ShoppingItem.objects.bulk_create([
                ShoppingItem(user=user, title=row['title'], frequency='one_time', memo='\n'.join(row['sources']))
                for index, row in enumerate(rows) if str(index) in chosen
            ])
            messages.success(request, f'献立から{len(chosen)}件を買い物リストに追加しました。')
            return redirect('shopping_list')
    return render(request, 'app/life/weekly_list.html', {
        'first': first, 'last': first + timedelta(days=6), 'back': target('life_meals', day),
        'rows': rows, 'version': revision, 'existing': existing, 'skipped': skipped, 'error': error,
        'shopping': reverse('shopping_list'),
    }, status=409 if error else 200)
