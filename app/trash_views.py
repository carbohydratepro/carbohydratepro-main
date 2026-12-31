"""削除済みデータ一覧と復元ビュー。"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .panels import private_data
from .deletion import TRASH_LIMIT, RestoreError, restore_deleted_item as restore_item
from .models import DeletedItem


@login_required
@private_data
def trash(request: HttpRequest) -> HttpResponse:
    rows = DeletedItem.objects.filter(user=request.user).defer('payload')
    kind = request.GET.get('kind', '')[:40]
    groups = rows.order_by('object_label').values_list('object_type', 'object_label').distinct()
    return render(request, 'app/trash/list.html', {
        'deleted_items': (rows.filter(object_type=kind) if kind else rows)[:TRASH_LIMIT],
        'groups': groups, 'kind': kind, 'limit': TRASH_LIMIT,
    })


@login_required
@private_data
@require_POST
def restore_deleted_item(request: HttpRequest, deleted_item_id: int) -> HttpResponse:
    deleted_item = get_object_or_404(DeletedItem, pk=deleted_item_id, user=request.user)
    try:
        restored = restore_item(deleted_item, request.user)
    except RestoreError as exc:
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"success": False, "error": str(exc)}, status=409)
        messages.error(request, str(exc))
        return redirect("trash")

    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"success": True, "id": restored.pk})

    messages.success(request, f"「{deleted_item.object_name}」を元に戻しました。")
    return redirect("trash")


def restore_url(deleted_item: DeletedItem) -> str:
    return reverse("restore_deleted_item", kwargs={"deleted_item_id": deleted_item.pk})
