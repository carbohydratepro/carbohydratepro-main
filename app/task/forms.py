"""予定の日時と購読先の検証。"""

from datetime import datetime, time
from typing import TYPE_CHECKING, ClassVar, Unpack

from django import forms
from django.contrib.auth.base_user import AbstractBaseUser
from django.utils import timezone

from project.form_types import FormData, FormFiles, ModelOptions, model_choice

from . import services
from .models import ExternalCalendar, Task, TaskLabel

if TYPE_CHECKING:
    TaskLabelFormBase = forms.ModelForm[TaskLabel]
    ExternalCalendarFormBase = forms.ModelForm[ExternalCalendar]
    TaskFormBase = forms.ModelForm[Task]
else:
    TaskLabelFormBase = forms.ModelForm
    ExternalCalendarFormBase = forms.ModelForm
    TaskFormBase = forms.ModelForm


class TaskLabelForm(TaskLabelFormBase):
    """予定を分類する名前と色の入力条件。"""

    class Meta:
        model = TaskLabel
        fields: ClassVar[list[str]] = ["name", "color"]
        widgets: ClassVar[dict[str, forms.Widget]] = {
            "name": forms.TextInput(attrs={"class": "form-control", "maxlength": "30"}),
            "color": forms.TextInput(
                attrs={"type": "color", "class": "form-control form-control-color"}
            ),
        }

    def __init__(
        self,
        data: FormData = None,
        files: FormFiles = None,
        **kwargs: Unpack[ModelOptions[TaskLabel]],
    ) -> None:
        super().__init__(data, files, **kwargs)
        # エラーメッセージのカスタマイズ
        self.fields["name"].error_messages = {
            "max_length": "上限文字数は30です。",
            "required": "この項目は必須です。",
        }


class ExternalCalendarForm(ExternalCalendarFormBase):
    """外部カレンダー（ICS購読URL）の登録フォーム"""

    # webcal:// を受け付けるため URLField ではなく CharField で受けて正規化する
    url = forms.CharField(
        label="ICS URL",
        max_length=500,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "https://calendar.google.com/calendar/ical/.../basic.ics",
                "inputmode": "url",
            }
        ),
    )

    class Meta:
        model = ExternalCalendar
        fields: ClassVar[list[str]] = ["name", "url", "color"]
        widgets: ClassVar[dict[str, forms.Widget]] = {
            "name": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "maxlength": "100",
                    "placeholder": "例: Googleカレンダー",
                }
            ),
            "color": forms.TextInput(
                attrs={"type": "color", "class": "form-control form-control-color"}
            ),
        }

    def clean_url(self) -> str:
        """外部カレンダーの購読先を検証する。"""

        try:
            return services.normalize_external_calendar_url(self.cleaned_data["url"])
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc


class TaskForm(TaskFormBase):
    # 終日チェックボックス用の追加フィールド
    """開始と終了の日時・繰り返し条件を検証する予定フォーム。"""

    start_time = forms.TimeField(
        required=False,
        widget=forms.TimeInput(
            attrs={"type": "time", "class": "form-control", "step": "300"}
        ),  # 5分刻み
        label="開始時刻",
    )
    end_time = forms.TimeField(
        required=False,
        widget=forms.TimeInput(
            attrs={"type": "time", "class": "form-control", "step": "300"}
        ),  # 5分刻み
        label="終了時刻",
    )

    class Meta:
        model = Task
        fields: ClassVar[list[str]] = [
            "title",
            "frequency",
            "repeat_interval",
            "repeat_count",
            "priority",
            "status",
            "label",
            "start_date",
            "end_date",
            "all_day",
            "description",
        ]
        widgets: ClassVar[dict[str, forms.Widget]] = {
            "start_date": forms.DateInput(attrs={"type": "date", "class": "form-control"}),
            "end_date": forms.DateInput(attrs={"type": "date", "class": "form-control"}),
            "all_day": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "description": forms.Textarea(attrs={"rows": 4, "class": "form-control"}),
            "title": forms.TextInput(attrs={"class": "form-control", "maxlength": "200"}),
            "repeat_interval": forms.NumberInput(
                attrs={"min": "1", "max": "99", "class": "form-control", "value": "1"}
            ),
            "repeat_count": forms.NumberInput(
                attrs={"min": "1", "max": "999", "class": "form-control"}
            ),
        }
        labels: ClassVar[dict[str, str]] = {
            "title": "タイトル",
            "frequency": "頻度",
            "repeat_interval": "間隔",
            "repeat_count": "繰り返し回数",
            "priority": "優先度",
            "status": "ステータス",
            "label": "ラベル",
            "start_date": "開始日",
            "end_date": "終了日",
            "all_day": "終日",
            "description": "詳細",
        }

    def __init__(
        self,
        data: FormData = None,
        files: FormFiles = None,
        *,
        user: AbstractBaseUser | None = None,
        **kwargs: Unpack[ModelOptions[Task]],
    ) -> None:
        super().__init__(data, files, **kwargs)

        # ユーザーに基づいてラベルのクエリセットをフィルタリング
        if user is not None:
            labels = TaskLabel.objects.filter(user=user).order_by("sort_order", "pk")
            model_choice(self, "label", TaskLabel).queryset = labels
            model_choice(self, "label", TaskLabel).empty_label = "ラベルなし"
            self.fields["label"].required = False
            if not self.instance.pk and not self.is_bound:
                default_label = labels.filter(is_default=True).first()
                if default_label is not None:
                    self.fields["label"].initial = default_label

        # 既存のインスタンスがある場合、時刻フィールドを初期化（ローカル時刻で表示）
        if self.instance.pk:
            if self.instance.start_date and not self.instance.all_day:
                self.fields["start_time"].initial = timezone.localtime(
                    self.instance.start_date
                ).time()
            if self.instance.end_date and not self.instance.all_day:
                self.fields["end_time"].initial = timezone.localtime(self.instance.end_date).time()

        # すべてのフィールドに 'form-control' クラスを追加
        for field_name, field in self.fields.items():
            if field_name == "all_day":  # チェックボックスは除外
                continue
            if "class" in field.widget.attrs:
                if "form-control" not in field.widget.attrs["class"]:
                    field.widget.attrs["class"] += " form-control"
            else:
                field.widget.attrs["class"] = "form-control"

    def clean(self) -> dict[str, object]:
        super().clean()
        cleaned_data = self.cleaned_data
        frequency = cleaned_data.get("frequency")
        repeat_interval = cleaned_data.get("repeat_interval")
        repeat_count = cleaned_data.get("repeat_count")
        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")
        all_day = cleaned_data.get("all_day")
        start_time = cleaned_data.get("start_time")
        end_time = cleaned_data.get("end_time")

        # 頻度が選択されている場合、繰り返し回数は必須
        if frequency:
            if not repeat_interval:
                raise forms.ValidationError("頻度を選択した場合、間隔を入力してください。")
            if not repeat_count:
                raise forms.ValidationError("頻度を選択した場合、繰り返し回数を入力してください。")

        # 終日でない場合、時刻が必要
        if not all_day:
            if start_date and not start_time:
                raise forms.ValidationError(
                    "開始日が選択されている場合、開始時刻も入力してください（または終日にチェックを入れてください）。"
                )
            if end_date and not end_time:
                raise forms.ValidationError(
                    "終了日が選択されている場合、終了時刻も入力してください（または終日にチェックを入れてください）。"
                )

        # 開始日時と終了日時の組み合わせ
        if start_date and end_date:
            if all_day:
                # 終日の場合、時刻を00:00に設定

                cleaned_data["start_date"] = timezone.make_aware(
                    datetime.combine(start_date, time(0, 0))
                )
                cleaned_data["end_date"] = timezone.make_aware(
                    datetime.combine(end_date, time(23, 59))
                )
            else:
                # 終日でない場合、時刻を結合
                if start_time and end_time:
                    cleaned_data["start_date"] = timezone.make_aware(
                        datetime.combine(start_date, start_time)
                    )
                    cleaned_data["end_date"] = timezone.make_aware(
                        datetime.combine(end_date, end_time)
                    )

            # 終了日時が開始日時より前でないかチェック
            if cleaned_data["end_date"] < cleaned_data["start_date"]:
                if all_day:
                    raise forms.ValidationError(
                        "終了日は開始日と同じか、それより後の日付を選択してください。"
                    )
                raise forms.ValidationError("終了時刻は開始時刻より後に設定してください。")

        return cleaned_data
