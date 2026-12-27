from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.views.decorators.vary import vary_on_headers

from .directories import descendants, folder_path, owned_folder
from app.panels import with_list
from .views import memo_list
from .directory_forms import DirectoryActionForm
from .directory_services import change_directory
from .models import Memo, MemoFolder


def folder_url(folder_id: int | None) -> str:
    return reverse('memo_list') + (f'?folder={folder_id}' if folder_id else '')


@login_required
@never_cache
@vary_on_headers('X-Requested-With')
def memo_detail(request: HttpRequest, memo_id: int) -> HttpResponse:
    fragment = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    template = 'app/memo/_detail.html' if fragment else 'app/memo/detail.html'
    memo = get_object_or_404(Memo.objects.select_related('memo_type', 'folder'), pk=memo_id, user=request.user)
    folders = list(MemoFolder.objects.filter(user=request.user)) if memo.folder_id and not fragment else []
    return render(request, template, {
        'fragment': fragment, 'memo': memo, 'breadcrumbs': folder_path(memo.folder, folders) if folders else [],
        'back_url': folder_url(memo.folder_id),
    })


@login_required
@never_cache
@vary_on_headers('X-Requested-With')
@with_list(memo_list)
@require_http_methods(['GET', 'POST'])
def directory_action(request: HttpRequest, kind: str, action: str, object_id: int | None = None) -> HttpResponse:
    fragment = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    template = 'app/memo/_directory_action.html' if fragment else 'app/memo/directory_action.html'
    if kind not in ('folder', 'memo') or action not in ('create', 'edit', 'copy', 'delete'):
        raise Http404
    if action == 'create' and kind != 'folder':
        raise Http404
    model = MemoFolder if kind == 'folder' else Memo
    source = get_object_or_404(model, pk=object_id, user=request.user) if object_id else None
    if not source and action != 'create':
        raise Http404
    folders = list(MemoFolder.objects.filter(user=request.user))
    parent_id = (source.parent_id if kind == 'folder' else source.folder_id) if source else None
    if not source and request.GET.get('folder'):
        parent_id = owned_folder(request.user, request.GET['folder']).pk
    name = (source.name if kind == 'folder' else source.title) if source else ''
    back_url = folder_url(parent_id)
    if action == 'delete':
        if request.method == 'POST':
            from ..deletion import archive_and_delete
            archive_and_delete(source, request.user)
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': True})
            messages.success(request, '削除しました。ごみ箱から元に戻せます。')
            return redirect(back_url)
        subtree = descendants(source, folders) if kind == 'folder' else []
        count = Memo.objects.filter(user=request.user, folder_id__in=[item.pk for item in subtree]).count() if subtree else 1
        return render(request, template, {
            'action': action, 'name': name, 'back_url': back_url, 'memo_count': count,
            'folder_count': len(subtree), 'heading': '削除の確認',
        })
    initial = {'name': name + (' のコピー' if action == 'copy' else ''), 'destination': str(parent_id or '')}
    form = DirectoryActionForm(request.POST if request.method == 'POST' else None,
                               initial=initial, folders=folders, is_memo=kind == 'memo')
    if request.method == 'POST' and form.is_valid():
        try:
            result = change_directory(request.user, kind=kind, object_id=object_id, action=action,
                                      name=form.cleaned_data['name'], destination_id=form.cleaned_data['destination'])
        except (ValidationError, IntegrityError, MemoFolder.DoesNotExist, Memo.DoesNotExist) as error:
            form.add_error(None, error if isinstance(error, ValidationError) else '対象が変更されました。再読み込みしてお試しください。')
        else:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': True})
            return redirect(folder_url(result.parent_id if kind == 'folder' else result.folder_id))
    if request.method == 'POST' and request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'success': False, 'errors': form.errors})
    return render(request, template, {
        'form': form, 'action': action, 'back_url': back_url,
        'heading': {'create': '新しいフォルダー', 'edit': '名前・保存先を変更', 'copy': '複製'}[action],
    })
