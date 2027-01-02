"""取引と定期支払いの入力検証。"""

from decimal import Decimal
from typing import TYPE_CHECKING, ClassVar, Unpack

from django import forms
from django.contrib.auth.base_user import AbstractBaseUser
from django.db.models import Q
from django.utils import timezone

from project.form_types import (
    FormData,
    FormFiles,
    ModelOptions,
    exclude_empty_choice,
    model_choice,
)

from .models import Category, PaymentMethod, RecurringPayment, Transaction


def _set_amount(form: forms.BaseForm, amount: Decimal | None) -> None:
    """編集欄では整数の末尾の小数点とゼロを省く。"""
    if amount is not None:
        form.initial["amount"] = (
            amount.quantize(Decimal("1"))
            if amount == amount.to_integral_value()
            else amount.quantize(Decimal("0.01")).normalize()
        )


if TYPE_CHECKING:
    TransactionFormBase = forms.ModelForm[Transaction]
    PaymentMethodFormBase = forms.ModelForm[PaymentMethod]
    CategoryFormBase = forms.ModelForm[Category]
    RecurringPaymentFormBase = forms.ModelForm[RecurringPayment]
else:
    TransactionFormBase = forms.ModelForm
    PaymentMethodFormBase = forms.ModelForm
    CategoryFormBase = forms.ModelForm
    RecurringPaymentFormBase = forms.ModelForm


class TransactionForm(TransactionFormBase):
    """金額と利用可能な分類を確認する取引フォーム。"""

    class Meta:
        model = Transaction
        fields: ClassVar[list[str]] = [
            "date",
            "amount",
            "purpose",
            "transaction_type",
            "major_category",
            "category",
            "payment_method",
        ]
        labels: ClassVar[dict[str, str]] = {
            "date": "日付",
            "purpose": "用途",
            "amount": "金額",
            "transaction_type": "取引タイプ",
            "category": "カテゴリ",
            "major_category": "費用タイプ",
            "payment_method": "支払方法",
        }
        widgets: ClassVar[dict[str, forms.Widget]] = {
            "date": forms.DateInput(attrs={"type": "date", "class": "form-control datepicker"}),
            "amount": forms.NumberInput(
                attrs={"step": "1", "min": "0", "max": "99999999", "class": "form-control"}
            ),
            "purpose": forms.TextInput(attrs={"class": "form-control"}),
            "transaction_type": forms.Select(attrs={"class": "form-control"}),
            "major_category": forms.Select(attrs={"class": "form-control"}),
        }

    def __init__(
        self,
        data: FormData = None,
        files: FormFiles = None,
        *,
        user: AbstractBaseUser | None = None,
        **kwargs: Unpack[ModelOptions[Transaction]],
    ) -> None:
        super().__init__(data, files, **kwargs)

        # 新規作成時はデフォルトで今日の日付を設定（日本時間）
        if not self.instance.pk and not self.data:
            self.fields["date"].initial = timezone.localtime(timezone.now()).date()
            self.fields["transaction_type"].initial = "expense"
            self.fields["major_category"].initial = "variable"

        # ユーザーに基づいてクエリセットをフィルタリング
        if user is not None:
            model_choice(self, "payment_method", PaymentMethod).queryset = (
                PaymentMethod.objects.filter(user=user)
                .filter(Q(hidden=False) | Q(pk=self.instance.payment_method_id))
                .order_by("sort_order", "pk")
            )
            model_choice(
                self, "payment_method", PaymentMethod
            ).empty_label = None  # 空のラベルを非表示にする
            self.fields["payment_method"].required = True  # フィールドを必須にする
            model_choice(self, "category", Category).queryset = (
                Category.objects.filter(user=user)
                .filter(Q(hidden=False) | Q(pk=self.instance.category_id))
                .order_by("sort_order", "pk")
            )
            model_choice(self, "category", Category).empty_label = None  # 空のラベルを非表示にする
            self.fields["category"].required = True  # フィールドを必須にする

        for field_name in ("transaction_type", "major_category"):
            exclude_empty_choice(self, field_name)

        # すべてのフィールドに 'form-control' クラスを追加
        for field in self.fields.values():
            if "class" in field.widget.attrs:
                field.widget.attrs["class"] += " form-control"
            else:
                field.widget.attrs["class"] = "form-control"

        # 編集時に金額の小数点末尾を表示しないよう整形
        if self.instance.pk:
            _set_amount(self, self.instance.amount)

    def clean_amount(self) -> Decimal | None:
        """取引金額を許容範囲に限定する。"""
        amount = self.cleaned_data.get("amount")
        if amount is not None:
            if amount < 0:
                raise forms.ValidationError("金額は0以上である必要があります。")
            if amount > 99999999:
                raise forms.ValidationError("金額は99,999,999以下である必要があります。")
        return amount


class PaymentMethodForm(PaymentMethodFormBase):
    """支払方法の名称と表示設定。"""

    class Meta:
        model = PaymentMethod
        fields: ClassVar[list[str]] = ["name"]

    # bootstrap4対応で、classを指定
    def __init__(
        self,
        data: FormData = None,
        files: FormFiles = None,
        **kwargs: Unpack[ModelOptions[PaymentMethod]],
    ) -> None:
        super().__init__(data, files, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"
            field.widget.attrs["maxlength"] = "20"
        # エラーメッセージのカスタマイズ
        self.fields["name"].error_messages = {
            "max_length": "上限文字数は20です。",
            "required": "この項目は必須です。",
        }


class CategoryForm(CategoryFormBase):
    """カテゴリ名とグラフ色の入力条件。"""

    class Meta:
        model = Category
        fields: ClassVar[list[str]] = ["name", "chart_color"]

    def __init__(
        self,
        data: FormData = None,
        files: FormFiles = None,
        **kwargs: Unpack[ModelOptions[Category]],
    ) -> None:
        super().__init__(data, files, **kwargs)
        self.fields["name"].widget.attrs["class"] = "form-control"
        self.fields["name"].widget.attrs["maxlength"] = "20"
        self.fields["name"].error_messages = {
            "max_length": "上限文字数は20です。",
            "required": "この項目は必須です。",
        }
        self.fields["chart_color"].widget = forms.TextInput(
            attrs={
                "type": "color",
                "class": "form-control form-control-color",
                "style": "width: 60px; padding: 2px;",
            }
        )
        self.fields["chart_color"].required = False
        self.fields["chart_color"].label = "グラフ色"
        # If no color is set, show a default color in the picker
        if not self.instance.pk or not self.instance.chart_color:
            self.fields["chart_color"].initial = "#4ECDC4"

    def clean_chart_color(self) -> str:
        """グラフ用の色を検証する。"""
        color = self.cleaned_data.get("chart_color", "")
        if color and (len(color) != 7 or not color.startswith("#")):
            return ""
        return color


DAY_OF_WEEK_CHOICES = [
    (0, "月"),
    (1, "火"),
    (2, "水"),
    (3, "木"),
    (4, "金"),
    (5, "土"),
    (6, "日"),
]

DAY_OF_MONTH_CHOICES = [(i, str(i)) for i in range(1, 32)]


class RecurringPaymentForm(RecurringPaymentFormBase):
    """定期支払いの周期と実行日の入力条件。"""

    days_of_week = forms.MultipleChoiceField(
        choices=DAY_OF_WEEK_CHOICES,
        widget=forms.CheckboxSelectMultiple(attrs={"class": "day-of-week-selector"}),
        required=False,
        label="曜日（最大7つ）",
    )
    days_of_month = forms.MultipleChoiceField(
        choices=DAY_OF_MONTH_CHOICES,
        widget=forms.CheckboxSelectMultiple(attrs={"class": "day-of-month-selector"}),
        required=False,
        label="日（最大7つ）",
    )

    class Meta:
        model = RecurringPayment
        fields: ClassVar[list[str]] = [
            "purpose",
            "amount",
            "transaction_type",
            "major_category",
            "category",
            "payment_method",
            "purpose_description",
            "frequency",
            "days_of_week",
            "days_of_month",
            "month_of_year",
        ]
        labels: ClassVar[dict[str, str]] = {
            "purpose": "用途",
            "amount": "金額",
            "transaction_type": "取引タイプ",
            "major_category": "費用タイプ",
            "category": "カテゴリ",
            "payment_method": "支払方法",
            "purpose_description": "説明",
            "frequency": "頻度",
            "month_of_year": "月",
        }
        widgets: ClassVar[dict[str, forms.Widget]] = {
            "amount": forms.NumberInput(
                attrs={
                    "step": "1",
                    "min": "0",
                    "max": "99999999",
                    "class": "form-control",
                }
            ),
            "purpose": forms.TextInput(attrs={"class": "form-control"}),
            "transaction_type": forms.Select(attrs={"class": "form-control"}),
            "major_category": forms.Select(attrs={"class": "form-control"}),
            "purpose_description": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 2,
                }
            ),
            "frequency": forms.Select(attrs={"class": "form-control"}),
            "month_of_year": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "min": "1",
                    "max": "12",
                }
            ),
        }

    def __init__(
        self,
        data: FormData = None,
        files: FormFiles = None,
        *,
        user: AbstractBaseUser | None = None,
        **kwargs: Unpack[ModelOptions[RecurringPayment]],
    ) -> None:
        super().__init__(data, files, **kwargs)

        self.fields["month_of_year"].required = False

        self.fields["transaction_type"].initial = "expense"
        self.fields["major_category"].initial = "fixed"

        if user is not None:
            model_choice(self, "payment_method", PaymentMethod).queryset = (
                PaymentMethod.objects.filter(user=user)
                .filter(Q(hidden=False) | Q(pk=self.instance.payment_method_id))
                .order_by("sort_order", "pk")
            )
            model_choice(self, "payment_method", PaymentMethod).empty_label = None
            self.fields["payment_method"].required = True
            model_choice(self, "category", Category).queryset = (
                Category.objects.filter(user=user)
                .filter(Q(hidden=False) | Q(pk=self.instance.category_id))
                .order_by("sort_order", "pk")
            )
            model_choice(self, "category", Category).empty_label = None
            self.fields["category"].required = True

        for field_name in ("transaction_type", "major_category"):
            exclude_empty_choice(self, field_name)

        for field in self.fields.values():
            if field_name in ["days_of_week", "days_of_month"]:
                continue
            if "class" in field.widget.attrs:
                field.widget.attrs["class"] += " form-control"
            else:
                field.widget.attrs["class"] = "form-control"

        if self.instance.pk:
            _set_amount(self, self.instance.amount)

            if self.instance.days_of_week:
                self.initial["days_of_week"] = [str(d) for d in self.instance.days_of_week]
            if self.instance.days_of_month:
                self.initial["days_of_month"] = [str(d) for d in self.instance.days_of_month]

    def clean_amount(self) -> Decimal | None:
        """定期支払いの金額を許容範囲に限定する。"""
        amount = self.cleaned_data.get("amount")
        if amount is not None:
            if amount < 0:
                raise forms.ValidationError("金額は0以上である必要があります。")
            if amount > 99999999:
                raise forms.ValidationError("金額は99,999,999以下である必要があります。")
        return amount

    def clean(self) -> dict[str, object]:
        super().clean()
        cleaned_data = self.cleaned_data
        frequency = cleaned_data.get("frequency")

        days_of_week = cleaned_data.get("days_of_week")

        if frequency == "weekly":
            if not days_of_week:
                self.add_error("days_of_week", "毎週の場合は曜日を1つ以上選択してください。")
            elif len(days_of_week) > 7:
                self.add_error("days_of_week", "曜日は最大7つまで選択できます。")
            else:
                cleaned_data["days_of_week"] = [int(d) for d in days_of_week]
        elif frequency in ("monthly", "yearly"):
            self._validate_month_days(frequency)

        if cleaned_data.get("month_of_year") is not None:
            month = cleaned_data["month_of_year"]
            if month < 1 or month > 12:
                self.add_error("month_of_year", "月は1〜12の範囲で指定してください。")

        if frequency == "daily":
            cleaned_data["days_of_week"] = []
            cleaned_data["days_of_month"] = []

        return cleaned_data

    def _validate_month_days(self, frequency: str) -> None:
        days_of_month = self.cleaned_data.get("days_of_month")
        if frequency == "yearly" and not self.cleaned_data.get("month_of_year"):
            self.add_error("month_of_year", "毎年の場合は月を指定してください。")
        if not days_of_month:
            label = "毎年" if frequency == "yearly" else "毎月"
            self.add_error("days_of_month", f"{label}の場合は日を1つ以上選択してください。")
        elif len(days_of_month) > 7:
            self.add_error("days_of_month", "日は最大7つまで選択できます。")
        else:
            selected = [int(day) for day in days_of_month]
            if any(not 1 <= day <= 31 for day in selected):
                self.add_error("days_of_month", "日は1〜31の範囲で指定してください。")
            else:
                self.cleaned_data["days_of_month"] = selected
