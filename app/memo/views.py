"""メモの一覧と編集画面。"""

from collections.abc import Iterable

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.vary import vary_on_headers

from app.life.history import payload, remember
from app.panels import panel, with_list
from project.request_types import SettingsRequest, signed_in_user

from ..deletion import archive_and_delete
from . import selectors, services
from .directories import folder_path, folder_url, owned_folder
from .directory_bulk import bulk_delete_entries
from .forms import MemoForm, MemoTypeForm
from .models import Memo, MemoFolder, MemoType


@login_required
@never_cache
@vary_on_headers("X-Requested-With")
@panel
def memo_list(request: HttpRequest) -> HttpResponse:
    """メモ一覧表示（ページネーション付き）"""
    owner = signed_in_user(request)
    fragment = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    services.ensure_default_memo_types()
    memo_type_filter = request.GET.get("memo_type", "")
    search_query = request.GET.get("search", "")
    favorite_filter = request.GET.get("favorite", "")
    per_page_raw = request.GET.get("per_page", "20")
    per_page_options = ["10", "20", "50", "100"]
    per_page = int(per_page_raw) if per_page_raw in per_page_options else 20

    memos = selectors.get_memos(owner, memo_type_filter, search_query, favorite_filter)
    folders = list(MemoFolder.objects.filter(user=owner))
    current_folder = None
    if request.GET.get("folder"):
        current_folder = owned_folder(owner, request.GET["folder"])
    # 検索は全階層を対象にし、通常表示は現在のフォルダー直下だけを表示する。
    if not search_query:
        memos = memos.filter(folder=current_folder)
    memos = memos.select_related("folder").defer("content")
    page_obj = Paginator(memos, per_page).get_page(request.GET.get("page"))

    # 並び替えやページ境界はサーバー側で再計算し、同じ行だけを現在のDOMから再利用する。
    if fragment and request.method == "POST" and not search_query:
        _mark_unchanged(request, page_obj)

    return render(
        request,
        "app/memo/_list.html" if fragment else "app/memo/list.html",
        {
            "page_obj": page_obj,
            "memo_type_filter": memo_type_filter,
            "search_query": search_query,
            "favorite_filter": favorite_filter,
            "memo_type_choices": selectors.get_memo_types(owner),
            "per_page": per_page,
            "per_page_options": per_page_options,
            "current_folder": current_folder,
            "folders": [
                item
                for item in folders
                if item.parent_id == (current_folder.pk if current_folder else None)
            ],
            "breadcrumbs": folder_path(current_folder, folders) if current_folder else [],
        },
    )


@login_required
@with_list(memo_list)
def create_memo(request: HttpRequest) -> HttpResponse:
    """メモ新規作成"""
    owner = signed_in_user(request)
    services.ensure_default_memo_types()
    if request.method == "POST":
        form = MemoForm(request.POST, user=owner)
        if form.is_valid():
            memo = form.save(commit=False)
            memo.user = owner
            memo.save()
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"success": True})
            return redirect("memo_list")
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"success": False, "errors": form.errors})
    else:
        initial_folder = (
            owned_folder(owner, request.GET["folder"]) if request.GET.get("folder") else None
        )
        form = MemoForm(user=owner, initial={"folder": initial_folder})

    return render(request, "app/memo/create_modal.html", {"form": form})


@login_required
@with_list(memo_list)
@transaction.atomic
def edit_memo(request: HttpRequest, memo_id: int) -> HttpResponse:
    """メモ編集"""
    owner = signed_in_user(request)
    records = Memo.objects.select_for_update() if request.method == "POST" else Memo.objects.all()
    memo = get_object_or_404(records, id=memo_id, user=owner)
    version = request.POST.get("memo_version")
    if version is not None and version != memo.updated_date.isoformat():
        return JsonResponse(
            {
                "success": False,
                "errors": {
                    "__all__": [
                        "別の画面で更新されています。入力内容を控えて、最新のメモを開き直してください。"
                    ],
                },
            },
            status=409,
        )
    services.ensure_default_memo_types()

    if request.method == "POST":
        before = payload(memo)
        form = MemoForm(request.POST, instance=memo, user=owner)
        if form.is_valid():
            form.save()
            remember(memo, before)
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"success": True})
            return redirect("memo_list")
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"success": False, "errors": form.errors})
    else:
        form = MemoForm(instance=memo, user=owner)

    return render(request, "app/memo/edit_modal.html", {"form": form, "memo": memo})


@login_required
@with_list(memo_list)
def delete_memo(request: HttpRequest, memo_id: int) -> HttpResponse:
    """メモ削除"""
    owner = signed_in_user(request)

    memo = get_object_or_404(Memo, id=memo_id, user=owner)

    if request.method == "POST":
        destination = folder_url(memo.folder_id)
        archive_and_delete(memo, owner)
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"success": True})
        messages.success(request, "メモを削除しました。ごみ箱から元に戻せます。")
        return redirect(destination)

    return redirect("memo_list")


@login_required
def bulk_delete_memos(request: HttpRequest) -> JsonResponse:
    """メモの一括削除（選択モード用）"""

    return bulk_delete_entries(request)


@login_required
def toggle_memo_favorite(request: HttpRequest, memo_id: int) -> JsonResponse:
    """メモのお気に入り状態を切り替え（Ajax用）"""
    if request.method == "POST":
        memo = get_object_or_404(Memo.objects.only("is_favorite"), id=memo_id, user=request.user)
        desired = request.POST.get("favorite")
        memo.is_favorite = desired == "1" if desired in ("0", "1") else not memo.is_favorite
        memo.save(update_fields=["is_favorite", "updated_date"])
        return JsonResponse({"success": True, "is_favorite": memo.is_favorite})
    return JsonResponse({"success": False})


@login_required
def memo_settings(request: SettingsRequest) -> HttpResponse:
    """利用者が変更できるメモ種別を管理する。"""
    owner = signed_in_user(request)
    services.ensure_default_memo_types()
    memo_types = selectors.get_memo_types(owner).order_by("user", "name")
    if request.method == "POST":
        # 作成
        if "create_memo_type" in request.POST:
            count = MemoType.objects.filter(user=owner).count()
            if count >= 100:
                messages.error(request, "これ以上種別を追加できません（最大100件）。")
                return redirect("memo_settings")
            form = MemoTypeForm(request.POST)
            if form.is_valid():
                memo_type = form.save(commit=False)
                memo_type.user = owner
                memo_type.save()
                request.settings_saved = True
                messages.success(request, "種別を追加しました。")
            else:
                messages.error(request, "種別の作成に失敗しました。")
            return redirect("memo_settings")
        # 編集
        if "edit_memo_type" in request.POST:
            memo_type_id = request.POST.get("memo_type_id")
            memo_type = get_object_or_404(MemoType, id=memo_type_id, user=owner)
            form = MemoTypeForm(request.POST, instance=memo_type)
            if form.is_valid():
                form.save()
                request.settings_saved = True
                messages.success(request, "種別を更新しました。")
            else:
                messages.error(request, "種別の更新に失敗しました。")
            return redirect("memo_settings")
        # 削除
        if "delete_memo_type" in request.POST:
            memo_type_id = request.POST.get("memo_type_id")
            memo_type = get_object_or_404(MemoType, id=memo_type_id, user=owner)
            if memo_type.memos.exists():
                messages.error(request, "この種別を利用しているメモがあるため削除できません。")
            else:
                memo_type.delete()
                request.settings_saved = True
                messages.success(request, "種別を削除しました。")
            return redirect("memo_settings")

    return render(
        request,
        "app/memo/settings.html",
        {
            "memo_types": memo_types,
            "form": MemoTypeForm(),
        },
    )


def _mark_unchanged(request: HttpRequest, memos: Iterable[Memo]) -> None:
    known = set(request.headers.get("X-Memo-Rows", "").split(",")[:100])
    for memo in memos:
        stamp = f"{memo.pk}-{int(memo.updated_date.timestamp())}-{memo.updated_date.microsecond}"
        memo.unchanged = stamp in known
