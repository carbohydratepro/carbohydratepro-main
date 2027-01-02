"""メモの分類と本文の入力検証。"""

from typing import TYPE_CHECKING, ClassVar, Unpack

from django import forms
from django.contrib.auth.base_user import AbstractBaseUser
from django.db import models
from django.http import QueryDict

from project.form_types import FormData, FormFiles, ModelOptions, model_choice

from .directories import folder_choices
from .models import Memo, MemoFolder, MemoType

if TYPE_CHECKING:
    MemoTypeFormBase = forms.ModelForm[MemoType]
    MemoFormBase = forms.ModelForm[Memo]
else:
    MemoTypeFormBase = forms.ModelForm
    MemoFormBase = forms.ModelForm


class MemoTypeForm(MemoTypeFormBase):
    """メモ種別の名前と表示色の入力条件。"""

    class Meta:
        model = MemoType
        fields: ClassVar[list[str]] = ["name", "color"]
        widgets: ClassVar[dict[str, forms.Widget]] = {
            "name": forms.TextInput(attrs={"class": "form-control", "maxlength": "50"}),
            "color": forms.TextInput(
                attrs={"type": "color", "class": "form-control form-control-color"}
            ),
        }


class MemoForm(MemoFormBase):
    """所有者が選べる種別と保存先を設定するメモフォーム。"""

    class Meta:
        model = Memo
        fields: ClassVar[list[str]] = ["title", "folder", "memo_type", "content", "is_favorite"]
        widgets: ClassVar[dict[str, forms.Widget]] = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "memo_type": forms.Select(attrs={"class": "form-control"}),
            "content": forms.Textarea(attrs={"rows": 8, "class": "form-control"}),
            "is_favorite": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(
        self,
        data: FormData = None,
        files: FormFiles = None,
        *,
        user: AbstractBaseUser | None = None,
        **kwargs: Unpack[ModelOptions[Memo]],
    ) -> None:
        # 旧フォームではフォルダーが送られない。明示的な空値のときだけルートへ移す。
        instance = kwargs.get("instance")
        if data is not None and instance and instance.pk and "folder" not in data:
            destination = str(instance.folder_id or "")
            if isinstance(data, QueryDict):
                updated = data.copy()
                updated["folder"] = destination
                data = updated
            else:
                data = {**data, "folder": destination}
        super().__init__(data, files, **kwargs)

        folders = list(MemoFolder.objects.filter(user=user)) if user else []
        model_choice(self, "folder", MemoFolder).queryset = (
            MemoFolder.objects.filter(user=user) if user else MemoFolder.objects.none()
        )
        model_choice(self, "folder", MemoFolder).choices = folder_choices(folders)

        # メモ種別をユーザー専用と共通で絞り込み
        if user:
            model_choice(self, "memo_type", MemoType).queryset = MemoType.objects.filter(
                models.Q(user=user) | models.Q(user__isnull=True)
            ).order_by("name")

        # デフォルト選択を「メモ」に合わせる
        if not self.instance.pk and not self.data:
            queryset = model_choice(self, "memo_type", MemoType).queryset
            memo_type = queryset.filter(name="メモ").first() if queryset is not None else None
            if memo_type:
                self.fields["memo_type"].initial = memo_type

        # すべてのフィールドに適切なクラスを設定
        for field_name, field in self.fields.items():
            if field_name != "is_favorite":  # チェックボックスは除外
                if "class" in field.widget.attrs:
                    field.widget.attrs["class"] += " form-control"
                else:
                    field.widget.attrs["class"] = "form-control"
