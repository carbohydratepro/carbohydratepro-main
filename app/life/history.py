"""Bounded edit history with owner-only, non-destructive recovery."""
import json
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from app.diagrams.services import create_diagram, lock_owner
from app.diagrams.validation import Invalid, validate
from app.models import Diagram, EditHistory, Memo
from app.panels import private_data

COUNT = 20
CAP = 5 * 1024 * 1024
DAYS = 30


def since():
    return timezone.now() - timedelta(days=DAYS)


def payload(obj):
    if isinstance(obj, Memo):
        return {'title':obj.title, 'content':obj.content}
    return obj.document


def remember(obj, before):
    """Call under the parent row lock. Do not retain unrelated metadata."""
    if before == payload(obj):
        return
    scope = {'memo':obj} if isinstance(obj, Memo) else {'diagram':obj}
    size = len(json.dumps(before, ensure_ascii=False).encode())
    if size > CAP:
        return
    rows = EditHistory.objects.filter(**scope)
    rows.create(**scope, data=before, size=size)
    keep, total = [], 0
    for pk, length in rows.filter(saved__gte=since()).values_list('pk','size')[:COUNT]:
        if total + length > CAP:
            break
        total += length
        keep.append(pk)
    rows.exclude(pk__in=keep).delete()


@login_required
@private_data
@require_http_methods(['GET','POST'])
@transaction.atomic
def history(request, kind, source):
    user = request.user
    if kind not in ('memo','diagram') or (kind == 'memo' and source > 2**63-1):
        raise Http404
    memo = kind == 'memo'
    records = Memo.objects if memo else Diagram.objects
    if request.method == 'POST':
        if request.POST.get('owner') != str(user.pk):
            return HttpResponse('アカウントを確認してください。',status=409)
        lock_owner(user)
        records = records.select_for_update()
    identity = {'pk':source} if memo else {'public_id':source}
    obj = get_object_or_404(records, user=user, **identity)
    rows = EditHistory.objects.filter(saved__gte=since(), **{kind:obj})
    key = request.POST.get('version','') if request.method=='POST' else request.GET.get('version','')
    if key or request.method == 'POST':
        if not key.isascii() or not key.isdigit() or len(key)>18:
            raise Http404
        entry = get_object_or_404(rows, pk=key)
    else:
        entry = rows.first()
    if request.method == 'POST':
        data = entry.data
        if memo:
            copy = Memo.objects.create(user=user, title=data['title'][:195]+'（復元）',
                                       content=data['content'], memo_type_id=obj.memo_type_id, folder_id=obj.folder_id)
            target = reverse('memo_detail',args=[copy.pk])
        else:
            try:
                validate(data)
                copy = create_diagram(user, dict(data,title=data['title'][:95]+'（復元）'))
            except Invalid:
                return HttpResponse('図の内容または保存できる件数を確認してください。',status=409)
            target = reverse('workspace_edit',args=[copy.public_id])
        messages.success(request, '以前の版を別のコピーに復元しました。')
        return redirect(target)
    current = payload(obj)
    previous = entry.data if entry else None
    summary = ''
    if previous:
        if memo:
            summary = f"本文 {len(previous['content']):,}文字 → {len(current['content']):,}文字"
        else:
            old = {i['id']:i for i in previous['items']}
            new = {i['id']:i for i in current['items']}
            changed = sum(old[k]!=new[k] for k in old.keys() & new.keys())
            summary = f'追加 {len(new.keys()-old.keys())} ・ 変更 {changed} ・ 削除 {len(old.keys()-new.keys())}'
    template = 'app/life/history.html' if memo else 'app/diagrams/history.html'
    return render(request,template,dict(
        memo=memo, current=current, previous=previous, entry=entry, summary=summary,
        versions=rows.only('pk','saved')[:COUNT],
        back=reverse('memo_detail',args=[obj.pk]) if memo else reverse('workspace_list')))
