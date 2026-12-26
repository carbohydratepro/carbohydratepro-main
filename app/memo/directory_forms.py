from django import forms

from .directories import folder_choices
from .models import MemoFolder


class DirectoryActionForm(forms.Form):
    name = forms.CharField(label='名前', max_length=100, widget=forms.TextInput(attrs={'class': 'form-control'}))
    destination = forms.ChoiceField(label='保存先', required=False, widget=forms.Select(attrs={'class': 'form-control'}))

    def __init__(self, *args: object, folders: list[MemoFolder], is_memo: bool = False, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.fields['destination'].choices = folder_choices(folders)
        if is_memo:
            self.fields['name'] = forms.CharField(label='名前', max_length=200, widget=forms.TextInput(attrs={'class': 'form-control'}))

    def clean_name(self) -> str:
        name = self.cleaned_data['name'].strip()
        if name in ('.', '..') or any(char in name for char in ('/', '\\', '\x00')):
            raise forms.ValidationError('「/」「\\」や「.」「..」は名前に使えません。')
        return name
