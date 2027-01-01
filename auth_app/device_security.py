"""Session inventory, remotely revocable browser access and verified WebAuthn ceremonies."""
import hashlib
import json
import secrets
import time
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST, require_http_methods
from fido2.server import Fido2Server
from fido2.webauthn import (AttestedCredentialData, AuthenticationResponse,
                            PublicKeyCredentialRpEntity, PublicKeyCredentialUserEntity,
                            ResidentKeyRequirement, UserVerificationRequirement)

from .models import BackupCode, DeviceVisit, Enrollment, TrustedCredential

DEVICE = 'browser_visit'
FACTOR = 'factor_grant'
UV = UserVerificationRequirement.REQUIRED


def digest(purpose, value):
    return salted_hmac('device.' + purpose, str(value), algorithm='sha256').hexdigest()


def privileged(user):
    return user.is_superuser or user.is_staff


def pending(request):
    u = request.user
    return (privileged(u) and getattr(settings, 'PRIVILEGED_MFA', False)
            and request.session.get(FACTOR) != digest('access', f'{u.pk}:{u.get_session_auth_hash()}'))


def grant(request):
    request.session.cycle_key()
    request.session[FACTOR] = digest('access', f'{request.user.pk}:{request.user.get_session_auth_hash()}')


def browser_name(agent):
    system = next((n for n in ('iPhone','iPad','Android','Windows','Macintosh','Linux') if n in agent), 'その他')
    browser = next((label for item,label in [('Edg/','Edge'),('Firefox/','Firefox'),('Chrome/','Chrome'),('Safari/','Safari')]
                    if item in agent), 'ブラウザー')
    return f'{system} / {browser}'


def remember(request, user):
    now = timezone.now()
    token = request.session.setdefault(DEVICE, uuid.uuid4().hex)
    visit, created = DeviceVisit.objects.get_or_create(user=user, browser=token, defaults={
        'label':browser_name(request.META.get('HTTP_USER_AGENT','')), 'seen':now,
        'expires':request.session.get_expiry_date()})
    if visit.revoked:
        return False
    # Django has already checked the session expiry. This date only controls the listing.
    if not created and (now - visit.seen > timedelta(minutes=5) or visit.expires < now + timedelta(minutes=6)):
        DeviceVisit.objects.filter(pk=visit.pk, revoked=False).update(seen=now,expires=request.session.get_expiry_date())
    return True


class DeviceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Local Django static handler mirrors the public Nginx asset location.
        if settings.DEBUG and request.path_info.startswith(settings.STATIC_URL):
            return self.get_response(request)
        if request.user.is_authenticated:
            if not remember(request, request.user):
                logout(request)
                return redirect('login')
            if pending(request) and request.path_info not in {
                reverse('device_security'), reverse('passkey_action'), reverse('logout_all')
            }:
                return redirect('device_security')
        return self.get_response(request)


def fresh_login(request):
    # Explicit password or passkey authentication starts a new visit. Account
    # switches must retain the browser identity so a revoked visit stays revoked.
    old = request.session.get(DEVICE)
    if old:
        DeviceVisit.objects.filter(browser=old, user=request.user).update(revoked=True)
    request.session[DEVICE] = uuid.uuid4().hex
    request.session.pop(FACTOR, None)


def get_server(request):
    domain = settings.SITE_DOMAIN.split(':')[0]
    origin = 'https://' + settings.SITE_DOMAIN
    if settings.DEBUG and request.get_host().split(':')[0] in ('localhost','127.0.0.1','testserver'):
        domain = request.get_host().split(':')[0]
        origin = request.scheme + '://' + request.get_host()
        if domain == 'localhost' and settings.SITE_DOMAIN == 'localhost:8000':
            origin = 'http://localhost:8000'
    return Fido2Server(PublicKeyCredentialRpEntity(id=domain, name='Life management'),
                       verify_origin=lambda value: value == origin)


def valid_password(request):
    key = 'key-tries-' + str(request.user.pk)
    cache.add(key, 0, 300)
    try:
        attempts = cache.incr(key)
    except ValueError:
        return False
    if attempts > 8:
        return False
    if not request.user.check_password(request.POST.get('password', '')):
        return False
    cache.delete(key)
    return True


def failure():
    return JsonResponse({'error':'認証できませんでした。画面を開き直し、入力内容と端末を確認してください。'}, status=400)


def ident(raw):
    return hashlib.sha256(raw).hexdigest()


def actor(request):
    return str(request.user.pk) if request.user.is_authenticated else ''


@never_cache
@sensitive_post_parameters()
@require_POST
def passkey_action(request):
    op = request.POST.get('op')
    if request.user.is_authenticated and request.POST.get('owner') != actor(request):
        return failure()
    server = get_server(request)
    user = request.user
    now = int(time.time())
    if op in ('signin','verify','register'):
        if op == 'signin' and user.is_authenticated:
            return failure()
        if op != 'signin' and not user.is_authenticated:
            return failure()
        keys = [AttestedCredentialData(bytes(k.credential)) for k in user.passkeys.all()] if user.is_authenticated else []
        if op == 'register':
            if (len(keys) >= 8 or not valid_password(request) or
                    (pending(request) and (keys or request.session.get('enroll_ok',0) < now))):
                return failure()
            options, state = server.register_begin(
                PublicKeyCredentialUserEntity(id=actor(request).encode(), name=user.username, display_name=user.username),
                credentials=keys, resident_key_requirement=ResidentKeyRequirement.REQUIRED, user_verification=UV)
        else:
            if op == 'verify' and not keys:
                return failure()
            options, state = server.authenticate_begin(credentials=keys or None, user_verification=UV)
        request.session['ceremony'] = [op, now, state, actor(request)]
        return JsonResponse(dict(options))
    step = request.session.pop('ceremony', None)
    if (op != 'complete' or not step or step[1] + 180 < now or actor(request) != step[3]
            or len(request.POST.get('response','')) > 64000):
        return failure()
    op, _, state, owner = step
    try:
        data = json.loads(request.POST['response'])
        if op == 'register':
            auth = server.register_complete(state, data)
            credential = auth.credential_data
            if not credential:
                return failure()
            with transaction.atomic():
                get_user_model().objects.select_for_update().get(pk=user.pk)
                if user.passkeys.count() >= 8 or TrustedCredential.objects.filter(identifier=ident(credential.credential_id)).exists():
                    return failure()
                if pending(request) and (user.passkeys.exists() or request.session.pop('enroll_ok',0) < now):
                    return failure()
                user.passkeys.create(credential=bytes(credential),identifier=ident(credential.credential_id))
            grant(request)
        else:
            assertion = AuthenticationResponse.from_dict(data)
            key = TrustedCredential.objects.select_related('user').get(identifier=ident(assertion.raw_id))
            if (not key.user.is_active or not key.user.is_email_verified or
                    (op == 'signin' and privileged(key.user)) or (op == 'verify' and owner != str(key.user_id))):
                return failure()
            if assertion.response.user_handle not in (None, str(key.user_id).encode()):
                return failure()
            server.authenticate_complete(state, [AttestedCredentialData(bytes(key.credential))], assertion)
            if op == 'signin':
                login(request,key.user,backend='django.contrib.auth.backends.ModelBackend')
                fresh_login(request)
            else:
                grant(request)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, TrustedCredential.DoesNotExist):
        return failure()
    return JsonResponse({'url':reverse('device_security' if op=='register' else 'dashboard')})


@transaction.atomic
def verify_initial(request, action):
    user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
    if not user.is_email_verified or not user.email or user.passkeys.exists():
        return False
    entry = Enrollment.objects.filter(user=user).first()
    now = timezone.now()
    if action == 'send':
        if entry and now < entry.sent + timedelta(seconds=90):
            return False
        code = f'{secrets.randbelow(100000000):08d}'
        Enrollment.objects.update_or_create(user=user, defaults={
            'sent':now, 'code':digest('email',code), 'remaining':5})
        send_mail('管理者の初回設定', f'パスキーの登録確認コードは {code} です。10分間有効です。本人以外には知らせないでください。',
                  settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=True)
        return False
    if not entry or entry.remaining < 1 or entry.sent + timedelta(minutes=10) < now:
        return False
    entry.remaining -= 1
    entry.save(update_fields=['remaining'])
    if not constant_time_compare(entry.code, digest('email',request.POST.get('code',''))):
        return False
    entry.delete()
    request.session['enroll_ok'] = int(time.time()) + 300
    return True


@never_cache
@login_required
@sensitive_post_parameters()
@require_http_methods(['GET','POST'])
def security(request):
    user = request.user
    challenge = pending(request)
    locked = challenge and user.passkeys.exists()
    codes = []
    note = ''
    if request.method == 'POST':
        if request.POST.get('owner') != str(user.pk):
            return failure()
        action = request.POST.get('action')
        row_id = request.POST.get('id','')
        pk = int(row_id) if row_id.isascii() and row_id.isdigit() and len(row_id) <= 18 else 0
        note = '操作できませんでした。入力内容を確認してください。'
        if challenge:
            if action in ('send','enroll') and not locked:
                if verify_initial(request,action):
                    return redirect('device_security')
                if action == 'send':
                    note = '確認メールをお確かめください。再送は90秒後から可能です。'
            if locked and action == 'recover':
                value = digest('recovery',request.POST.get('code','').strip().upper())
                if BackupCode.objects.filter(user=user, digest=value).delete()[0]:
                    grant(request)
                    return redirect('device_security')
        elif action in ('revoke','others'):
            targets = user.device_visits.exclude(browser=request.session[DEVICE])
            if action == 'revoke':
                targets = targets.filter(pk=pk)
            targets.update(revoked=True)
            return redirect('device_security')
        elif action in ('codes','remove') and valid_password(request):
            with transaction.atomic():
                get_user_model().objects.select_for_update().get(pk=user.pk)
                if action == 'codes' and user.passkeys.exists():
                    codes = [secrets.token_hex(10).upper() for _ in range(6)]
                    user.backup_codes.all().delete()
                    BackupCode.objects.bulk_create([BackupCode(user=user,digest=digest('recovery',x)) for x in codes])
                    note = '復旧コードは今回だけ表示されます。各コードは1回限りです。端末と別の場所に保管してください。'
                elif action == 'remove' and (not privileged(user) or user.passkeys.count() > 1):
                    user.passkeys.filter(pk=pk).delete()
                    if not user.passkeys.exists():
                        user.backup_codes.all().delete()
                    user.device_visits.exclude(browser=request.session[DEVICE]).update(revoked=True)
                    return redirect('device_security')
    return render(request, 'registration/security.html', {
        'note':note, 'codes':codes, 'challenge':challenge, 'locked':locked,
        'can_add':not challenge or (not locked and request.session.get('enroll_ok',0) >= int(time.time())),
        'privileged':privileged(user), 'has_keys':user.passkeys.exists(),
        'keys':[] if challenge else user.passkeys.order_by('pk'), 'code_count':user.backup_codes.count() if not challenge else 0,
        'visits':[] if challenge else user.device_visits.filter(revoked=False,expires__gt=timezone.now()).order_by('-seen'),
        'current':uuid.UUID(request.session[DEVICE]),
    })
