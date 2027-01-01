from calendar import monthrange
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q, Sum
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from app.deletion import archive_and_delete
from app.expenses.models import RecurringPayment
from app.models import CookingDish, CookingHistory, HabitRecord, JournalEntry, MealPlan, Memo, Task, Transaction
from app.panels import private_data


def sums(rows):
    values = rows.aggregate(income=Sum('amount', filter=Q(transaction_type='income')),
                            expense=Sum('amount', filter=Q(transaction_type='expense')))
    return {k: v or Decimal(0) for k, v in values.items()}


def forecast(user, today: date, overall: dict) -> dict:
    first = timezone.make_aware(datetime.combine(today.replace(day=1), time.min))
    last = monthrange(today.year, today.month)[1]
    end = first + timedelta(days=last)
    booked = sums(Transaction.objects.filter(user=user, date__gte=first, date__lt=end))
    recorded = {
        (timezone.localdate(t.date), t.transaction_type, t.purpose.strip(), t.amount)
        for t in Transaction.objects.filter(user=user, date__gte=first + timedelta(days=today.day - 1),
                                            date__lt=end).only('date', 'transaction_type', 'purpose', 'amount')
    }
    overlaps = []
    future = {'income': Decimal(0), 'expense': Decimal(0)}
    for payment in RecurringPayment.objects.filter(user=user, is_active=True, transaction_type__in=list(future)):
        for offset in range(last - today.day + 1):
            if payment.should_execute_on(today + timedelta(days=offset)):
                future[payment.transaction_type] += payment.amount
                due = today + timedelta(days=offset)
                if (due, payment.transaction_type, payment.purpose.strip(), payment.amount) in recorded:
                    overlaps.append((due, payment.purpose, payment.amount))
    balance = booked['income'] - booked['expense'] + future['income'] - future['expense']
    daily = None
    if overall['has_budget']:
        daily = max(Decimal(0), overall['remaining'] - future['expense']) // (last - today.day + 1)
    return {'duplicates': sorted(overlaps), 'balance': balance, 'incoming': future['income'], 'outgoing': future['expense'], 'daily': daily}


def selected_day(request):
    try:
        day = date.fromisoformat(request.GET.get('day', timezone.localdate().isoformat()))
    except ValueError:
        raise Http404
    if not 1900 <= day.year <= 9998:
        raise Http404
    return day


def target(view: str, day: date) -> str:
    return reverse(view) + '?day=' + day.isoformat()


def lock_owner(request):
    if request.POST.get('owner') != str(request.user.pk):
        raise Http404
    get_user_model().objects.select_for_update().only('pk').get(pk=request.user.pk)


@login_required
@private_data
@require_http_methods(['GET', 'POST'])
@transaction.atomic
def journal(request: HttpRequest) -> HttpResponse:
    user, day = request.user, selected_day(request)
    if request.method == 'POST':
        lock_owner(request)
    record = JournalEntry.objects.filter(user=user, day=day).first()
    revision = record.revision if record else 0
    text = record.note if record else ''
    problem = ''
    if request.method == 'POST':
        text = request.POST.get('note', '')
        if request.POST.get('day') != day.isoformat() or request.POST.get('revision') != str(revision):
            problem = '別の画面で更新されています。保存済みの内容と比べてください。'
        elif len(text) > 4000 or '\x00' in text:
            problem = '振り返りは4000文字以内で入力してください。'
        else:
            JournalEntry.objects.update_or_create(user=user, day=day, defaults={'note': text, 'revision': revision + 1})
            messages.success(request, '振り返りを保存しました。')
            return redirect(target('life_journal', day))
    start = timezone.make_aware(datetime.combine(day, time.min))
    end = start + timedelta(days=1)
    logs = Transaction.objects.filter(user=user, date__gte=start, date__lt=end)
    tasks = Task.objects.filter(user=user, start_date__lt=end).filter(
        Q(end_date__gte=start) | Q(end_date__isnull=True, start_date__gte=start)).order_by('start_date')
    return render(request, 'app/life/journal.html', {
        'day': day, 'note': text, 'revision': revision, 'problem': problem, 'stored': record,
        'previous': target('life_journal', day - timedelta(days=1)), 'next': target('life_journal', day + timedelta(days=1)),
        'meals': target('life_meals', day), 'money': sums(logs), 'tasks': tasks[:50],
        'habits': HabitRecord.objects.filter(habit__user=user, date=day).select_related('habit')[:50],
        'cooked': CookingHistory.objects.filter(dish__user=user, cooked_on=day).select_related('dish')[:40],
        'memos': Memo.objects.filter(user=user, created_date__gte=start, created_date__lt=end).only('title')[:25],
    }, status=409 if problem else 200)


class MealForm(forms.Form):
    day = forms.DateField(label='日付', widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}))
    slot = forms.ChoiceField(label='食事', choices=MealPlan._meta.get_field('slot').choices)
    dish = forms.ModelChoiceField(label='料理', queryset=CookingDish.objects.none(), empty_label='料理を選択')


@login_required
@private_data
@require_http_methods(['GET', 'POST'])
@transaction.atomic
def meals(request: HttpRequest) -> HttpResponse:
    user, day = request.user, selected_day(request)
    first = day - timedelta(days=day.weekday())
    dates = [first + timedelta(days=i) for i in range(7)]
    form = MealForm(request.POST if request.method == 'POST' else None, label_suffix='', initial={'day': day, 'slot': 'evening'})
    form.fields['dish'].queryset = CookingDish.objects.filter(user=user).only('title').order_by('title')
    form.fields['dish'].label_from_instance = lambda dish: dish.title
    for field in form.fields.values():
        field.widget.attrs['class'] = 'form-control'
    if request.method == 'POST':
        lock_owner(request)
        if request.POST.get('copy_previous') == '1':
            used = set(MealPlan.objects.filter(user=user,day__in=dates).values_list('day','slot'))
            prior = MealPlan.objects.filter(user=user,dish__user=user,day__gte=first-timedelta(days=7),day__lt=first)
            copies = []
            for old in prior:
                new_day = old.day + timedelta(days=7)
                if (new_day,old.slot) not in used and 1900 <= new_day.year <= 9998:
                    copies.append(MealPlan(user=user, day=new_day, slot=old.slot, dish_id=old.dish_id))
            MealPlan.objects.bulk_create(copies)
            messages.success(request, f'前週から空き枠に{len(copies)}件をコピーしました。')
            return redirect(target('life_meals',day))
        if 'remove' in request.POST:
            try:
                pk = forms.IntegerField(min_value=1, max_value=2**63-1).clean(request.POST['remove'])
            except forms.ValidationError:
                raise Http404
            meal = MealPlan.objects.select_for_update().filter(user=user, pk=pk, day__in=dates, dish__user=user).first()
            if meal:
                archive_and_delete(meal, user)
                messages.success(request, '献立を外しました。ごみ箱から元に戻せます。')
            return redirect(target('life_meals', day))
        if form.is_valid():
            data = form.cleaned_data
            if not 1900 <= data['day'].year <= 9998:
                form.add_error('day', '日付を確認してください。')
            else:
                slot = MealPlan.objects.select_for_update().filter(user=user, day=data['day'], slot=data['slot'])
                old = slot.exclude(dish=data['dish']).filter(dish__user=user).first()
                if old:
                    archive_and_delete(old, user)
                MealPlan.objects.get_or_create(user=user, day=data['day'], slot=data['slot'], defaults={'dish': data['dish']})
                messages.success(request, '献立を保存しました。')
                return redirect(target('life_meals', data['day']))
    week = {d: {} for d in dates}
    for meal in MealPlan.objects.filter(user=user, dish__user=user, day__in=dates).select_related('dish').defer('dish__ingredients', 'dish__recipe_text'):
        week[meal.day][meal.slot] = meal
    rows = [(day, [week[day].get(key) for key in ('morning', 'noon', 'evening')]) for day in dates]
    return render(request, 'app/life/meals.html', {
        'prior_day':target('life_meals',day-timedelta(days=1)) if day.year>1900 else '',
        'following_day':target('life_meals',day+timedelta(days=1)) if day.year<9998 else '',
        'rows': rows, 'form': form, 'today': timezone.localdate(), 'day': day, 'journal': target('life_journal', day),
        'previous': target('life_meals', first - timedelta(days=7)), 'next': target('life_meals', first + timedelta(days=7)),
    })
