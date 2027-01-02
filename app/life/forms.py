"""クイック入力・転記フォーム。"""

from datetime import date

from django import forms
from django.db.models import QuerySet
from django.utils import timezone

from app.expenses.models import Category, PaymentMethod
from app.shopping.models import ShoppingItem
from app.task.models import TempTaskItem


class EntryForm(forms.Form):
    """クイック登録に使う入力値。"""

    title = forms.CharField(max_length=200)
    kind = forms.ChoiceField(
        choices=[(k, k) for k in ("todo", "memo", "shopping", "task", "expense", "income")]
    )
    content = forms.CharField(max_length=10000, required=False)
    day = forms.DateField(required=False, input_formats=["%Y-%m-%d"])
    start = forms.TimeField(required=False, input_formats=["%H:%M"])
    amount = forms.DecimalField(
        max_digits=10, decimal_places=0, min_value=1, max_value=99999999, required=False
    )
    category = forms.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    payment = forms.IntegerField(min_value=1, max_value=2**63 - 1, required=False)


class ScheduleForm(forms.Form):
    """ToDoを予定に変換する日付と時刻の条件。"""

    submission = forms.UUIDField(required=False, widget=forms.HiddenInput)
    additional = forms.ModelMultipleChoiceField(
        queryset=TempTaskItem.objects.none(),
        required=False,
        label="ほかのToDoも追加",
        widget=forms.CheckboxSelectMultiple,
    )
    keep = forms.BooleanField(required=False, label="元のToDoを未完了で残す（オフなら完了に移動）")
    todo = forms.ModelChoiceField(queryset=TempTaskItem.objects.none(), label="予定にするToDo")
    day = forms.DateField(
        label="予定日",
        initial=timezone.localdate,
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    start = forms.TimeField(
        label="開始時刻（空欄で終日）",
        required=False,
        widget=forms.TimeInput(attrs={"type": "time"}),
    )

    def clean_additional(self) -> QuerySet[TempTaskItem]:
        """予定に追加できるToDoの数を確認する。"""
        value = self.cleaned_data["additional"]
        if len(value) > 29:
            raise forms.ValidationError("追加は29件までです。")
        return value

    def clean_day(self) -> date:
        """予定日を表示可能な範囲に限定する。"""
        day = self.cleaned_data["day"]
        if not 1900 <= day.year <= 9998:
            raise forms.ValidationError("予定日を確認してください。")
        return day


class PriceChoices(forms.CheckboxSelectMultiple):
    """購入金額を選ぶチェックボックス。"""

    def optgroups(
        self, name: str, value: list[str], attrs: dict[str, object] | None = None
    ) -> list[tuple[str | None, list[dict[str, object]], int | None]]:
        """Django が作成した選択肢に価格のある商品の金額だけを付ける。"""
        groups = super().optgroups(name, value, attrs)
        for _, options, _index in groups:
            for option in options:
                item = getattr(option["value"], "instance", None)
                if isinstance(item, ShoppingItem) and item.price is not None:
                    option["attrs"]["data-yen"] = str(item.price)
        return groups


class ReceiptForm(forms.Form):
    """購入済み項目の家計簿への転記条件。"""

    day = forms.DateField(
        label="購入日",
        initial=timezone.localdate,
        required=False,
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )

    def clean_day(self) -> date:
        """記録日が許容範囲内にあることを確認する。"""
        day = self.cleaned_data["day"] or timezone.localdate()
        if not 1900 <= day.year <= 9998:
            raise forms.ValidationError("購入日を確認してください。")
        return day

    items = forms.ModelMultipleChoiceField(
        queryset=ShoppingItem.objects.none(),
        label="購入済みの商品",
        widget=forms.CheckboxSelectMultiple,
    )
    total = forms.IntegerField(label="支払合計（円・税込）", min_value=1, max_value=99999999)
    purpose = forms.CharField(label="用途", initial="買い物", max_length=100)
    category = forms.ModelChoiceField(queryset=Category.objects.none(), label="カテゴリ")
    payment = forms.ModelChoiceField(queryset=PaymentMethod.objects.none(), label="支払方法")


class ListForm(forms.Form):
    """一覧から転記する項目の選択条件。"""

    lines = forms.MultipleChoiceField(label="追加する材料", widget=forms.CheckboxSelectMultiple)


class NoteForm(forms.Form):
    """メモから予定を作るための入力条件。"""

    title = forms.CharField(label="やること", max_length=200)
