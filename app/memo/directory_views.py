"""メモの階層表示と操作画面。"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.views.decorators.vary import vary_on_headers

from app.panels import with_list
from project.request_types import signed_in_user

from ..deletion import archive_and_delete
from .directories import descendants, folder_path, folder_url, owned_folder
from .directory_forms import DirectoryActionForm
from .directory_services import DirectoryChange, change_directory
from .models import Memo, MemoFolder
from .views import memo_list


@login_required
@never_cache
@vary_on_headers("X-Requested-With")
def memo_detail(request: HttpRequest, memo_id: int) -> HttpResponse:
    """本人が閲覧できるメモの本文を返す。"""
    fragment = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    template = "app/memo/_detail.html" if fragment else "app/memo/detail.html"
    memo = get_object_or_404(
        Memo.objects.select_related("memo_type", "folder"), pk=memo_id, user=request.user
    )
    folders = (
        list(MemoFolder.objects.filter(user=request.user))
        if memo.folder_id and not fragment
        else []
    )
    return render(
        request,
        template,
        {
            "fragment": fragment,
            "memo": memo,
            "breadcrumbs": folder_path(memo.folder, folders) if folders else [],
            "back_url": folder_url(memo.folder_id),
        },
    )


def _initial_values(
    request: HttpRequest, source: MemoFolder | Memo | None
) -> tuple[int | None, str]:
    if isinstance(source, MemoFolder):
        return source.parent_id, source.name
    if isinstance(source, Memo):
        return source.folder_id, source.title
    folder = request.GET.get("folder")
    return (owned_folder(signed_in_user(request), folder).pk if folder else None), ""


@login_required
@never_cache
@vary_on_headers("X-Requested-With")
@with_list(memo_list)
@require_http_methods(["GET", "POST"])
def directory_action(
    request: HttpRequest, kind: str, action: str, object_id: int | None = None
) -> HttpResponse:
    """フォルダーとメモに対する管理操作を受け付ける。"""
    owner = signed_in_user(request)
    fragment = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    template = "app/memo/_directory_action.html" if fragment else "app/memo/directory_action.html"
    if kind not in ("folder", "memo") or action not in ("create", "edit", "copy", "delete"):
        raise Http404
    if action == "create" and kind != "folder":
        raise Http404
    source = (
        get_object_or_404(MemoFolder if kind == "folder" else Memo, pk=object_id, user=owner)
        if object_id
        else None
    )
    if not source and action != "create":
        raise Http404
    folders = list(MemoFolder.objects.filter(user=owner))
    parent_id, name = _initial_values(request, source)
    back_url = folder_url(parent_id)
    if action == "delete":
        return _delete_directory_item(request, source, folders, template, back_url)
    form = DirectoryActionForm(
        request.POST if request.method == "POST" else None,
        initial={
            "name": name + (" のコピー" if action == "copy" else ""),
            "destination": str(parent_id or ""),
        },
        folders=folders,
        is_memo=kind == "memo",
    )
    if request.method == "POST" and form.is_valid():
        try:
            result = change_directory(
                owner,
                DirectoryChange(
                    kind=kind,
                    object_id=object_id,
                    action=action,
                    name=form.cleaned_data["name"],
                    destination_id=form.cleaned_data["destination"],
                ),
            )
        except (
            ValidationError,
            IntegrityError,
            MemoFolder.DoesNotExist,
            Memo.DoesNotExist,
        ) as error:
            form.add_error(
                None,
                error
                if isinstance(error, ValidationError)
                else "対象が変更されました。再読み込みしてお試しください。",
            )
        else:
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"success": True})
            return redirect(
                folder_url(result.parent_id if isinstance(result, MemoFolder) else result.folder_id)
            )
    if request.method == "POST" and request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"success": False, "errors": form.errors})
    return render(
        request,
        template,
        {
            "form": form,
            "action": action,
            "back_url": back_url,
            "heading": {"create": "新しいフォルダー", "edit": "名前・保存先を変更", "copy": "複製"}[
                action
            ],
        },
    )


def _delete_directory_item(
    request: HttpRequest,
    source: MemoFolder | Memo | None,
    folders: list[MemoFolder],
    template: str,
    back_url: str,
) -> HttpResponse:
    owner = signed_in_user(request)
    _, name = _initial_values(request, source)
    if source is None:
        raise Http404
    if request.method == "POST":
        archive_and_delete(source, owner)
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"success": True})
        messages.success(request, "削除しました。ごみ箱から元に戻せます。")
        return redirect(back_url)
    subtree = descendants(source, folders) if isinstance(source, MemoFolder) else []
    count = (
        Memo.objects.filter(user=owner, folder_id__in=[item.pk for item in subtree]).count()
        if subtree
        else 1
    )
    return render(
        request,
        template,
        {
            "action": "delete",
            "name": name,
            "back_url": back_url,
            "memo_count": count,
            "folder_count": len(subtree),
            "heading": "削除の確認",
        },
    )
