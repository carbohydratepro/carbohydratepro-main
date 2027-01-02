"""問い合わせフォームと各機能の入力フォームの公開窓口。"""

from typing import TYPE_CHECKING, ClassVar, Unpack

from django import forms

from project.form_types import FormData, FormFiles, ModelOptions

from .expenses.forms import CategoryForm, PaymentMethodForm, TransactionForm
from .memo.forms import MemoForm
from .models import ContactMessage
from .shopping.forms import ShoppingItemForm
from .task.forms import TaskForm, TaskLabelForm

# Public imports retained for existing URL routes and callers.
__all__ = [
    "CategoryForm",
    "ContactMessageForm",
    "MemoForm",
    "PaymentMethodForm",
    "ShoppingItemForm",
    "TaskForm",
    "TaskLabelForm",
    "TransactionForm",
]


if TYPE_CHECKING:
    ContactMessageFormBase = forms.ModelForm[ContactMessage]
else:
    ContactMessageFormBase = forms.ModelForm


class ContactMessageForm(ContactMessageFormBase):
    """問い合わせの種別・件名・本文の入力条件。"""

    class Meta:
        model = ContactMessage
        fields: ClassVar[list[str]] = ["inquiry_type", "subject", "message"]
        labels: ClassVar[dict[str, str]] = {
            "inquiry_type": "お問い合わせの種類",
            "subject": "件名",
            "message": "お問い合わせ内容",
        }
        widgets: ClassVar[dict[str, forms.Widget]] = {
            "inquiry_type": forms.Select(attrs={"class": "form-control"}),
            "subject": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "件名を入力してください"}
            ),
            "message": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 8,
                    "placeholder": "お問い合わせ内容を詳しくご記入ください",
                }
            ),
        }

    def __init__(
        self,
        data: FormData = None,
        files: FormFiles = None,
        **kwargs: Unpack[ModelOptions[ContactMessage]],
    ) -> None:
        super().__init__(data, files, **kwargs)
        for field in self.fields.values():
            field.required = True
