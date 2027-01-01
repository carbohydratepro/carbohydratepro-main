import logging
import time
from urllib.parse import urlencode

from django.contrib.auth.views import (
    LoginView, PasswordChangeView, PasswordChangeDoneView,
    PasswordResetView, PasswordResetDoneView, PasswordResetConfirmView, PasswordResetCompleteView
)
from django.db import IntegrityError, transaction
from . import device_security as devices
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render, redirect, resolve_url
from django.views import generic
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.mixins import UserPassesTestMixin
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from .forms import (
    AccountLinkLoginForm,
    LoginForm,
    MyPasswordChangeForm,
    MyPasswordResetForm,
    MySetPasswordForm,
    SignupForm,
    UserUpdateForm,
)
from django.urls import reverse, reverse_lazy
from django.conf import settings
from django.template.loader import render_to_string
from django.utils.http import urlsafe_base64_encode
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes
from django.contrib import messages

from project.utils import send_html_email, strip_html_tags
from . import services

logger = logging.getLogger(__name__)


def send_verification_email(user) -> bool:
    """メール認証リンクを送信する。"""
    from .models import EmailVerificationToken

    token = EmailVerificationToken.objects.create(user=user)
    verification_url = f"{settings.SITE_PROTOCOL}://{settings.SITE_DOMAIN}/verify-email/{token.token}/"
    context = {
        'user': user,
        'verification_url': verification_url,
        'site_name': settings.SITE_NAME,
    }
    return send_html_email(
        subject=f'{settings.SITE_NAME} - メールアドレスの確認',
        template_name='registration/email_verification.html',
        context=context,
        recipient_list=[user.email],
    )



class TopView(generic.TemplateView):
    template_name = 'registration/top.html'


class Login(LoginView):
    form_class = LoginForm
    template_name = 'registration/login.html'

    def get_initial(self):
        initial = super().get_initial()
        hint = self.request.session.get('switch_hint')
        if hint and self.request.GET.get('account_switch') == '1' and hint[1] > time.time():
            for membership in services.get_account_memberships(self.request):
                if membership.user_id == hint[0]:
                    initial['username'] = membership.user.email
                    break
        elif hint:
            self.request.session.pop('switch_hint', None)
        return initial

    def form_valid(self, form):
        restore_group = None
        restore_active_user_ids = None
        restore_active_user_hashes = None
        if self.request.GET.get('account_switch') == '1':
            hint = self.request.session.get('switch_hint')
            if hint and (hint[1] <= time.time() or form.get_user().pk != hint[0]):
                form.add_error(None, '切り替え先をもう一度選んでください。')
                self.request.session.pop('switch_hint', None)
                return self.form_invalid(form)
            restore_group = services.get_session_account_group(self.request)
            if restore_group is not None:
                restore_active_user_ids = services.get_active_account_user_ids(self.request, restore_group)
                restore_active_user_hashes = self.request.session.get(
                    services.ACCOUNT_ACTIVE_USER_HASHES_SESSION_KEY,
                    {},
                ).copy()

        self.request.session.pop('switch_hint', None)
        browser = self.request.session.get(devices.DEVICE)
        response = super().form_valid(form)
        if restore_group and browser:
            self.request.session[devices.DEVICE] = browser
            self.request.session.pop(devices.FACTOR, None)
            devices.DeviceVisit.objects.filter(browser=browser, user=form.get_user(), revoked=True).delete()
        else:
            devices.fresh_login(self.request)
        if restore_group is not None and restore_active_user_ids is not None:
            services.restore_account_session(
                self.request,
                restore_group,
                restore_active_user_ids,
                active_user_hashes=restore_active_user_hashes,
                authenticated_user=form.get_user(),
            )
        return response

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.GET.get('account_switch') != '1':
            return redirect(resolve_url('top'))
        return super().dispatch(request, *args, **kwargs)
    
'''自分しかアクセスできないようにするMixin(My Pageのため)'''
class OnlyYouMixin(UserPassesTestMixin):
    raise_exception = True

    def test_func(self):
        # 今ログインしてるユーザーのpkと、そのマイページのpkが同じなら許可
        user = self.request.user
        return user.pk == self.kwargs['pk']

    def handle_no_permission(self):
        # 未認証は他の保護ページと同様にログイン画面へ、認証済みの他人は403
        if not self.request.user.is_authenticated:
            self.raise_exception = False
        return super().handle_no_permission()


'''マイページ'''
class MyPage(OnlyYouMixin, generic.DetailView):
    # ユーザーモデル取得
    User = get_user_model()
    model = User
    template_name = 'registration/my_page.html'
    # モデル名小文字(user)でモデルインスタンスがテンプレートファイルに渡される
    
'''サインアップ'''
class Signup(generic.CreateView):
    template_name = 'registration/user_form.html'
    form_class = SignupForm

    def form_valid(self, form):
        user = form.save(commit=False)
        user.is_staff = False
        user.is_superuser = False
        user.is_active = True  # アカウント自体はアクティブだが、メール未認証
        user.is_email_verified = False  # メールアドレスは未認証
        try:
            with transaction.atomic():
                user.save()
                services.create_default_user_data(user)
        except IntegrityError:
            # 同時登録も通常の重複と同じ応答にする。
            if get_user_model().objects.filter(username=user.username).exists() or (
                get_user_model().objects.filter(email__iexact=user.email).exists()
            ):
                return redirect('signup_done')
            raise

        send_verification_email(user)

        # サインアップ後に自動的にログインせず、メール確認ページにリダイレクト
        return redirect('signup_done')

    def form_invalid(self, form):
        errors = form.errors.as_data()
        duplicate_codes = {'duplicate_email', 'duplicate_username', 'unique'}
        duplicate_fields = {
            field
            for field in ('email', 'username')
            if any(error.code in duplicate_codes for error in errors.get(field, []))
        }
        has_other_errors = any(
            error.code not in duplicate_codes
            for field_errors in errors.values()
            for error in field_errors
        )
        if duplicate_fields and not has_other_errors:
            # 既存アカウントの有無をHTTP応答から判別できないようにする。
            return redirect('signup_done')
        for field in duplicate_fields:
            # パスワード等の別エラーを表示するときも、重複の有無は本文へ出さない。
            form.errors.pop(field, None)
        return super().form_invalid(form)
    
    # データ送信
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["process_name"] = "サインアップ"
        context["button_text"] = "サインアップ"
        context["page_title"] = "サインアップ"
        return context


'''サインアップ完了'''
class SignupDone(generic.TemplateView):
    template_name = 'registration/signup_done.html'
    
    
'''ユーザー登録情報の更新'''
class Edit(OnlyYouMixin, generic.UpdateView):
    model = get_user_model()
    form_class = UserUpdateForm
    template_name = 'registration/user_form.html'

    def get_success_url(self):
        return resolve_url('my_page', pk=self.kwargs['pk'])

    def form_valid(self, form):
        self.object = form.save(commit=False)
        if form.email_changed:
            from .models import EmailVerificationToken

            self.object.is_email_verified = False
            self.object.save()
            form.save_m2m()
            EmailVerificationToken.objects.filter(
                user=self.object,
                is_verified=False,
            ).update(is_verified=True)
            send_verification_email(self.object)
            logout(self.request)
            messages.info(self.request, '新しいメールアドレスへ確認メールを送信しました。')
            return redirect('signup_done')
        return super().form_valid(form)

    # contextデータ作成
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["process_name"] = "名前変更フォーム"
        context["button_text"] = "変更"
        context["page_title"] = "プロフィール変更"
        return context

'''パスワード変更'''
class PasswordChange(PasswordChangeView):
    form_class = MyPasswordChangeForm
    success_url = reverse_lazy('password_change_done')
    template_name = 'registration/user_form.html'
    
    # contextデータ作成
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["process_name"] = "パスワード変更フォーム"
        context["button_text"] = "変更"
        context["page_title"] = "パスワード変更"
        return context


'''パスワード変更完了'''
class PasswordChangeDone(PasswordChangeDoneView):
    template_name = 'registration/passwordchange_done.html'


'''パスワードリセット申請'''
class PasswordReset(PasswordResetView):
    form_class = MyPasswordResetForm
    template_name = 'registration/password_reset_form.html'
    success_url = reverse_lazy('password_reset_done')
    subject_template_name = 'registration/password_reset_subject.txt'
    email_template_name = 'registration/password_reset_email.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["process_name"] = "パスワードリセット申請"
        context["button_text"] = "送信"
        return context
    
    def form_valid(self, form):
        """カスタムHTMLメール送信処理"""
        email = form.cleaned_data['email']
        logger.info('Password reset requested')

        # ユーザーを取得
        User = get_user_model()
        users = User.objects.filter(email__iexact=email, is_active=True)

        for user in users:
            if not services.reserve_password_reset_email(user):
                continue

            # トークン生成
            token = default_token_generator.make_token(user)
            uid = urlsafe_base64_encode(force_bytes(user.pk))

            # メールコンテキスト
            context = {
                'email': user.email,
                'domain': settings.SITE_DOMAIN,
                'site_name': settings.SITE_NAME,
                'uid': uid,
                'user': user,
                'token': token,
                'protocol': settings.SITE_PROTOCOL,
            }

            # メール件名
            subject = render_to_string(self.subject_template_name, context)
            subject = ''.join(subject.splitlines())  # 改行を削除

            send_html_email(
                subject=subject,
                template_name=self.email_template_name,
                context=context,
                recipient_list=[user.email],
            )

        return redirect(self.success_url)


'''パスワードリセット申請完了'''
class PasswordResetDone(PasswordResetDoneView):
    template_name = 'registration/password_reset_done.html'


'''パスワードリセット実行'''
class PasswordResetConfirm(PasswordResetConfirmView):
    form_class = MySetPasswordForm
    template_name = 'registration/password_reset_confirm.html'
    success_url = reverse_lazy('password_reset_complete')
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["process_name"] = "新しいパスワード設定"
        context["button_text"] = "変更"
        return context


'''パスワードリセット完了'''
class PasswordResetComplete(PasswordResetCompleteView):
    template_name = 'registration/password_reset_complete.html'


def account_edit(request):
    """セッション内で有効なアカウントの切替と解除を管理する。"""
    memberships = services.get_account_memberships(request)
    if not memberships:
        messages.info(request, '切り替え可能なアカウントがありません。ログインしてください。')
        return redirect('login')

    group = services.get_session_account_group(request)
    active_user_ids = services.get_active_account_user_ids(request, group) if group is not None else []
    return render(
        request,
        'registration/account_select.html',
        {
            'active_user_ids': active_user_ids,
            'memberships': memberships,
        },
    )


account_select = account_edit


def _login_with_account_session(request, user, group, active_user_ids: list[int]) -> None:
    """Djangoログインでセッションが更新された後、アカウント切替状態を戻す。"""
    active_user_hashes = request.session.get(
        services.ACCOUNT_ACTIVE_USER_HASHES_SESSION_KEY,
        {},
    ).copy()
    browser = request.session.get(devices.DEVICE)
    login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    if browser:
        request.session[devices.DEVICE] = browser
    request.session.pop(devices.FACTOR, None)
    services.restore_account_session(
        request,
        group,
        active_user_ids,
        active_user_hashes=active_user_hashes,
        authenticated_user=user,
    )


class AccountSignup(Signup):
    """通常の登録と同じ検証を経て、確認後に本人がパスワードで連携する。"""
    template_name = 'registration/account_add.html'
    prefix = 'new'

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == 302:
            # 重複の有無にかかわらず、入力者自身の情報だけを次画面に引き継ぐ。
            request.session['account_signup'] = {
                'source': request.user.pk,
                'email': request.POST.get('new-email', '').strip(),
            }
        return response


@login_required
def account_add(request):
    """新規登録と、認証済みのアカウント連携を分離する。"""
    if (request.method == 'GET' and request.GET.get('new') == '1') or (
        request.method == 'POST' and request.POST.get('form_type') == 'new'
    ):
        return AccountSignup.as_view()(request)
    pending = request.session.get('account_signup', {})
    email = pending.get('email', '') if pending.get('source') == request.user.pk else ''
    existing_form = AccountLinkLoginForm(
        initial={'email': email},
        prefix='existing',
        current_user=request.user,
        request=request,
    )

    if request.method == 'POST':
        form_type = request.POST.get('form_type')
        if form_type in ('existing', None, ''):
            existing_form = AccountLinkLoginForm(
                request.POST,
                prefix='existing',
                current_user=request.user,
                request=request,
            )
            if existing_form.is_valid() and existing_form.user is not None:
                target_user = existing_form.user
                if devices.privileged(target_user) and getattr(settings, 'PRIVILEGED_MFA', False):
                    existing_form.add_error(None, '管理者は通常のログイン画面から本人確認を行ってください。')
                    return render(request, 'registration/account_add.html', {'existing_form': existing_form})
                request.session.pop('account_signup', None)
                group = services.link_accounts(request.user, target_user, created_by=request.user)
                services.remember_account_group(request, group)
                services.activate_authenticated_account(request, group, request.user)
                services.activate_authenticated_account(request, group, target_user)
                active_user_ids = services.get_active_account_user_ids(request, group)
                _login_with_account_session(request, target_user, group, active_user_ids)
                messages.success(request, f'{target_user.username} に切り替えました。')
                return redirect(settings.LOGIN_REDIRECT_URL)
        else:
            messages.error(request, 'このアカウント追加方法は現在利用できません。')

    return render(
        request,
        'registration/account_add.html',
        {
            'existing_form': existing_form,
        },
    )


@require_POST
def account_switch(request, pk: int):
    """セッション内で有効なアカウントへ切り替える。"""
    group = services.get_session_account_group(request)
    memberships = services.get_account_memberships(request)
    target_membership = next((membership for membership in memberships if membership.user_id == pk), None)
    if group is None or target_membership is None:
        messages.error(request, 'このアカウントには切り替えできません。')
        return redirect('account_edit' if memberships else 'login')

    target_user = target_membership.user
    active_user_ids = services.get_active_account_user_ids(request, group)
    if target_user.pk not in active_user_ids or not request.user.is_authenticated:
        messages.info(request, '切り替え先のアカウントでログインしてください。')
        request.session['switch_hint'] = [target_user.pk, int(time.time()) + 300]
        login_url = reverse('login')
        query = urlencode({
            'account_switch': '1',
            'next': settings.LOGIN_REDIRECT_URL,
        })
        return redirect(f'{login_url}?{query}')

    _login_with_account_session(request, target_user, group, active_user_ids)
    messages.success(request, f'{target_user.username} に切り替えました。')
    return redirect(settings.LOGIN_REDIRECT_URL)


@login_required
@require_POST
def account_remove(request, pk: int):
    """現在アカウント以外をアカウントグループから解除する。"""
    User = get_user_model()
    target_user = User.objects.filter(pk=pk).first()
    if target_user is None:
        messages.error(request, '解除対象のアカウントが見つかりません。')
        return redirect('account_edit')

    if services.remove_account_from_group(request.user, target_user, request=request):
        messages.success(request, f'{target_user.username} をアカウント切替から解除しました。')
    else:
        messages.error(request, '現在のアカウントは解除できません。')
    return redirect('account_edit')


@require_POST
def account_logout_all(request: HttpRequest) -> HttpResponse:
    """連携を維持したまま、このブラウザーの全アカウントの認証状態を破棄する。"""
    if request.session.get(devices.DEVICE):
        devices.DeviceVisit.objects.filter(browser=request.session[devices.DEVICE]).update(revoked=True)
    logout(request)
    return redirect('login')


@require_POST
def account_logout_current(request):
    """現在のアカウントだけをログアウトする。"""
    if not request.user.is_authenticated:
        return redirect('login')

    request.user.device_visits.filter(browser=request.session.get(devices.DEVICE)).update(revoked=True)
    remaining_memberships = services.deactivate_current_account(request, request.user)
    if not remaining_memberships:
        logout(request)
        return redirect('login')

    group = remaining_memberships[0].group
    active_user_ids = services.get_active_account_user_ids(request, group)
    next_user = remaining_memberships[0].user
    _login_with_account_session(request, next_user, group, active_user_ids)
    messages.success(request, f'現在のアカウントからログアウトし、{next_user.username} に切り替えました。')
    return redirect(settings.LOGIN_REDIRECT_URL)


'''メールアドレス認証'''
def verify_email(request, token):
    """メール認証トークンを検証するビュー"""
    from .models import EmailVerificationToken

    try:
        verification_token = EmailVerificationToken.objects.get(token=token)
        
        if verification_token.is_valid():
            # トークンが有効な場合、ユーザーのメールアドレスを認証済みにする
            user = verification_token.user
            user.is_email_verified = True
            user.save()
            
            # トークンを認証済みにする
            verification_token.is_verified = True
            verification_token.save()
            
            logger.info("Email verification completed")
            messages.success(request, 'メールアドレスの確認が完了しました。')
            pending = request.session.get('account_signup', {})
            if (request.user.is_authenticated and pending.get('source') == request.user.pk
                    and pending.get('email', '').casefold() == user.email.casefold()):
                return redirect('account_add')
            return redirect('login')
        else:
            # トークンが無効（期限切れまたは使用済み）
            logger.warning("Invalid or expired email verification token")
            messages.error(request, 'このリンクは無効または期限切れです。')
            return redirect('signup')
            
    except EmailVerificationToken.DoesNotExist:
        logger.warning("Email verification token not found")
        messages.error(request, '無効な認証リンクです。')
        return redirect('signup')


'''メール認証再送信'''
def resend_verification_email(request):
    """メール認証メールを再送信するビュー"""
    if request.method == 'POST':
        email = request.POST.get('email')

        if not email:
            messages.error(request, 'メールアドレスを入力してください。')
            return redirect('resend_verification')

        try:
            User = get_user_model()
            user = User.objects.get(email=email, is_email_verified=False)
            token = services.issue_verification_token(user)
            if token is None:
                messages.success(
                    request,
                    '送信可能な場合は確認メールを送信しました。メールをご確認ください。',
                )
                return redirect('signup_done')

            # 認証メールを送信
            verification_url = f"{settings.SITE_PROTOCOL}://{settings.SITE_DOMAIN}/verify-email/{token.token}/"
            context = {
                'user': user,
                'verification_url': verification_url,
                'site_name': settings.SITE_NAME,
            }

            sent = send_html_email(
                subject=f'{settings.SITE_NAME} - メールアドレスの確認',
                template_name='registration/email_verification.html',
                context=context,
                recipient_list=[user.email],
            )
            if not sent:
                logger.error('Verification email could not be sent')

            messages.success(
                request,
                '送信可能な場合は確認メールを送信しました。メールをご確認ください。',
            )

            return redirect('signup_done')

        except User.DoesNotExist:
            messages.success(
                request,
                '送信可能な場合は確認メールを送信しました。メールをご確認ください。',
            )
            return redirect('signup_done')

    return render(request, 'registration/resend_verification.html')
