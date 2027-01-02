"""認証とプロフィール更新の入力検証。"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Unpack

from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth import (
    authenticate,
    get_user_model,  # ユーザーモデルを取得するため
)
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.http import HttpRequest

from project.form_types import FormData, FormFiles, FormOptions, ModelOptions

from . import services
from .models import CustomUser

INVALID_LOGIN_MESSAGE = "メールアドレスとパスワードが一致しません。"


def _invalid_login_error(form: AuthenticationForm) -> forms.ValidationError:
    return forms.ValidationError(
        form.error_messages["invalid_login"],
        code="invalid_login",
        params={"username": CustomUser.USERNAME_FIELD},
    )


class LoginForm(AuthenticationForm):
    """ログイン用フォーム"""

    username = forms.CharField(label="メールアドレス")

    # bootstrap4対応
    def __init__(
        self,
        request: HttpRequest | None = None,
        data: FormData = None,
        files: FormFiles = None,
        **kwargs: Unpack[FormOptions],
    ) -> None:
        super().__init__(request, data, files, **kwargs)
        self.error_messages = {
            "invalid_login": INVALID_LOGIN_MESSAGE,
            "inactive": "このアカウントは無効です。",
        }
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"
            field.widget.attrs["placeholder"] = (
                field.label
            )  # placeholderにフィールドのラベルを入れる

    def clean(self) -> dict[str, object]:
        # ロック中は認証処理自体を行わない（正しいパスワードでも拒否する）
        if services.is_login_locked(self.cleaned_data.get("username"), self.request):
            raise _invalid_login_error(self)
        return super().clean()


class LockedAdminAuthenticationForm(AdminAuthenticationForm):
    """通常ログインと同じ一時ロックを管理画面にも適用する。"""

    def clean(self) -> dict[str, object]:
        if services.is_login_locked(self.cleaned_data.get("username"), self.request):
            raise _invalid_login_error(self)
        return super().clean()


if TYPE_CHECKING:
    CustomUserFormBase = forms.ModelForm[CustomUser]
    SignupBase = UserCreationForm[CustomUser]
    SetPasswordBase = SetPasswordForm[CustomUser]
    ChangePasswordBase = SetPasswordForm[CustomUser]

else:
    CustomUserFormBase = forms.ModelForm
    SignupBase = UserCreationForm
    SetPasswordBase = SetPasswordForm
    ChangePasswordBase = PasswordChangeForm


class SignupForm(SignupBase):
    """サインアップ用フォーム"""

    username = forms.CharField(label="ユーザー名")
    email = forms.EmailField(label="メールアドレス")

    class Meta:
        model = CustomUser
        fields = ("username", "email")

    def __init__(
        self,
        data: FormData = None,
        files: FormFiles = None,
        **kwargs: Unpack[ModelOptions[CustomUser]],
    ) -> None:
        super().__init__(data, files, **kwargs)
        self.error_messages = {
            **UserCreationForm.error_messages,
            "duplicate_username": "このユーザー名は使われています。",
            "duplicate_email": "このメールアドレスは使われています。",
        }
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"
            field.widget.attrs["required"] = ""  # 全フィールドを入力必須

    def clean_username(self) -> str:
        username = self.cleaned_data["username"]
        if get_user_model().objects.filter(username=username).exists():
            raise forms.ValidationError(
                self.error_messages["duplicate_username"], code="duplicate_username"
            )
        return username

    def clean_email(self) -> str:
        """登録用メールアドレスの重複を確認する。"""
        email = self.cleaned_data.get("email", "").strip()
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                self.error_messages["duplicate_email"], code="duplicate_email"
            )
        return email


class UserUpdateForm(CustomUserFormBase):
    """ユーザー情報更新用フォーム"""

    username = forms.CharField(label="ユーザー名")
    email = forms.EmailField(label="メールアドレス")
    current_password = forms.CharField(
        label="現在のパスワード（メールアドレス変更時）",
        widget=forms.PasswordInput,
        required=False,
    )

    class Meta:
        model = CustomUser
        fields = ("username", "email", "avatar")

    # bootstrap4対応
    def __init__(
        self,
        data: FormData = None,
        files: FormFiles = None,
        **kwargs: Unpack[ModelOptions[CustomUser]],
    ) -> None:
        self.email_changed = False
        super().__init__(data, files, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = (
                "form-control-file" if field.widget.input_type == "file" else "form-control"
            )
            if field.required:
                field.widget.attrs["required"] = ""

    def clean_email(self) -> str:
        """変更先のメールアドレスを検証する。"""
        email = self.cleaned_data.get("email", "").strip()
        duplicate = (
            get_user_model()
            .objects.filter(email__iexact=email)
            .exclude(pk=self.instance.pk)
            .exists()
        )
        if duplicate:
            raise forms.ValidationError("このメールアドレスは使われています。")
        return email

    def clean(self) -> dict[str, object]:
        super().clean()
        cleaned_data = self.cleaned_data
        if "email" not in cleaned_data:
            return cleaned_data
        new_email = str(cleaned_data.get("email") or "")
        old_email = str(self.instance.email or "")
        self.email_changed = new_email.casefold() != old_email.casefold()
        if self.email_changed:
            password = cleaned_data.get("current_password")
            if not password or not self.instance.check_password(str(password)):
                self.add_error("current_password", "現在のパスワードが正しくありません。")
        return cleaned_data


class AccountLinkLoginForm(forms.Form):
    """既存アカウントを追加する際の認証情報。"""

    email = forms.EmailField(label="メールアドレス")
    password = forms.CharField(label="パスワード", widget=forms.PasswordInput)

    def __init__(
        self,
        data: FormData = None,
        files: FormFiles = None,
        *,
        current_user: CustomUser | None = None,
        request: HttpRequest | None = None,
        **kwargs: Unpack[FormOptions],
    ) -> None:
        self.current_user = current_user
        self.request = request
        self.user: CustomUser | None = None
        super().__init__(data, files, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"
            field.widget.attrs["required"] = ""

    def clean(self) -> dict[str, object]:
        super().clean()
        cleaned_data = self.cleaned_data
        email = cleaned_data.get("email")
        password = cleaned_data.get("password")
        if not email or not password:
            return cleaned_data

        if services.is_login_locked(email, self.request):
            raise forms.ValidationError(INVALID_LOGIN_MESSAGE, code="invalid_login")

        user = authenticate(self.request, username=email, password=password)
        if not isinstance(user, CustomUser):
            raise forms.ValidationError(INVALID_LOGIN_MESSAGE)
        if self.current_user is not None and user.pk == self.current_user.pk:
            raise forms.ValidationError("現在ログイン中のアカウントは追加できません。")
        if not user.is_active:
            raise forms.ValidationError("このアカウントは無効です。")
        if not user.is_email_verified:
            raise forms.ValidationError("メール認証が完了していないアカウントは追加できません。")

        self.user = user
        return cleaned_data


class MyPasswordChangeForm(ChangePasswordBase):
    """パスワード変更フォーム"""

    # bootstrap4対応で、classを指定
    if TYPE_CHECKING:
        old_password: forms.Field
        clean_old_password: Callable[[], str]

    def __init__(
        self,
        user: CustomUser,
        data: FormData = None,
        files: FormFiles = None,
        **kwargs: Unpack[FormOptions],
    ) -> None:
        super().__init__(user, data, files, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


class MyPasswordResetForm(PasswordResetForm):
    """パスワードリセット申請フォーム"""

    email = forms.EmailField(label="メールアドレス")

    def __init__(
        self, data: FormData = None, files: FormFiles = None, **kwargs: Unpack[FormOptions]
    ) -> None:
        super().__init__(data, files, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"
            field.widget.attrs["placeholder"] = field.label


class MySetPasswordForm(SetPasswordBase):
    """パスワードリセット実行フォーム"""

    new_password1 = forms.CharField(label="新しいパスワード", widget=forms.PasswordInput)
    new_password2 = forms.CharField(label="新しいパスワード（確認用）", widget=forms.PasswordInput)

    def __init__(
        self,
        user: CustomUser,
        data: FormData = None,
        files: FormFiles = None,
        **kwargs: Unpack[FormOptions],
    ) -> None:
        super().__init__(user, data, files, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"
            field.widget.attrs["placeholder"] = field.label
