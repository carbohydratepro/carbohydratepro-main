"""定型入力の保存・並べ替えと削除。"""

from django.contrib.auth import get_user_model
from django.db.models import QuerySet
from django.http import HttpRequest, JsonResponse

from app.expenses.models import Category, PaymentMethod
from app.models import QuickTemplate

from .forms import EntryForm
from .responses import INVALID, error


def _save_template(
    request: HttpRequest, rows: QuerySet[QuickTemplate], selected: QuickTemplate | None
) -> JsonResponse | None:
    user = request.user
    form = EntryForm(request.POST)
    if not form.is_valid():
        return error("タイトルや入力内容を確認してください。")
    data = form.cleaned_data
    kind, title = data["kind"], data["title"]
    values: dict[str, str] = {}
    if kind in ("expense", "income"):
        if not data["amount"] or len(title) > 100:
            return error("用途は100文字以内、金額は1〜99,999,999円で入力してください。")
        if not (
            Category.objects.filter(user=user, hidden=False, pk=data["category"]).exists()
            and PaymentMethod.objects.filter(user=user, hidden=False, pk=data["payment"]).exists()
        ):
            return error("カテゴリと支払方法を確認してください。")
        values.update(
            amount=str(int(data["amount"])),
            category=str(data["category"]),
            payment=str(data["payment"]),
        )
    elif kind == "memo":
        values["content"] = data["content"]
    elif kind == "task" and data["start"]:
        values["start"] = data["start"].strftime("%H:%M")
    # Never persist a fixed date, request metadata or fields from other kinds.
    if rows.filter(kind=kind, title=title).exclude(pk=selected.pk if selected else None).exists():
        return error("同じ種類・名前の定型があります。別の名前で保存してください。", 409)
    if selected:
        selected.kind, selected.title, selected.values = kind, title, values
        selected.save(update_fields=["kind", "title", "values"])
    elif rows.count() >= 8:
        return error("定型は8件までです。使わない定型を削除してください。")
    else:
        QuickTemplate.objects.create(user=user, kind=kind, title=title, values=values)
    return None


def templates(request: HttpRequest, op: str) -> JsonResponse:
    """本人用の定型入力を作成・編集し固定順を管理する。"""
    user = request.user
    rows = QuickTemplate.objects.filter(user=user).order_by("-pinned", "position", "-pk")
    if op != "templates":
        get_user_model().objects.select_for_update().only("pk").get(pk=user.pk)
    key = request.POST.get("id", "")
    selected = None
    if key or op in ("template_pin", "template_up"):
        if not key.isascii() or not key.isdigit() or len(key) > 18:
            return error(INVALID, 404)
        selected = rows.filter(pk=int(key)).first()
        if not selected:
            return error(INVALID, 404)
    if op == "template_pin" and selected is not None:
        if not selected.pinned and rows.filter(pinned=True).count() >= 3:
            return error("ホームに固定できる定型は3件までです。")
        selected.pinned = not selected.pinned
        selected.position = 1 + min(
            65000,
            max(rows.filter(pinned=selected.pinned).values_list("position", flat=True), default=0),
        )
        selected.save(update_fields=["pinned", "position"])
    elif op == "template_up" and selected is not None:
        _move_up(rows, selected)
    elif op == "template_delete":
        if selected is None or not rows.filter(pk=selected.pk).delete()[0]:
            return error(INVALID, 404)
    elif op == "template_save":
        problem = _save_template(request, rows, selected)
        if problem is not None:
            return problem
    return JsonResponse(
        {
            "templates": [
                {
                    "id": str(row.pk),
                    "pinned": row.pinned,
                    "values": dict(row.values, kind=row.kind, title=row.title),
                }
                for row in rows[:8]
            ]
        }
    )


def _move_up(rows: QuerySet[QuickTemplate], selected: QuickTemplate) -> None:
    group = list(rows.filter(pinned=selected.pinned))
    pos = group.index(selected)
    if pos:
        group[pos], group[pos - 1] = group[pos - 1], group[pos]
    for index, item in enumerate(group, 1):
        item.position = index
    QuickTemplate.objects.bulk_update(group, ["position"])
