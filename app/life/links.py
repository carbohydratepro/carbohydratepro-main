import uuid
from django.utils.crypto import salted_hmac
from app.models import DeliveryReceipt
from datetime import datetime, time, timedelta

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from app.cooking.quantities import scaled_lines, servings
from app.models import Category, CookingDish, Memo, PaymentMethod, PurchaseLink, ShoppingItem, Task, Transaction
from app.panels import private_data
from app.task.models import TempTaskItem
from app.task.views import _get_or_create_default_set


def stamp(obj):
    def canonical(value):
        return timezone.localtime(value).isoformat() if isinstance(value, datetime) else str(value)
    content = tuple(canonical(getattr(obj, f.attname)) for f in obj._meta.concrete_fields)
    return salted_hmac('life.undo', repr(content), algorithm='sha256').hexdigest()


class ScheduleForm(forms.Form):
    submission = forms.UUIDField(required=False, widget=forms.HiddenInput)
    additional = forms.ModelMultipleChoiceField(queryset=TempTaskItem.objects.none(), required=False,
                                                label='ほかのToDoも追加', widget=forms.CheckboxSelectMultiple)
    keep = forms.BooleanField(required=False, label='元のToDoを未完了で残す（オフなら完了に移動）')
    todo = forms.ModelChoiceField(queryset=TempTaskItem.objects.none(), label='予定にするToDo')
    day = forms.DateField(label='予定日', initial=timezone.localdate, widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}))
    start = forms.TimeField(label='開始時刻（空欄で終日）', required=False, widget=forms.TimeInput(attrs={'type': 'time'}))

    def clean_additional(self):
        value = self.cleaned_data['additional']
        if len(value) > 29:
            raise forms.ValidationError('追加は29件までです。')
        return value

    def clean_day(self):
        date = self.cleaned_data['day']
        if not 1900 <= date.year <= 9998:
            raise forms.ValidationError('予定日を確認してください。')
        return date


class PriceChoices(forms.CheckboxSelectMultiple):
    def create_option(self, name, value, *args, **kwargs):
        option = super().create_option(name, value, *args, **kwargs)
        item = getattr(value, 'instance', None)
        if item is not None and item.price is not None:
            option['attrs']['data-yen'] = str(item.price)
        return option


class ReceiptForm(forms.Form):
    day = forms.DateField(label='購入日', initial=timezone.localdate, required=False,
                          widget=forms.DateInput(format='%Y-%m-%d', attrs={'type':'date'}))

    def clean_day(self):
        day = self.cleaned_data['day'] or timezone.localdate()
        if not 1900 <= day.year <= 9998:
            raise forms.ValidationError('購入日を確認してください。')
        return day
    items = forms.ModelMultipleChoiceField(queryset=ShoppingItem.objects.none(), label='購入済みの商品',
                                            widget=forms.CheckboxSelectMultiple)
    total = forms.IntegerField(label='支払合計（円・税込）', min_value=1, max_value=99999999)
    purpose = forms.CharField(label='用途', initial='買い物', max_length=100)
    category = forms.ModelChoiceField(queryset=Category.objects.none(), label='カテゴリ')
    payment = forms.ModelChoiceField(queryset=PaymentMethod.objects.none(), label='支払方法')


class ListForm(forms.Form):
    lines = forms.MultipleChoiceField(label='追加する材料', widget=forms.CheckboxSelectMultiple)


class NoteForm(forms.Form):
    title = forms.CharField(label='やること', max_length=200)


@login_required
@private_data
@require_http_methods(['GET', 'POST'])
@transaction.atomic
def link(request: HttpRequest, kind: str, source: int = 0) -> HttpResponse:
    user = request.user
    data = request.POST if request.method == 'POST' else None
    if data is not None and data.get('owner') != str(user.pk):
        return HttpResponse('アカウントを確認してください。', status=409)
    if source > 2**63-1:
        raise Http404
    if data is not None:
        # Serialize duplicate submissions, including two open tabs.
        get_user_model().objects.select_for_update().only('pk').get(pk=user.pk)
    if kind == 'receipt' and not source:
        title, back, action = '家計簿にまとめて記録', reverse('shopping_list'), '支出を確定する'
        hint = '購入済みの一時商品を選び、レシートの合計を入力します。記録済みの商品は除外します。'
        rows = ShoppingItem.objects.filter(user=user, frequency='one_time', is_checked=True, purchase_link__isnull=True)
        chosen = [int(i) for i in request.GET.getlist('items') if i.isascii() and i.isdigit() and len(i)<=18]
        selected = rows.filter(pk__in=chosen) if chosen else rows
        form = ReceiptForm(data, initial={'items':list(selected.values_list('pk',flat=True))})
        form.fields['items'].widget = PriceChoices()
        form.fields['items'].queryset = rows
        form.fields['items'].label_from_instance = lambda row: row.title + (f'（{row.price:,.0f}円）' if row.price else '')
        form.fields['payment'].queryset = PaymentMethod.objects.filter(user=user, hidden=False)
        form.fields['category'].queryset = Category.objects.filter(user=user, hidden=False)
        if data is not None and form.is_valid():
            clean = form.cleaned_data
            ids = [s.pk for s in clean['items']]
            checked = list(ShoppingItem.objects.select_for_update().filter(
                user=user, pk__in=ids, frequency='one_time', is_checked=True))
            if len(checked) != len(ids) or PurchaseLink.objects.filter(item_id__in=ids).exists():
                return HttpResponse('購入状態が変わりました。リストを確認してください。', status=409)
            paid = timezone.make_aware(datetime.combine(clean['day'], timezone.localtime().time()))
            expense = Transaction.objects.create(user=user, date=paid, transaction_type='expense',
                amount=clean['total'], purpose=clean['purpose'], major_category='variable',
                category=clean['category'], payment_method=clean['payment'],
                purpose_description='\n'.join(s.title for s in checked))
            PurchaseLink.objects.bulk_create([PurchaseLink(item=s, receipt=expense) for s in checked])
            messages.success(request, f'{len(ids)}件をまとめて家計簿に記録しました。')
            return redirect(reverse('expense_list') + clean['day'].strftime('?view_mode=month&target_date=%Y-%m'))
    elif (kind == 'schedule' and not source) or (kind == 'noteplan' and source):
        note = get_object_or_404(Memo, pk=source, user=user) if source else None
        title = 'メモを予定にする' if note else 'ToDoを予定にする'
        back = reverse('memo_detail', args=[source]) if note else reverse('temp_task_board')
        action = '予定に登録する'
        hint = 'メモのタイトルを使います。元のメモは残ります。' if note else '開始時刻を省略すると終日になります。'
        chosen = request.GET.get('todo', '')
        rows = TempTaskItem.objects.filter(user=user).exclude(status='done')
        initial = {'submission':uuid.uuid4()}
        if chosen.isascii() and chosen.isdigit() and len(chosen) <= 18:
            initial['todo'] = get_object_or_404(rows, pk=chosen)
        form = ScheduleForm(data, initial=initial)
        if note:
            for key in ('todo', 'additional', 'keep'):
                del form.fields[key]
            form.fields['title'] = forms.CharField(label='予定名', initial=note.title[:200], max_length=200)
            form.order_fields(['title','day','start'])
        else:
            for key in ('todo','additional'):
                form.fields[key].queryset = rows
                form.fields[key].label_from_instance = lambda obj: obj.title
        if not note:
            form.order_fields(['todo','additional','day','start','keep'])
        if data is not None and form.is_valid():
            clean = form.cleaned_data
            if clean.get('submission'):
                _, created = DeliveryReceipt.objects.get_or_create(user=user, key=clean['submission'])
                if not created:
                    messages.info(request, 'この予定は登録済みです。')
                    return redirect(back)
            selected = [] if note else [clean['todo'], *clean['additional']]
            ids = {todo.pk for todo in selected}
            todos = list(rows.select_for_update().filter(pk__in=ids))
            if len(todos) != len(ids):
                raise Http404
            start = timezone.make_aware(datetime.combine(clean['day'], clean['start'] or time.min))
            end = start + timedelta(hours=1) if clean['start'] else start.replace(hour=23, minute=59)
            undo = {'owner':user.pk, 'tasks':{}, 'todos':{}, 'expires':int(timezone.now().timestamp())+600}
            for name in ([clean['title']] if note else [t.title for t in todos]):
                task = Task.objects.create(user=user, title=name, all_day=not clean['start'], start_date=start, end_date=end)
                undo['tasks'][str(task.pk)] = stamp(task)
            if not clean.get('keep'):
                for todo in todos:
                    status = todo.status
                    todo.status = 'done'
                    todo.save(update_fields=['status','updated_at'])
                    undo['todos'][str(todo.pk)] = [stamp(todo), status]
            request.session['schedule_undo'] = undo
            messages.success(request, f"{len(undo['tasks'])}件の予定を登録しました。")
            return redirect(reverse('task_list') + '?view_mode=day&target_date=' + clean['day'].isoformat())
    elif kind == 'undo-schedule' and data is not None:
        undo = request.session.pop('schedule_undo', {})
        if undo.get('owner') != user.pk or undo.get('expires',0) < timezone.now().timestamp():
            return HttpResponse('取り消し期限を過ぎました。', status=409)
        tasks = list(Task.objects.select_for_update().filter(user=user, pk__in=undo['tasks']))
        todos = list(TempTaskItem.objects.select_for_update().filter(user=user, pk__in=undo['todos']))
        if ({str(t.pk):stamp(t) for t in tasks} != undo['tasks'] or
                {str(t.pk):stamp(t) for t in todos} != {k:v[0] for k,v in undo['todos'].items()} or
                any(t.recurring_instances.exists() for t in tasks)):
            return HttpResponse('登録後の変更があるため取り消せません。', status=409)
        for task in tasks:
            task.delete()
        for todo in todos:
            todo.status = undo['todos'][str(todo.pk)][1]
            todo.save(update_fields=['status','updated_at'])
        messages.success(request, '直前の予定への転記を取り消しました。')
        return redirect('task_list')
    elif kind == 'ingredients' and source:
        dish = get_object_or_404(CookingDish, user=user, pk=source)
        title, back, action = '材料を買い物リストへ', reverse('cooking_detail', args=[source]), '選んだ材料を追加'
        hint = dish.title + ' の材料から選びます。未購入の同じ商品は除外しています。'
        people = servings(request)
        if dish.servings and people:
            back += f'?people={people}'
            hint = f'{dish.title}（{people}人分）の材料です。未購入の同じ商品は除外しています。'
        choices = list(dict.fromkeys(s.strip() for s in scaled_lines(dish, people) if 0 < len(s.strip()) <= 200))
        present = set(ShoppingItem.objects.filter(user=user, is_checked=False, title__in=choices).values_list('title', flat=True))
        form = ListForm(data)
        form.fields['lines'].choices = [(s, s) for s in choices if s not in present]
        if data is not None and form.is_valid():
            for line in set(form.cleaned_data['lines']):
                ShoppingItem.objects.create(user=user, title=line, frequency='one_time', memo=dish.title)
            messages.success(request, '選んだ材料を追加しました。')
            return redirect('shopping_list')
    elif kind == 'note' and source:
        note = get_object_or_404(Memo, user=user, pk=source)
        title, back, action = 'メモからToDoを作成', reverse('memo_detail', args=[source]), 'ToDoに追加'
        hint = 'メモは変更しません。必要な部分を編集して追加できます。'
        form = NoteForm(data, initial={'title': note.title})
        if data is not None and form.is_valid():
            TempTaskItem.objects.create(user=user, task_set=_get_or_create_default_set(user), title=form.cleaned_data['title'])
            messages.success(request, 'ToDoに追加しました。')
            return redirect('temp_task_board')
    else:
        raise Http404
    form.label_suffix = ''
    for field in form.fields.values():
        if not isinstance(field.widget, (forms.CheckboxSelectMultiple, forms.CheckboxInput, forms.HiddenInput)):
            field.widget.attrs['class'] = 'form-control'
    return render(request, 'app/life/link.html', {'form': form, 'heading': title, 'hint': hint,
                  'back': back, 'submit': action, 'kind': kind, 'today':timezone.localdate(),
                  'nearby':timezone.localdate()+timedelta(days=-1 if kind=='receipt' else 1)})
