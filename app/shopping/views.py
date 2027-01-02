"""買い物一覧の操作画面。"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from app.panels import panel, with_list
from project.request_types import signed_in_user

from ..bulk_delete import bulk_delete_response
from ..deletion import archive_and_delete, archive_and_delete_queryset
from . import selectors, services
from .forms import ShoppingItemForm
from .models import ShoppingItem


@login_required
@panel
def shopping_list(request: HttpRequest) -> HttpResponse:
    """買うものリスト一覧表示"""
    search_query = request.GET.get("search", "")
    shopping_items = selectors.get_shopping_items(signed_in_user(request), search_query)
    one_time_items = list(selectors.get_one_time_items(shopping_items))
    recurring_items = list(selectors.get_recurring_items(shopping_items))

    return render(
        request,
        "app/shopping/list.html",
        {
            "one_time_items": one_time_items,
            "recurring_items": recurring_items,
            "search_query": search_query,
            "total_count": len(one_time_items) + len(recurring_items),
            "has_checked_one_time": any(item.is_checked for item in one_time_items),
        },
    )


@login_required
@with_list(shopping_list)
def create_shopping_item(request: HttpRequest) -> HttpResponse:
    """買うものリスト新規作成"""
    if request.method == "POST":
        form = ShoppingItemForm(request.POST)
        if form.is_valid():
            shopping_item = form.save(commit=False)
            shopping_item.user = signed_in_user(request)
            shopping_item.save()
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"success": True})
            return redirect("shopping_list")
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"success": False, "errors": form.errors})
    else:
        form = ShoppingItemForm()

    return render(request, "app/shopping/create_modal.html", {"form": form})


@login_required
@with_list(shopping_list)
def edit_shopping_item(request: HttpRequest, item_id: int) -> HttpResponse:
    """買うものリスト編集"""
    shopping_item = get_object_or_404(ShoppingItem, id=item_id, user=request.user)

    if request.method == "POST":
        form = ShoppingItemForm(request.POST, instance=shopping_item)
        if form.is_valid():
            form.save()
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"success": True})
            return redirect("shopping_list")
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"success": False, "errors": form.errors})
    else:
        form = ShoppingItemForm(instance=shopping_item)

    return render(
        request, "app/shopping/edit_modal.html", {"form": form, "shopping_item": shopping_item}
    )


@login_required
@with_list(shopping_list)
def delete_shopping_item(request: HttpRequest, item_id: int) -> HttpResponse:
    """買うものリスト削除"""
    owner = signed_in_user(request)

    shopping_item = get_object_or_404(ShoppingItem, id=item_id, user=owner)

    if request.method == "POST":
        archive_and_delete(shopping_item, owner)
        if request.headers.get("X-App-View") == "1":
            return JsonResponse({"success": True})
        messages.success(request, "買いものを削除しました。ごみ箱から元に戻せます。")
        return redirect("shopping_list")

    return redirect("shopping_list")


@login_required
def update_shopping_count(request: HttpRequest, item_id: int) -> JsonResponse:
    """残数・不足数の更新（Ajax用）"""
    if request.method == "POST":
        shopping_item = get_object_or_404(ShoppingItem, id=item_id, user=request.user)
        field_type = request.POST.get("field_type", "")
        action = request.POST.get("action", "")
        services.update_item_count(shopping_item, field_type, action)
        return JsonResponse(
            {
                "success": True,
                "remaining_count": shopping_item.remaining_count,
                "threshold_count": shopping_item.threshold_count,
                "status": shopping_item.get_status_display(),
                "status_code": shopping_item.status,
            }
        )

    return JsonResponse({"success": False})


@login_required
def toggle_check_shopping_item(request: HttpRequest, item_id: int) -> JsonResponse:
    """購入済みトグル（Ajax用）"""
    if request.method == "POST":
        item = get_object_or_404(ShoppingItem, id=item_id, user=request.user)
        desired = request.POST.get("checked")
        item.is_checked = desired == "1" if desired in ("0", "1") else not item.is_checked
        item.save(update_fields=["is_checked"])
        return JsonResponse({"success": True, "is_checked": item.is_checked})
    return JsonResponse({"success": False})


@login_required
@with_list(shopping_list)
def clear_checked_shopping_items(request: HttpRequest) -> HttpResponse:
    """購入済みの一時アイテムを一括削除"""
    owner = signed_in_user(request)

    if request.method == "POST":
        queryset = ShoppingItem.objects.filter(
            user=owner,
            frequency="one_time",
            is_checked=True,
        )
        deleted_count = archive_and_delete_queryset(queryset, owner)
        if request.headers.get("X-App-View") == "1":
            return JsonResponse({"success": True})
        if deleted_count:
            messages.success(request, f"{deleted_count}件を削除しました。ごみ箱から元に戻せます。")
    return redirect("shopping_list")


@login_required
def bulk_delete_shopping_items(request: HttpRequest) -> JsonResponse:
    """買い物アイテムの一括削除（選択モード用）"""

    return bulk_delete_response(request, ShoppingItem)
