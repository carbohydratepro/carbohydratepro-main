"""利用者・認証手段・所属グループの保存形式。"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar
from uuid import UUID

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import ValidationError
from django.core.files import File
from django.db import models
from django.db.models.expressions import Combinable
from django.utils import timezone

from . import security_models

AVATAR_MAX_SIZE = 2 * 1024 * 1024
AVATAR_ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
AVATAR_ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}


def validate_avatar_file(file: File[bytes]) -> None:
    """アカウントアイコン用画像を検証する。"""
    max_size = getattr(settings, "ACCOUNT_AVATAR_MAX_SIZE", AVATAR_MAX_SIZE)
    if getattr(file, "size", 0) > max_size:
        raise ValidationError("アカウントアイコンは2MB以下の画像を選択してください。")

    extension = Path(getattr(file, "name", "")).suffix.lower()
    if extension not in AVATAR_ALLOWED_EXTENSIONS:
        raise ValidationError("アカウントアイコンはJPEG、PNG、WebP形式のみ利用できます。")

    content_type = getattr(file, "content_type", "")
    if content_type and content_type not in AVATAR_ALLOWED_CONTENT_TYPES:
        raise ValidationError("アカウントアイコンはJPEG、PNG、WebP形式のみ利用できます。")

    position = file.tell() if hasattr(file, "tell") else None
    header = file.read(16) if hasattr(file, "read") else b""
    if position is not None and hasattr(file, "seek"):
        file.seek(position)

    is_jpeg = header.startswith(b"\xff\xd8\xff")
    is_png = header.startswith(b"\x89PNG\r\n\x1a\n")
    is_webp = len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    if header and not (is_jpeg or is_png or is_webp):
        raise ValidationError("アカウントアイコンの画像形式を確認できません。")


class CustomUserManager(BaseUserManager["CustomUser"]):
    """通常の利用者と管理者の作成を管理する。"""

    def create_user(
        self, email: str, password: str | None = None, **extra_fields: object
    ) -> CustomUser:
        """メールアドレスとパスワードから利用者を作成する。"""
        if not email:
            raise ValueError("The Email field must be set")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)

        return user

    def create_superuser(
        self, email: str, password: str | None = None, **extra_fields: object
    ) -> CustomUser:
        """管理権限を確認して管理者を作成する。"""
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_staff", True)

        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")

        return self.create_user(email, password, **extra_fields)


class CustomUser(AbstractBaseUser, PermissionsMixin):
    """メールで認証する利用者と個人設定。"""

    username: models.CharField[str, str] = models.CharField(max_length=50, unique=True)
    email: models.EmailField[str | None, str | None] = models.EmailField(
        unique=True, null=True, default=None
    )
    avatar = models.FileField(
        "アカウントアイコン",
        upload_to="account_avatars/",
        blank=True,
        validators=[validate_avatar_file],
    )
    is_active: bool | models.BooleanField[bool | Combinable, bool] = models.BooleanField(
        default=True
    )
    is_staff: models.BooleanField[bool, bool] = models.BooleanField(default=False)

    # 追加フィールド
    created_at: models.DateTimeField[dt.datetime | None, dt.datetime | None] = models.DateTimeField(
        "作成日時", auto_now_add=True, null=True
    )
    last_login_at: models.DateTimeField[dt.datetime | None, dt.datetime | None] = (
        models.DateTimeField("最終ログイン日時", null=True, blank=True)
    )
    last_active_at: models.DateTimeField[dt.datetime | None, dt.datetime | None] = (
        models.DateTimeField("最終アクティブ日時", null=True, blank=True)
    )
    last_password_reset_email_at: models.DateTimeField[dt.datetime | None, dt.datetime | None] = (
        models.DateTimeField(
            "パスワードリセットメール最終送信日時",
            null=True,
            blank=True,
        )
    )
    login_attempt_count: models.IntegerField[int, int] = models.IntegerField(
        "ログイン試行回数", default=0
    )
    access_count: models.IntegerField[int, int] = models.IntegerField("アクセス数", default=0)

    # メールアドレス認証済みフラグ
    is_email_verified: models.BooleanField[bool, bool] = models.BooleanField(
        "メールアドレス認証済み", default=False
    )

    # django-stubs は Model.objects を Manager[Self] として既に定義する。
    # 実行時には ORM の標準名に登録し、独自 API は accounts() で検証する。
    if not TYPE_CHECKING:
        objects = CustomUserManager()

    @classmethod
    def accounts(cls) -> CustomUserManager:
        """利用者作成用のマネージャーを取得する。"""
        if not isinstance(cls.objects, CustomUserManager):
            raise TypeError("CustomUserManager is required")
        return cls.objects

    if TYPE_CHECKING:
        is_superuser: models.BooleanField[bool, bool]
        login_histories: models.Manager[LoginHistory]
        passkeys: models.Manager[TrustedCredential]
        device_visits: models.Manager[DeviceVisit]
        backup_codes: models.Manager[BackupCode]
        account_membership: AccountMembership

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = ["username"]

    def __str__(self) -> str:
        return self.email or "未指定ユーザー"


class AccountGroup(models.Model):
    """相互に切替可能なアカウント群。"""

    if TYPE_CHECKING:
        memberships: models.Manager[AccountMembership]

    created_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        "作成日時", auto_now_add=True
    )

    class Meta:
        verbose_name = "アカウントグループ"
        verbose_name_plural = "アカウントグループ"
        ordering: ClassVar[list[str]] = ["-created_at"]

    def __str__(self) -> str:
        return f"AccountGroup #{self.pk}"


class AccountMembership(models.Model):
    """アカウントグループへのユーザー所属。"""

    if TYPE_CHECKING:
        group: models.ForeignKey[AccountGroup, AccountGroup]
        group_id: int
        user: models.OneToOneField[CustomUser, CustomUser]
        user_id: int
        created_by: models.ForeignKey[CustomUser | None, CustomUser | None]
        created_by_id: int | None

    group = models.ForeignKey(
        AccountGroup,
        on_delete=models.CASCADE,
        related_name="memberships",
        verbose_name="アカウントグループ",
    )
    user = models.OneToOneField(
        "CustomUser",
        on_delete=models.CASCADE,
        related_name="account_membership",
        verbose_name="ユーザー",
    )
    created_by = models.ForeignKey(
        "CustomUser",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_account_memberships",
        verbose_name="追加したユーザー",
    )
    created_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        "作成日時", auto_now_add=True
    )

    class Meta:
        verbose_name = "アカウント所属"
        verbose_name_plural = "アカウント所属"
        ordering: ClassVar[list[str]] = ["created_at"]

    def __str__(self) -> str:
        return f"{self.user.email} in {self.group_id}"


class AccountGroupLink(models.Model):
    """アカウントグループ間の親子関係。

    親グループとその直接の子グループが1つの「ファミリー」を構成し、
    ファミリー内のアカウントは相互に切替できる。
    子グループは複数の親を持てるが、孫（子の子）や子の別の親は辿らない。
    """

    if TYPE_CHECKING:
        parent: models.ForeignKey[AccountGroup, AccountGroup]
        parent_id: int
        child: models.ForeignKey[AccountGroup, AccountGroup]
        child_id: int
        created_by: models.ForeignKey[CustomUser | None, CustomUser | None]
        created_by_id: int | None

    parent = models.ForeignKey(
        AccountGroup,
        on_delete=models.CASCADE,
        related_name="child_links",
        verbose_name="親グループ",
    )
    child = models.ForeignKey(
        AccountGroup,
        on_delete=models.CASCADE,
        related_name="parent_links",
        verbose_name="子グループ",
    )
    created_by = models.ForeignKey(
        "CustomUser",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_account_group_links",
        verbose_name="作成したユーザー",
    )
    created_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        "作成日時", auto_now_add=True
    )

    class Meta:
        verbose_name = "アカウントグループ連携"
        verbose_name_plural = "アカウントグループ連携"
        ordering: ClassVar[list[str]] = ["created_at"]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(fields=["parent", "child"], name="unique_account_group_link"),
            models.CheckConstraint(
                condition=~models.Q(parent=models.F("child")), name="account_group_link_not_self"
            ),
        ]

    def __str__(self) -> str:
        return f"AccountGroup #{self.parent_id} -> #{self.child_id}"


class LoginHistory(models.Model):
    """ログイン履歴モデル"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int

    user = models.ForeignKey(
        "CustomUser",
        on_delete=models.CASCADE,
        related_name="login_histories",
        verbose_name="ユーザー",
    )
    ip_address: models.GenericIPAddressField[str | None, str | None] = models.GenericIPAddressField(
        "IPアドレス", null=True, blank=True
    )
    user_agent: models.TextField[str, str] = models.TextField("User-Agent", blank=True)
    location: models.CharField[str, str] = models.CharField(
        "アクセス元地域", max_length=200, blank=True
    )
    login_time: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        "ログイン日時", default=timezone.now
    )
    success: models.BooleanField[bool, bool] = models.BooleanField("成功", default=True)

    class Meta:
        verbose_name = "ログイン履歴"
        verbose_name_plural = "ログイン履歴"
        ordering: ClassVar[list[str]] = ["-login_time"]

    def __str__(self) -> str:
        status = "成功" if self.success else "失敗"
        return f"{self.user.username} - {self.login_time.strftime('%Y-%m-%d %H:%M:%S')} ({status})"


class EmailVerificationToken(models.Model):
    """メールアドレス認証用トークンモデル"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int

    user = models.ForeignKey(
        "CustomUser",
        on_delete=models.CASCADE,
        related_name="email_verification_tokens",
        verbose_name="ユーザー",
    )
    token: models.UUIDField[str | UUID, UUID] = models.UUIDField(
        "トークン", default=uuid.uuid4, editable=False, unique=True
    )
    created_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        "作成日時", auto_now_add=True
    )
    expires_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField("有効期限")
    is_verified: models.BooleanField[bool, bool] = models.BooleanField("検証済み", default=False)

    class Meta:
        verbose_name = "メール認証トークン"
        verbose_name_plural = "メール認証トークン"
        ordering: ClassVar[list[str]] = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.user.username} - {self.token}"

    def save(self, *args: object, **kwargs: object) -> None:
        # 有効期限が設定されていない場合、作成から24時間後に設定
        if not self.expires_at:
            self.expires_at = timezone.now() + timedelta(hours=24)
        super().save(*args, **kwargs)

    def is_valid(self) -> bool:
        """トークンが有効かどうかをチェック"""
        return not self.is_verified and timezone.now() < self.expires_at


class SecurityReportDelivery(models.Model):
    """日次セキュリティレポートの送信状態。

    cronの重複登録や管理コマンドの誤った頻回実行があっても、
    同じJST日付のレポートを複数送信しないために使用する。
    """

    if TYPE_CHECKING:
        get_status_display: Callable[[], str]

    STATUS_SENDING = "sending"
    STATUS_SENT = "sent"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = (
        (STATUS_SENDING, "送信中"),
        (STATUS_SENT, "送信済み"),
        (STATUS_FAILED, "送信失敗"),
    )

    report_date: models.DateField[dt.date, dt.date] = models.DateField("レポート日", unique=True)
    status: models.CharField[str, str] = models.CharField(
        "送信状態",
        max_length=10,
        choices=STATUS_CHOICES,
        default=STATUS_SENDING,
    )
    attempted_at: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        "最終送信試行日時", default=timezone.now
    )
    sent_at: models.DateTimeField[dt.datetime | None, dt.datetime | None] = models.DateTimeField(
        "送信完了日時", null=True, blank=True
    )
    security_event_count: models.PositiveIntegerField[int, int] = models.PositiveIntegerField(
        "セキュリティイベント件数", default=0
    )
    critical_error_count: models.PositiveIntegerField[int, int] = models.PositiveIntegerField(
        "重大エラー件数", default=0
    )

    class Meta:
        verbose_name = "セキュリティレポート送信履歴"
        verbose_name_plural = "セキュリティレポート送信履歴"
        ordering: ClassVar[list[str]] = ["-report_date"]

    def __str__(self) -> str:
        return f"{self.report_date:%Y-%m-%d} ({self.get_status_display()})"


# 別ファイルの監視モデルもDjangoのモデル登録対象にする。
SecurityAlertState = security_models.SecurityAlertState
SecurityEvent = security_models.SecurityEvent
SecurityMonitorState = security_models.SecurityMonitorState


class TrustedCredential(models.Model):
    """WebAuthn public credential. The private key stays on the authenticator."""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]

    user = models.ForeignKey("CustomUser", on_delete=models.CASCADE, related_name="passkeys")
    if TYPE_CHECKING:
        user_id: int
    credential: models.BinaryField[bytes | memoryview, bytes] = models.BinaryField()
    identifier: models.CharField[str, str] = models.CharField(max_length=64, unique=True)
    created: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField(
        auto_now_add=True
    )

    def __str__(self) -> str:
        return f"パスキー #{self.pk}"


class DeviceVisit(models.Model):
    """ログイン中の端末と失効状態。"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int

    user = models.ForeignKey("CustomUser", on_delete=models.CASCADE, related_name="device_visits")
    browser: models.UUIDField[str | UUID, UUID] = models.UUIDField()
    label: models.CharField[str, str] = models.CharField(max_length=64)
    seen: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField()
    expires: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField()
    revoked: models.BooleanField[bool, bool] = models.BooleanField(default=False)

    class Meta:
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(fields=["user", "browser"], name="one_device_per_user")
        ]

    def __str__(self) -> str:
        return f"ログイン端末 #{self.pk}"


class BackupCode(models.Model):
    """本人確認で一度だけ使える復旧コード。"""

    if TYPE_CHECKING:
        user: models.ForeignKey[CustomUser, CustomUser]
        user_id: int

    user = models.ForeignKey("CustomUser", on_delete=models.CASCADE, related_name="backup_codes")
    digest: models.CharField[str, str] = models.CharField(max_length=64)

    def __str__(self) -> str:
        return f"予備コード #{self.pk}"


class Enrollment(models.Model):
    """認証手段の登録を完了するまでの状態。"""

    if TYPE_CHECKING:
        user: models.OneToOneField[CustomUser, CustomUser]
        user_id: int

    user = models.OneToOneField("CustomUser", on_delete=models.CASCADE)
    sent: models.DateTimeField[dt.datetime, dt.datetime] = models.DateTimeField()
    code: models.CharField[str, str] = models.CharField(max_length=64)
    remaining: models.PositiveSmallIntegerField[int, int] = models.PositiveSmallIntegerField(
        default=5
    )

    def __str__(self) -> str:
        return f"認証設定 #{self.pk}"
