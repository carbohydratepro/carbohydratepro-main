"""品目と個数の入力検証。"""

from typing import TYPE_CHECKING, ClassVar

from django import forms

from .models import ShoppingItem

if TYPE_CHECKING:
    ShoppingItemFormBase = forms.ModelForm[ShoppingItem]
else:
    ShoppingItemFormBase = forms.ModelForm


class ShoppingItemForm(ShoppingItemFormBase):
    """購入する品目と残数の入力条件。"""

    class Meta:
        model = ShoppingItem
        fields: ClassVar[list[str]] = [
            "title",
            "frequency",
            "price",
            "remaining_count",
            "threshold_count",
            "memo",
        ]
        widgets: ClassVar[dict[str, forms.Widget]] = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "frequency": forms.Select(attrs={"class": "form-control"}),
            "price": forms.NumberInput(attrs={"step": "0.01", "class": "form-control"}),
            "remaining_count": forms.NumberInput(
                attrs={"min": "0", "max": "999", "class": "form-control"}
            ),
            "threshold_count": forms.NumberInput(
                attrs={"min": "0", "max": "999", "class": "form-control"}
            ),
            "memo": forms.Textarea(attrs={"rows": 4, "class": "form-control"}),
        }
