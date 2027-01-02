"""Django フォームの共通引数と、動的に生成された選択欄の検査。"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, MutableMapping
from typing import TypedDict, cast

from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.db.models import Model
from django.forms.renderers import BaseRenderer
from django.forms.utils import ErrorList
from django.utils.datastructures import MultiValueDict

__all__ = [
    "FormData",
    "FormFiles",
    "FormOptions",
    "ModelOptions",
    "exclude_empty_choice",
    "model_choice",
]

type FormData = Mapping[str, object] | None
type FormFiles = MultiValueDict[str, UploadedFile] | None


class FormOptions(TypedDict, total=False):
    """通常の入力フォームとモデルフォームで共有するキーワード引数。"""

    auto_id: bool | str
    prefix: str | None
    initial: MutableMapping[str, object] | None
    error_class: type[ErrorList]
    label_suffix: str | None
    empty_permitted: bool
    use_required_attribute: bool | None
    renderer: BaseRenderer | None


class ModelOptions[M: Model](FormOptions, total=False):
    """編集対象のモデルをフォームの型と一致させる。"""

    instance: M | None


def model_choice[M: Model](
    form: forms.BaseForm, name: str, model: type[M]
) -> forms.ModelChoiceField[M]:
    """実際に生成された選択欄と、その対象モデルを照合する。"""
    field = form.fields[name]
    if not isinstance(field, forms.ModelChoiceField):
        raise TypeError(f"{name} はモデル選択欄ではありません。")
    choice = cast("forms.ModelChoiceField[Model]", field)
    if choice.queryset is not None and choice.queryset.model is not model:
        raise TypeError(f"{name} の対象モデルが一致しません。")
    return cast("forms.ModelChoiceField[M]", field)


def exclude_empty_choice(form: forms.BaseForm, name: str) -> None:
    """必須の選択欄から未選択の項目を取り除く。"""
    field = form.fields[name]
    if not isinstance(field, forms.ChoiceField):
        raise TypeError(f"{name} は選択欄ではありません。")
    choices = field.choices
    if not isinstance(choices, Iterable):
        raise TypeError(f"{name} の選択肢を確認してください。")
    options: list[tuple[str, str]] = []
    for row in cast("Iterable[object]", choices):
        match row:
            case (str() as value, str() as label):
                if value:
                    options.append((value, label))
            case _:
                raise TypeError(f"{name} に文字列以外の選択肢があります。")
    field.choices = options
