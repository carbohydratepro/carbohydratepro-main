"""フォルダーの操作条件の検証。"""

from typing import Unpack

from django import forms

from project.form_types import FormData, FormFiles, FormOptions

from .directories import folder_choices
from .models import MemoFolder


class DirectoryActionForm(forms.Form):
    """フォルダーの名前と保存先の入力条件。"""

    name = forms.CharField(
        label="名前", max_length=100, widget=forms.TextInput(attrs={"class": "form-control"})
    )
    destination = forms.ChoiceField(
        label="保存先", required=False, widget=forms.Select(attrs={"class": "form-control"})
    )

    def __init__(
        self,
        data: FormData = None,
        files: FormFiles = None,
        *,
        folders: list[MemoFolder],
        is_memo: bool = False,
        **kwargs: Unpack[FormOptions],
    ) -> None:
        super().__init__(data, files, **kwargs)
        destination = self.fields["destination"]
        if not isinstance(destination, forms.ChoiceField):
            raise TypeError("保存先の選択欄がありません。")
        destination.choices = folder_choices(folders)
        if is_memo:
            self.fields["name"] = forms.CharField(
                label="名前",
                max_length=200,
                widget=forms.TextInput(attrs={"class": "form-control"}),
            )

    def clean_name(self) -> str:
        """表示名の前後の空白と使用できない名前を確認する。"""
        name = self.cleaned_data["name"].strip()
        if name in (".", "..") or any(char in name for char in ("/", "\\", "\x00")):
            raise forms.ValidationError("「/」「\\」や「.」「..」は名前に使えません。")
        return name
