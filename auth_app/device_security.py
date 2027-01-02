"""Session inventory, remotely revocable browser access and verified WebAuthn ceremonies."""

import hashlib
import json
import secrets
import time
import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import NamedTuple, Protocol

from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.mail import send_mail
from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST
from fido2.server import Fido2Server
from fido2.webauthn import (
    AttestedCredentialData,
    AuthenticationResponse,
    AuthenticatorData,
    CredentialCreationOptions,
    CredentialRequestOptions,
    PublicKeyCredentialRpEntity,
    PublicKeyCredentialUserEntity,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from project.json_types import is_json_array, is_json_object

from .models import BackupCode, CustomUser, DeviceVisit, Enrollment, TrustedCredential

DEVICE = "browser_visit"
FACTOR = "factor_grant"
UV = UserVerificationRequirement.REQUIRED


def digest(purpose: str, value: str) -> str:
    """用途を区別して照合用の値を生成する。"""
    return salted_hmac("device." + purpose, str(value), algorithm="sha256").hexdigest()


def privileged(user: CustomUser) -> bool:
    """追加の本人確認を必要とする権限を判定する。"""
    return bool(user.is_superuser or user.is_staff)


def pending(request: HttpRequest) -> bool:
    """未完了の本人確認があるかを調べる。"""
    u = request.user
    return (
        isinstance(u, CustomUser)
        and privileged(u)
        and getattr(settings, "PRIVILEGED_MFA", False)
        and request.session.get(FACTOR) != digest("access", f"{u.pk}:{u.get_session_auth_hash()}")
    )


def grant(request: HttpRequest) -> None:
    """本人確認の完了をセッションに記録する。"""
    user = request.user
    if not isinstance(user, CustomUser):
        raise PermissionDenied
    request.session.cycle_key()
    request.session[FACTOR] = digest("access", f"{user.pk}:{user.get_session_auth_hash()}")


def browser_name(agent: str) -> str:
    """利用者が識別できるブラウザ名を返す。"""
    system = next(
        (n for n in ("iPhone", "iPad", "Android", "Windows", "Macintosh", "Linux") if n in agent),
        "その他",
    )
    browser = next(
        (
            label
            for item, label in [
                ("Edg/", "Edge"),
                ("Firefox/", "Firefox"),
                ("Chrome/", "Chrome"),
                ("Safari/", "Safari"),
            ]
            if item in agent
        ),
        "ブラウザー",
    )
    return f"{system} / {browser}"


def remember(request: HttpRequest, user: CustomUser) -> bool:
    """ログイン中の端末を利用者に紐付ける。"""
    now = timezone.now()
    token = request.session.setdefault(DEVICE, uuid.uuid4().hex)
    visit, created = DeviceVisit.objects.get_or_create(
        user=user,
        browser=token,
        defaults={
            "label": browser_name(request.META.get("HTTP_USER_AGENT", "")),
            "seen": now,
            "expires": request.session.get_expiry_date(),
        },
    )
    if visit.revoked:
        return False
    # Django has already checked the session expiry. This date only controls the listing.
    if not created and (
        now - visit.seen > timedelta(minutes=5) or visit.expires < now + timedelta(minutes=6)
    ):
        DeviceVisit.objects.filter(pk=visit.pk, revoked=False).update(
            seen=now, expires=request.session.get_expiry_date()
        )
    return True


class DeviceMiddleware:
    """端末の失効状態と追加認証の要否を確認する。"""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        # Local Django static handler mirrors the public Nginx asset location.
        if settings.DEBUG and request.path_info.startswith(settings.STATIC_URL):
            return self.get_response(request)
        if request.user.is_authenticated:
            if not isinstance(request.user, CustomUser) or not remember(request, request.user):
                logout(request)
                return redirect("login")
            if self.requires_challenge(request):
                return redirect("device_security")
        return self.get_response(request)

    @staticmethod
    def requires_challenge(request: HttpRequest) -> bool:
        """追加認証中は本人確認とログアウトの経路だけを許可する。"""
        return pending(request) and request.path_info not in {
            reverse("device_security"),
            reverse("passkey_action"),
            reverse("logout_all"),
        }


def fresh_login(request: HttpRequest) -> None:
    # Explicit password or passkey authentication starts a new visit. Account
    # switches must retain the browser identity so a revoked visit stays revoked.
    """ログイン前の端末記録を失効させ、二要素目の確認状態をリセットする。"""
    old = request.session.get(DEVICE)
    if old:
        DeviceVisit.objects.filter(browser=old, user=request.user).update(revoked=True)
    request.session[DEVICE] = uuid.uuid4().hex
    request.session.pop(FACTOR, None)


class PasskeyServer(Protocol):
    """パスキーの登録・認証時にアプリが利用する FIDO2 の操作。"""

    def register_begin(
        self,
        user: PublicKeyCredentialUserEntity,
        /,
        *,
        credentials: list[AttestedCredentialData],
        resident_key_requirement: ResidentKeyRequirement,
        user_verification: UserVerificationRequirement,
    ) -> tuple[CredentialCreationOptions, dict[str, object]]:
        """登録の選択肢と検証用の状態を生成する。"""
        ...

    def authenticate_begin(
        self,
        *,
        credentials: list[AttestedCredentialData] | None,
        user_verification: UserVerificationRequirement,
    ) -> tuple[CredentialRequestOptions, dict[str, object]]:
        """登録済みの認証器に確認を要求する。"""
        ...

    def register_complete(
        self, state: dict[str, object], response: dict[str, object], /
    ) -> AuthenticatorData:
        """登録時の応答を検証する。"""
        ...

    def authenticate_complete(
        self,
        state: dict[str, object],
        credentials: list[AttestedCredentialData],
        response: AuthenticationResponse,
        /,
    ) -> AttestedCredentialData:
        """認証時の応答を検証する。"""
        ...


def get_server(request: HttpRequest) -> PasskeyServer:
    """認証先の設定に対応する検証器を作る。"""
    domain = settings.SITE_DOMAIN.split(":")[0]
    origin = "https://" + settings.SITE_DOMAIN
    if settings.DEBUG and request.get_host().split(":")[0] in (
        "localhost",
        "127.0.0.1",
        "testserver",
    ):
        domain = request.get_host().split(":")[0]
        origin = f"{request.scheme}://{request.get_host()}"
        if domain == "localhost" and settings.SITE_DOMAIN == "localhost:8000":
            origin = "http://localhost:8000"
    return Fido2Server(
        PublicKeyCredentialRpEntity(id=domain, name="Life management"),
        verify_origin=lambda value: value == origin,
    )


def valid_password(request: HttpRequest) -> bool:
    """本人確認に入力したパスワードを照合する。"""
    key = "key-tries-" + str(request.user.pk)
    cache.add(key, 0, 300)
    try:
        attempts = cache.incr(key)
    except ValueError:
        return False
    if attempts > 8:
        return False
    if not request.user.check_password(request.POST.get("password", "")):
        return False
    cache.delete(key)
    return True


def failure() -> JsonResponse:
    """失敗理由の詳細を公開せずに結果を返す。"""
    return JsonResponse(
        {"error": "認証できませんでした。画面を開き直し、入力内容と端末を確認してください。"},
        status=400,
    )


def ident(raw: bytes) -> str:
    """認証器の識別子を照合用に変換する。"""
    return hashlib.sha256(raw).hexdigest()


def actor(request: HttpRequest) -> str:
    """ログイン状態に対応する所有者IDを返す。"""
    return str(request.user.pk) if request.user.is_authenticated else ""


class Ceremony(NamedTuple):
    """Session-compatible one-use WebAuthn operation bound to the original actor."""

    operation: str
    started: int
    state: dict[str, object]
    owner: str

    @classmethod
    def read(cls, raw: object, owner: str, now: int) -> Ceremony | None:
        """認証操作の形式・有効期限・所有者を照合する。"""
        if not is_json_array(raw) or len(raw) != 4:
            return None
        operation, start, state, actor_id = raw
        if not isinstance(operation, str) or operation not in {"signin", "register", "verify"}:
            return None
        if (
            isinstance(start, int)
            and not isinstance(start, bool)
            and start <= now <= start + 180
            and actor_id == owner
            and is_json_object(state)
        ):
            return cls(operation, start, state, owner)
        return None


def _may_enroll(request: HttpRequest, keys: list[AttestedCredentialData], now: int) -> bool:
    if len(keys) >= 8 or not valid_password(request):
        return False
    return not pending(request) or (not keys and request.session.get("enroll_ok", 0) >= now)


def _begin_passkey(request: HttpRequest, server: PasskeyServer, op: str, now: int) -> JsonResponse:
    user = request.user
    if op == "signin" and user.is_authenticated:
        return failure()
    if op != "signin" and not user.is_authenticated:
        return failure()
    keys = (
        [AttestedCredentialData(bytes(k.credential)) for k in user.passkeys.all()]
        if isinstance(user, CustomUser)
        else []
    )
    if op == "register":
        if not isinstance(user, CustomUser) or not _may_enroll(request, keys, now):
            return failure()
        options, state = server.register_begin(
            PublicKeyCredentialUserEntity(
                id=actor(request).encode(), name=user.username, display_name=user.username
            ),
            credentials=keys,
            resident_key_requirement=ResidentKeyRequirement.REQUIRED,
            user_verification=UV,
        )
    else:
        if op == "verify" and not keys:
            return failure()
        options, state = server.authenticate_begin(credentials=keys or None, user_verification=UV)
    request.session["ceremony"] = [op, now, state, actor(request)]
    return JsonResponse(dict(options))


def _finish_registration(
    request: HttpRequest,
    server: PasskeyServer,
    state: dict[str, object],
    data: dict[str, object],
    now: int,
) -> JsonResponse:
    user = request.user
    if not isinstance(user, CustomUser):
        return failure()
    auth = server.register_complete(state, data)
    credential = auth.credential_data
    if not credential:
        return failure()
    with transaction.atomic():
        CustomUser.objects.select_for_update().get(pk=user.pk)
        if (
            user.passkeys.count() >= 8
            or TrustedCredential.objects.filter(identifier=ident(credential.credential_id)).exists()
        ):
            return failure()
        if pending(request) and (
            user.passkeys.exists() or request.session.pop("enroll_ok", 0) < now
        ):
            return failure()
        user.passkeys.create(
            credential=bytes(credential), identifier=ident(credential.credential_id)
        )
    grant(request)
    return JsonResponse({"url": reverse("device_security")})


def _finish_authentication(
    request: HttpRequest, server: PasskeyServer, step: Ceremony, data: dict[str, object]
) -> JsonResponse:
    op, _, state, owner = step
    assertion = AuthenticationResponse.from_dict(data)
    key = TrustedCredential.objects.select_related("user").get(identifier=ident(assertion.raw_id))
    if not key.user.is_active or not key.user.is_email_verified:
        return failure()
    if op == "signin" and privileged(key.user):
        return failure()
    if op == "verify" and owner != str(key.user_id):
        return failure()
    if assertion.response.user_handle not in (None, str(key.user_id).encode()):
        return failure()
    server.authenticate_complete(state, [AttestedCredentialData(bytes(key.credential))], assertion)
    if op == "signin":
        login(request, key.user, backend="django.contrib.auth.backends.ModelBackend")
        fresh_login(request)
    else:
        grant(request)
    return JsonResponse({"url": reverse("dashboard")})


@never_cache
@sensitive_post_parameters()
@require_POST
def passkey_action(request: HttpRequest) -> JsonResponse:
    """パスキーによる本人確認と登録の要求を処理する。"""
    op = request.POST.get("op")
    if request.user.is_authenticated and request.POST.get("owner") != actor(request):
        return failure()
    server = get_server(request)
    now = int(time.time())
    if op in ("signin", "verify", "register"):
        return _begin_passkey(request, server, op, now)
    step = Ceremony.read(request.session.pop("ceremony", None), actor(request), now)
    raw = request.POST.get("response", "")
    if op != "complete" or step is None or len(raw) > 64000:
        return failure()
    return _complete_passkey(request, server, step, raw, now)


def _complete_passkey(
    request: HttpRequest, server: PasskeyServer, step: Ceremony, raw: str, now: int
) -> JsonResponse:
    try:
        data: object = json.loads(raw)
        if not is_json_object(data):
            return failure()
        if step.operation == "register":
            return _finish_registration(request, server, step.state, data, now)
        return _finish_authentication(request, server, step, data)
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
        TrustedCredential.DoesNotExist,
    ):
        return failure()


@transaction.atomic
def verify_initial(request: HttpRequest, action: str) -> bool:
    """初回の本人確認を完了させる。"""
    user = CustomUser.objects.select_for_update().get(pk=request.user.pk)
    if not user.is_email_verified or not user.email or user.passkeys.exists():
        return False
    entry = Enrollment.objects.filter(user=user).first()
    now = timezone.now()
    if action == "send":
        if entry and now < entry.sent + timedelta(seconds=90):
            return False
        code = f"{secrets.randbelow(100000000):08d}"
        Enrollment.objects.update_or_create(
            user=user, defaults={"sent": now, "code": digest("email", code), "remaining": 5}
        )
        send_mail(
            "管理者の初回設定",
            (
                f"パスキーの登録確認コードは {code} です。"
                "10分間有効です。本人以外には知らせないでください。"
            ),
            settings.DEFAULT_FROM_EMAIL,
            [user.email],
            fail_silently=True,
        )
        return False
    if not entry or entry.remaining < 1 or entry.sent + timedelta(minutes=10) < now:
        return False
    entry.remaining -= 1
    entry.save(update_fields=["remaining"])
    if not constant_time_compare(entry.code, digest("email", request.POST.get("code", ""))):
        return False
    entry.delete()
    request.session["enroll_ok"] = int(time.time()) + 300
    return True


def _handle_challenge(
    request: HttpRequest, user: CustomUser, action: str | None, locked: bool, note: str
) -> HttpResponse | str:
    if action in ("send", "enroll") and not locked:
        if verify_initial(request, action):
            return redirect("device_security")
        if action == "send":
            note = "確認メールをお確かめください。再送は90秒後から可能です。"
    if locked and action == "recover":
        value = digest("recovery", request.POST.get("code", "").strip().upper())
        if BackupCode.objects.filter(user=user, digest=value).delete()[0]:
            grant(request)
            return redirect("device_security")
    return note


@never_cache
@login_required
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def security(request: HttpRequest) -> HttpResponse:
    """端末と追加認証の設定を表示・更新する。"""
    user = request.user
    if not isinstance(user, CustomUser):
        raise PermissionDenied
    challenge = pending(request)
    locked = challenge and user.passkeys.exists()
    codes = []
    note = ""
    if request.method == "POST":
        if request.POST.get("owner") != str(user.pk):
            return failure()
        action = request.POST.get("action")
        row_id = request.POST.get("id", "")
        pk = int(row_id) if row_id.isascii() and row_id.isdigit() and len(row_id) <= 18 else 0
        note = "操作できませんでした。入力内容を確認してください。"
        if challenge:
            result = _handle_challenge(request, user, action, locked, note)
            if isinstance(result, HttpResponse):
                return result
            note = result
        elif action in ("revoke", "others"):
            targets = user.device_visits.exclude(browser=request.session[DEVICE])
            if action == "revoke":
                targets = targets.filter(pk=pk)
            targets.update(revoked=True)
            return redirect("device_security")
        elif action in ("codes", "remove") and valid_password(request):
            with transaction.atomic():
                CustomUser.objects.select_for_update().get(pk=user.pk)
                if action == "codes" and user.passkeys.exists():
                    codes = [secrets.token_hex(10).upper() for _ in range(6)]
                    user.backup_codes.all().delete()
                    BackupCode.objects.bulk_create(
                        [BackupCode(user=user, digest=digest("recovery", x)) for x in codes]
                    )
                    note = (
                        "復旧コードは今回だけ表示されます。各コードは1回限りです。"
                        "端末と別の場所に保管してください。"
                    )
                elif action == "remove" and (not privileged(user) or user.passkeys.count() > 1):
                    user.passkeys.filter(pk=pk).delete()
                    if not user.passkeys.exists():
                        user.backup_codes.all().delete()
                    user.device_visits.exclude(browser=request.session[DEVICE]).update(revoked=True)
                    return redirect("device_security")
    return render(
        request,
        "registration/security.html",
        {
            "note": note,
            "codes": codes,
            "challenge": challenge,
            "locked": locked,
            "can_add": not challenge
            or (not locked and request.session.get("enroll_ok", 0) >= int(time.time())),
            "privileged": privileged(user),
            "has_keys": user.passkeys.exists(),
            "keys": [] if challenge else user.passkeys.order_by("pk"),
            "code_count": user.backup_codes.count() if not challenge else 0,
            "visits": []
            if challenge
            else user.device_visits.filter(revoked=False, expires__gt=timezone.now()).order_by(
                "-seen"
            ),
            "current": uuid.UUID(request.session[DEVICE]),
        },
    )
