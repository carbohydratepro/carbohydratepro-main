"""認証、所有者、同時更新の検査を共通化した転記画面。"""

import uuid
from datetime import datetime, time, timedelta
from typing import NamedTuple, TypedDict

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import QuerySet
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.http import require_http_methods

from app.cooking.quantities import scaled_lines, servings
from app.models import (
    Category,
    CookingDish,
    DeliveryReceipt,
    Memo,
    PaymentMethod,
    PurchaseLink,
    ShoppingItem,
    Task,
    Transaction,
)
from app.panels import private_data
from app.task.models import TempTaskItem
from app.task.services import get_or_create_default_set
from project.form_types import model_choice
from project.request_types import signed_in_user

from .forms import ListForm, NoteForm, PriceChoices, ReceiptForm, ScheduleForm


class ScheduleUndo(TypedDict):
    """セッションに保存する転記直後の状態と取り消し期限。"""

    owner: int
    tasks: dict[str, str]
    todos: dict[str, list[str]]
    expires: int


def stamp(obj: Task | TempTaskItem) -> str:
    """操作後の変更を検知するための値を作る。"""

    def canonical(value: object) -> str:
        return timezone.localtime(value).isoformat() if isinstance(value, datetime) else str(value)

    content = tuple(canonical(getattr(obj, f.attname)) for f in obj._meta.concrete_fields)
    return salted_hmac("life.undo", repr(content), algorithm="sha256").hexdigest()


@login_required
@private_data
@require_http_methods(["GET", "POST"])
@transaction.atomic
def link(request: HttpRequest, kind: str, source: int = 0) -> HttpResponse:
    """既存データから別の機能へ転記する。"""
    user = request.user
    data = request.POST if request.method == "POST" else None
    if data is not None and data.get("owner") != str(user.pk):
        return HttpResponse("アカウントを確認してください。", status=409)
    if source > 2**63 - 1:
        raise Http404
    if data is not None:
        # Serialize duplicate submissions, including two open tabs.
        get_user_model().objects.select_for_update().only("pk").get(pk=user.pk)
    if kind == "receipt" and not source:
        return _receipt(request)
    if (kind == "schedule" and not source) or (kind == "noteplan" and source):
        return _schedule(request, kind, source)
    if kind == "undo-schedule" and data is not None:
        return _undo_schedule(request)
    if kind == "ingredients" and source:
        return _ingredients(request, kind, source)
    if kind == "note" and source:
        return _note_task(request, kind, source)
    raise Http404


class LinkPage(NamedTuple):
    """転記内容に合わせて変わる説明と操作。"""

    title: str
    hint: str
    back: str
    action: str


def _page(request: HttpRequest, kind: str, form: forms.Form, page: LinkPage) -> HttpResponse:
    title, hint, back, action = page
    form.label_suffix = ""
    for field in form.fields.values():
        if not isinstance(
            field.widget, (forms.CheckboxSelectMultiple, forms.CheckboxInput, forms.HiddenInput)
        ):
            field.widget.attrs["class"] = "form-control"
    return render(
        request,
        "app/life/link.html",
        {
            "form": form,
            "heading": title,
            "hint": hint,
            "back": back,
            "submit": action,
            "kind": kind,
            "today": timezone.localdate(),
            "nearby": timezone.localdate() + timedelta(days=-1 if kind == "receipt" else 1),
        },
    )


def _receipt(request: HttpRequest) -> HttpResponse:
    user = request.user
    data = request.POST if request.method == "POST" else None
    title, back, action = "家計簿にまとめて記録", reverse("shopping_list"), "支出を確定する"
    hint = "購入済みの一時商品を選び、レシートの合計を入力します。記録済みの商品は除外します。"
    rows = ShoppingItem.objects.filter(
        user=user, frequency="one_time", is_checked=True, purchase_link__isnull=True
    )
    chosen = [
        int(i) for i in request.GET.getlist("items") if i.isascii() and i.isdigit() and len(i) <= 18
    ]
    selected = rows.filter(pk__in=chosen) if chosen else rows
    form = ReceiptForm(data, initial={"items": list(selected.values_list("pk", flat=True))})
    items = model_choice(form, "items", ShoppingItem)
    items.widget = PriceChoices()
    items.queryset = rows
    items.label_from_instance = lambda obj: (
        obj.title + (f"（{obj.price:,.0f}円）" if obj.price else "")
    )
    model_choice(form, "payment", PaymentMethod).queryset = PaymentMethod.objects.filter(
        user=user, hidden=False
    )
    model_choice(form, "category", Category).queryset = Category.objects.filter(
        user=user, hidden=False
    )
    if data is not None and form.is_valid():
        return _save_receipt(request, form)
    return _page(request, "receipt", form, LinkPage(title, hint, back, action))


def _save_receipt(request: HttpRequest, form: ReceiptForm) -> HttpResponse:
    user = signed_in_user(request)
    clean = form.cleaned_data
    ids = [s.pk for s in clean["items"]]
    checked = list(
        ShoppingItem.objects.select_for_update().filter(
            user=user, pk__in=ids, frequency="one_time", is_checked=True
        )
    )
    if len(checked) != len(ids) or PurchaseLink.objects.filter(item_id__in=ids).exists():
        return HttpResponse("購入状態が変わりました。リストを確認してください。", status=409)
    paid = timezone.make_aware(datetime.combine(clean["day"], timezone.localtime().time()))
    expense = Transaction.objects.create(
        user=user,
        date=paid,
        transaction_type="expense",
        amount=clean["total"],
        purpose=clean["purpose"],
        major_category="variable",
        category=clean["category"],
        payment_method=clean["payment"],
        purpose_description="\n".join(s.title for s in checked),
    )
    PurchaseLink.objects.bulk_create([PurchaseLink(item=s, receipt=expense) for s in checked])
    messages.success(request, f"{len(ids)}件をまとめて家計簿に記録しました。")
    return redirect(
        reverse("expense_list") + clean["day"].strftime("?view_mode=month&target_date=%Y-%m")
    )


def _schedule(request: HttpRequest, kind: str, source: int) -> HttpResponse:
    user = signed_in_user(request)
    data = request.POST if request.method == "POST" else None
    note = get_object_or_404(Memo, pk=source, user=user) if source else None
    title = "メモを予定にする" if note else "ToDoを予定にする"
    back = reverse("memo_detail", args=[source]) if note else reverse("temp_task_board")
    action = "予定に登録する"
    hint = (
        "メモのタイトルを使います。元のメモは残ります。"
        if note
        else "開始時刻を省略すると終日になります。"
    )
    rows = TempTaskItem.objects.filter(user=user).exclude(status="done")
    form = _schedule_form(request, note, rows)
    if data is not None and form.is_valid():
        return _create_schedule(request, form, rows, note, back)
    return _page(request, kind, form, LinkPage(title, hint, back, action))


def _schedule_form(
    request: HttpRequest, note: Memo | None, rows: QuerySet[TempTaskItem]
) -> ScheduleForm:
    data = request.POST if request.method == "POST" else None
    chosen = request.GET.get("todo", "")
    initial: dict[str, uuid.UUID | TempTaskItem] = {"submission": uuid.uuid4()}
    if chosen.isascii() and chosen.isdigit() and len(chosen) <= 18:
        initial["todo"] = get_object_or_404(rows, pk=chosen)
    form = ScheduleForm(data, initial=initial)
    if note:
        for key in ("todo", "additional", "keep"):
            del form.fields[key]
        form.fields["title"] = forms.CharField(
            label="予定名", initial=note.title[:200], max_length=200
        )
        form.order_fields(["title", "day", "start"])
    else:
        for key in ("todo", "additional"):
            field = model_choice(form, key, TempTaskItem)
            field.queryset = rows
            field.label_from_instance = lambda obj: obj.title
    if not note:
        form.order_fields(["todo", "additional", "day", "start", "keep"])
    return form


def _selected_todos(
    form: ScheduleForm, rows: QuerySet[TempTaskItem], note: Memo | None
) -> list[TempTaskItem]:
    if note is not None:
        return []
    selected = [form.cleaned_data["todo"], *form.cleaned_data["additional"]]
    ids = {todo.pk for todo in selected}
    todos = list(rows.select_for_update().filter(pk__in=ids))
    if len(todos) != len(ids):
        raise Http404
    return todos


def _create_schedule(
    request: HttpRequest,
    form: ScheduleForm,
    rows: QuerySet[TempTaskItem],
    note: Memo | None,
    back: str,
) -> HttpResponse:
    """重複送信と所有権を確認し、転記と取り消し情報を一緒に記録する。"""
    user = signed_in_user(request)
    clean = form.cleaned_data
    if clean.get("submission"):
        _, created = DeliveryReceipt.objects.get_or_create(user=user, key=clean["submission"])
        if not created:
            messages.info(request, "この予定は登録済みです。")
            return redirect(back)
    todos = _selected_todos(form, rows, note)
    start = timezone.make_aware(datetime.combine(clean["day"], clean["start"] or time.min))
    end = start + timedelta(hours=1) if clean["start"] else start.replace(hour=23, minute=59)
    undo: ScheduleUndo = {
        "owner": user.pk,
        "tasks": {},
        "todos": {},
        "expires": int(timezone.now().timestamp()) + 600,
    }
    for name in [clean["title"]] if note else [t.title for t in todos]:
        task = Task.objects.create(
            user=user, title=name, all_day=not clean["start"], start_date=start, end_date=end
        )
        undo["tasks"][str(task.pk)] = stamp(task)
    if not clean.get("keep"):
        _complete_todos(todos, undo)
    request.session["schedule_undo"] = undo
    messages.success(request, f"{len(undo['tasks'])}件の予定を登録しました。")
    return redirect(reverse("task_list") + "?view_mode=day&target_date=" + clean["day"].isoformat())


def _complete_todos(todos: list[TempTaskItem], undo: ScheduleUndo) -> None:
    for todo in todos:
        status = todo.status
        todo.status = "done"
        todo.save(update_fields=["status", "updated_at"])
        undo["todos"][str(todo.pk)] = [stamp(todo), status]


def _undo_schedule(request: HttpRequest) -> HttpResponse:
    user = request.user
    undo = request.session.pop("schedule_undo", {})
    if undo.get("owner") != user.pk or undo.get("expires", 0) < timezone.now().timestamp():
        return HttpResponse("取り消し期限を過ぎました。", status=409)
    tasks = list(Task.objects.select_for_update().filter(user=user, pk__in=undo["tasks"]))
    todos = list(TempTaskItem.objects.select_for_update().filter(user=user, pk__in=undo["todos"]))
    if (
        {str(t.pk): stamp(t) for t in tasks} != undo["tasks"]
        or {str(t.pk): stamp(t) for t in todos} != {k: v[0] for k, v in undo["todos"].items()}
        or any(t.recurring_instances.exists() for t in tasks)
    ):
        return HttpResponse("登録後の変更があるため取り消せません。", status=409)
    for task in tasks:
        task.delete()
    for todo in todos:
        todo.status = undo["todos"][str(todo.pk)][1]
        todo.save(update_fields=["status", "updated_at"])
    messages.success(request, "直前の予定への転記を取り消しました。")
    return redirect("task_list")


def _ingredients(request: HttpRequest, kind: str, source: int) -> HttpResponse:
    user = request.user
    data = request.POST if request.method == "POST" else None
    dish = get_object_or_404(CookingDish, user=user, pk=source)
    title, back, action = (
        "材料を買い物リストへ",
        reverse("cooking_detail", args=[source]),
        "選んだ材料を追加",
    )
    hint = dish.title + " の材料から選びます。未購入の同じ商品は除外しています。"
    people = servings(request)
    if dish.servings and people:
        back += f"?people={people}"
        hint = f"{dish.title}（{people}人分）の材料です。未購入の同じ商品は除外しています。"
    form = _ingredient_form(request, dish, people)
    if data is not None and form.is_valid():
        for line in set(form.cleaned_data["lines"]):
            ShoppingItem.objects.create(
                user=user, title=line, frequency="one_time", memo=dish.title
            )
        messages.success(request, "選んだ材料を追加しました。")
        return redirect("shopping_list")
    return _page(request, kind, form, LinkPage(title, hint, back, action))


def _ingredient_form(request: HttpRequest, dish: CookingDish, people: int | None) -> ListForm:
    user = request.user
    data = request.POST if request.method == "POST" else None
    choices = list(
        dict.fromkeys(s.strip() for s in scaled_lines(dish, people) if 0 < len(s.strip()) <= 200)
    )
    present = set(
        ShoppingItem.objects.filter(user=user, is_checked=False, title__in=choices).values_list(
            "title", flat=True
        )
    )
    form = ListForm(data)
    options = form.fields["lines"]
    if not isinstance(options, forms.MultipleChoiceField):
        raise TypeError("材料の選択欄を確認してください。")
    options.choices = [(s, s) for s in choices if s not in present]
    return form


def _note_task(request: HttpRequest, kind: str, source: int) -> HttpResponse:
    user = signed_in_user(request)
    data = request.POST if request.method == "POST" else None
    note = get_object_or_404(Memo, user=user, pk=source)
    title, back, action = "メモからToDoを作成", reverse("memo_detail", args=[source]), "ToDoに追加"
    hint = "メモは変更しません。必要な部分を編集して追加できます。"
    form = NoteForm(data, initial={"title": note.title})
    if data is not None and form.is_valid():
        TempTaskItem.objects.create(
            user=user, task_set=get_or_create_default_set(user), title=form.cleaned_data["title"]
        )
        messages.success(request, "ToDoに追加しました。")
        return redirect("temp_task_board")
    return _page(request, kind, form, LinkPage(title, hint, back, action))
