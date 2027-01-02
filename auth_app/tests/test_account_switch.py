"""アカウント追加と切り替えの検証。"""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from django.utils.datastructures import MultiValueDict

from auth_app import services
from auth_app.forms import UserUpdateForm
from auth_app.models import AccountGroupLink, AccountMembership, CustomUser, EmailVerificationToken
from tests.credentials import FIXTURE_PASSWORD
from tests.site import example_site


def create_user(
    username: str = "test-user",
    email: str = "user@example.com",
    password: str = FIXTURE_PASSWORD,
    is_email_verified: bool = True,
) -> CustomUser:
    """切り替え対象の利用者を用意する。"""
    return CustomUser.accounts().create_user(
        username=username,
        email=email,
        password=password,
        is_active=True,
        is_email_verified=is_email_verified,
    )


@example_site()
class AccountSwitchViewTest(TestCase):
    """追加したアカウント間の切り替えを検証する。"""

    def setUp(self) -> None:
        self.client = Client()
        self.password = FIXTURE_PASSWORD
        self.user = create_user(
            username="main-user", email="main@example.com", password=self.password
        )
        self.other_user = create_user(
            username="other-user", email="other@example.com", password=self.password
        )
        self.third_user = create_user(
            username="third-user", email="third@example.com", password=self.password
        )
        self.client.login(username=self.user.email, password=self.password)

    def test_malformed_session_entries_never_grant_access(self) -> None:
        """型が違うIDや照合値を無視し、本人の重複だけをまとめる。"""
        request = RequestFactory().get("/")
        request.user = self.user
        request.session = self.client.session
        group = services.get_session_account_group(request)
        if group is None:
            self.fail("Expected a signed-in account")
        ids = services.ACCOUNT_ACTIVE_USER_IDS_SESSION_KEY
        hashes = services.ACCOUNT_ACTIVE_USER_HASHES_SESSION_KEY
        request.session[ids] = [None, False, {}, -2, "9" * 30, str(self.user.pk), self.user.pk]
        self.assertEqual(services.get_active_account_user_ids(request, group), [self.user.pk])
        request.session[hashes] = {str(self.user.pk): [self.user.get_session_auth_hash()]}
        self.assertEqual(services.get_active_account_user_ids(request, group), [])
        self.assertEqual(request.session[hashes], {})
        request.session[ids] = str(self.user.pk)
        request.session[hashes] = {str(self.user.pk): self.user.get_session_auth_hash()}
        self.assertEqual(services.get_active_account_user_ids(request, group), [])

    def test_login_creates_account_group(self) -> None:
        """ログインで切り替えグループを作成する。"""
        self.assertTrue(AccountMembership.objects.filter(user=self.user).exists())
        session = self.client.session
        self.assertIn(services.ACCOUNT_GROUP_SESSION_KEY, session)
        self.assertIn(self.user.pk, session[services.ACCOUNT_ACTIVE_USER_IDS_SESSION_KEY])

    def test_add_existing_account_links_and_switches(self) -> None:
        """既存アカウントを追加し切り替える。"""
        response = self.client.post(
            reverse("account_add"),
            {
                "form_type": "existing",
                "existing-email": self.other_user.email,
                "existing-password": self.password,
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.other_user.pk)
        # グループは合流せず、親子リンクが作られる
        self.assertNotEqual(
            self.user.account_membership.group_id,
            self.other_user.account_membership.group_id,
        )
        self.assertTrue(
            AccountGroupLink.objects.filter(
                parent=self.user.account_membership.group,
                child=self.other_user.account_membership.group,
            ).exists()
        )

        active_user_ids = self.client.session[services.ACCOUNT_ACTIVE_USER_IDS_SESSION_KEY]
        self.assertIn(self.user.pk, active_user_ids)
        self.assertIn(self.other_user.pk, active_user_ids)

    def test_fresh_login_requires_reauthentication_for_linked_accounts(self) -> None:
        """新しいセッションではログインした本人以外を自動認証しない。"""
        services.link_accounts(self.user, self.other_user, created_by=self.user)
        self.client.logout()

        self.assertTrue(self.client.login(username=self.user.email, password=self.password))

        active_user_ids = self.client.session[services.ACCOUNT_ACTIVE_USER_IDS_SESSION_KEY]
        self.assertEqual(active_user_ids, [self.user.pk])

        response = self.client.post(
            reverse("account_switch", kwargs={"pk": self.other_user.pk}),
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(reverse("login")))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_password_change_revokes_passwordless_switch(self) -> None:
        """パスワード変更後は再認証を求める。"""
        response = self.client.post(
            reverse("account_add"),
            {
                "form_type": "existing",
                "existing-email": self.other_user.email,
                "existing-password": self.password,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.client.post(reverse("account_switch", kwargs={"pk": self.user.pk}))

        self.other_user.set_password("new-password-456")
        self.other_user.save(update_fields=["password"])
        response = self.client.post(
            reverse("account_switch", kwargs={"pk": self.other_user.pk}),
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(reverse("login")))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_unverified_account_cannot_be_added(self) -> None:
        """未確認のアカウントは追加できない。"""
        self.other_user.is_email_verified = False
        self.other_user.save(update_fields=["is_email_verified"])

        response = self.client.post(
            reverse("account_add"),
            {
                "form_type": "existing",
                "existing-email": self.other_user.email,
                "existing-password": self.password,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "メール認証が完了していないアカウントは追加できません。")

    def _registration(self) -> dict[str, str]:
        return {
            "form_type": "new",
            "new-username": "linked-user",
            "new-email": "linked@example.com",
            "new-password1": self.password,
            "new-password2": self.password,
        }

    def test_register_verify_authenticate_and_switch_back(self) -> None:
        """新規登録から認証と元アカウントへの復帰を確認する。"""

        url = reverse("account_add")
        self.assertContains(self.client.get(url), "新規アカウントを作成")
        self.assertContains(self.client.get(url, {"new": "1"}), "new-password1")
        form = self._registration()
        self.assertRedirects(self.client.post(url, form), reverse("signup_done"))
        account = CustomUser.objects.get(email=form["new-email"])
        self.assertFalse(account.is_email_verified or account.is_staff or account.is_superuser)
        self.assertTrue(account.check_password(self.password))
        self.assertEqual(mail.outbox[-1].to, [account.email])
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)
        self.assertFalse(AccountGroupLink.objects.exists())
        auth = {"existing-email": account.email, "existing-password": self.password}
        self.assertContains(self.client.post(url, auth), "メール認証が完了していない")
        token = EmailVerificationToken.objects.get(user=account)
        verify = reverse("verify_email", kwargs={"token": token.token})
        self.assertRedirects(self.client.get(verify), url)
        self.assertContains(self.client.get(url), form["new-email"])
        self.assertFalse(AccountGroupLink.objects.exists())
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)
        self.assertEqual(
            self.client.post(url, {**auth, "existing-password": "incorrect"}).status_code, 200
        )
        self.assertFalse(AccountGroupLink.objects.exists())
        self.assertEqual(self.client.post(url, auth).status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), account.pk)
        self.assertNotIn("account_signup", self.client.session)
        self.client.post(reverse("account_switch", args=[self.user.pk]))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_new_account_validation_duplicates_and_csrf(self) -> None:
        """新規登録の重複とCSRFを検証する。"""
        url = reverse("account_add")
        form = self._registration()
        self.assertEqual(Client().post(url, form).status_code, 302)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        self.assertEqual(csrf.post(url, form).status_code, 403)
        response = self.client.post(url, {**form, "new-password2": "mismatch"})
        self.assertContains(response, "new-username")
        self.assertFalse(CustomUser.objects.filter(email=form["new-email"]).exists())
        duplicate = {**form, "new-email": (self.other_user.email or "").upper()}
        self.assertRedirects(self.client.post(url, duplicate), reverse("signup_done"))
        self.assertFalse(AccountGroupLink.objects.exists())
        self.assertFalse(EmailVerificationToken.objects.filter(user=self.other_user).exists())
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_verifying_on_another_device_does_not_link_that_user(self) -> None:
        """別の端末で認証してもその利用者に紐付けない。"""
        form = self._registration()
        self.client.post(reverse("account_add"), form)
        token = EmailVerificationToken.objects.get(user__email=form["new-email"])
        other = Client()
        other.force_login(self.other_user)
        other.get(reverse("verify_email", args=[token.token]))
        self.assertFalse(AccountGroupLink.objects.exists())
        self.assertEqual(int(other.session["_auth_user_id"]), self.other_user.pk)
        self.assertNotContains(other.get(reverse("account_add")), form["new-email"])

    def test_add_account_linked_elsewhere_does_not_expose_other_links(self) -> None:
        # other_user は third_user を既に連携済み（other が親、third が子）
        """追加先が持つ他のリンクを公開しない。"""
        services.link_accounts(self.other_user, self.third_user, created_by=self.other_user)

        response = self.client.post(
            reverse("account_add"),
            {
                "form_type": "existing",
                "existing-email": self.other_user.email,
                "existing-password": self.password,
            },
        )

        # 連携は成功し other_user に切り替わる
        self.assertEqual(response.status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.other_user.pk)

        # user から見ると other は切替候補だが、other の子（孫にあたる third）は見えない
        user_related = {
            membership.user_id
            for membership in services.get_related_memberships(self.user.account_membership.group)
        }
        self.assertEqual(user_related, {self.user.pk, self.other_user.pk})

        # other から見ると親（user）と子（third）の両方が切替候補
        other_related = {
            membership.user_id
            for membership in services.get_related_memberships(
                self.other_user.account_membership.group
            )
        }
        self.assertEqual(other_related, {self.user.pk, self.other_user.pk, self.third_user.pk})

    def test_siblings_under_same_parent_can_switch_mutually(self) -> None:
        # user が other と third を追加すると、兄弟同士も相互に切替候補になる
        """同じ親の配下に限り相互に切り替えられる。"""
        services.link_accounts(self.user, self.other_user, created_by=self.user)
        services.link_accounts(self.user, self.third_user, created_by=self.user)

        other_related = {
            membership.user_id
            for membership in services.get_related_memberships(
                self.other_user.account_membership.group
            )
        }
        self.assertEqual(other_related, {self.user.pk, self.other_user.pk, self.third_user.pk})

    def test_child_with_multiple_parents_does_not_cross_families(self) -> None:
        # other は user と third の両方の子になれる（複数グループへの所属）
        """複数の親を介して別グループへ切り替えさせない。"""
        services.link_accounts(self.user, self.other_user, created_by=self.user)
        services.link_accounts(self.third_user, self.other_user, created_by=self.third_user)

        # other からは両方のファミリーが見える
        other_related = {
            membership.user_id
            for membership in services.get_related_memberships(
                self.other_user.account_membership.group
            )
        }
        self.assertEqual(other_related, {self.user.pk, self.other_user.pk, self.third_user.pk})

        # user と third は other を介してつながらない
        user_related = {
            membership.user_id
            for membership in services.get_related_memberships(self.user.account_membership.group)
        }
        self.assertEqual(user_related, {self.user.pk, self.other_user.pk})
        third_related = {
            membership.user_id
            for membership in services.get_related_memberships(
                self.third_user.account_membership.group
            )
        }
        self.assertEqual(third_related, {self.third_user.pk, self.other_user.pk})

    def test_logout_all_ends_only_this_session_and_retains_links(self) -> None:
        """一括ログアウトは現在のセッションだけを終了しリンクを保つ。"""
        other_browser = Client()
        other_browser.force_login(self.user)
        self.client.post(
            reverse("account_add"),
            {
                "form_type": "existing",
                "existing-email": self.other_user.email,
                "existing-password": self.password,
            },
        )
        home = self.client.get(reverse("dashboard"))
        self.assertContains(home, "全アカウントからログアウト")
        self.assertContains(home, "このアカウントだけログアウト")
        self.assertIn("no-store", home["Cache-Control"])
        old_session = self.client.session

        self.assertRedirects(self.client.post(reverse("logout_all")), reverse("login"))
        session_key = old_session.session_key
        if session_key is None:
            self.fail("ログアウト前のセッションキーを取得できません。")
        self.assertFalse(old_session.exists(session_key))
        for key in (
            "_auth_user_id",
            services.ACCOUNT_GROUP_SESSION_KEY,
            services.ACCOUNT_ACTIVE_USER_IDS_SESSION_KEY,
            services.ACCOUNT_ACTIVE_USER_HASHES_SESSION_KEY,
        ):
            self.assertNotIn(key, self.client.session)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)
        self.assertEqual(other_browser.get(reverse("dashboard")).status_code, 200)
        self.assertTrue(AccountGroupLink.objects.exists())

        self.client.force_login(self.user)
        self.assertNotContains(
            self.client.get(reverse("dashboard")), "このアカウントだけログアウト"
        )
        switch = self.client.post(reverse("account_switch", args=[self.other_user.pk]))
        self.assertTrue(switch["Location"].startswith(reverse("login")))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_logout_all_requires_post_and_csrf(self) -> None:
        """一括ログアウトにPOSTとCSRF検証を求める。"""
        self.assertEqual(self.client.get(reverse("logout_all")).status_code, 405)
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.user)
        self.assertEqual(browser.post(reverse("logout_all")).status_code, 403)
        self.assertEqual(browser.get(reverse("dashboard")).status_code, 200)

    def test_current_account_logout_switches_to_next_and_requires_login_only_for_logged_out_account(
        self,
    ) -> None:
        """個別ログアウトでは次の利用者に切り替えたうえで本人だけに再認証を求める。"""
        group = services.link_accounts(self.user, self.other_user, created_by=self.user)
        services.link_accounts(self.user, self.third_user, created_by=self.user)
        session = self.client.session
        session[services.ACCOUNT_GROUP_SESSION_KEY] = group.pk
        session[services.ACCOUNT_ACTIVE_USER_IDS_SESSION_KEY] = [
            self.user.pk,
            self.other_user.pk,
            self.third_user.pk,
        ]
        session[services.ACCOUNT_ACTIVE_USER_HASHES_SESSION_KEY] = {
            str(user.pk): user.get_session_auth_hash()
            for user in (self.user, self.other_user, self.third_user)
        }
        session.save()

        response = self.client.post(reverse("logout"))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.other_user.pk)
        active_user_ids = self.client.session[services.ACCOUNT_ACTIVE_USER_IDS_SESSION_KEY]
        self.assertNotIn(self.user.pk, active_user_ids)
        self.assertIn(self.other_user.pk, active_user_ids)
        self.assertIn(self.third_user.pk, active_user_ids)

        edit_response = self.client.get(reverse("account_edit"))
        for account in (self.user, self.other_user, self.third_user):
            if not account.email:
                self.fail("テスト用のメールアドレスが未設定です。")
            self.assertContains(edit_response, account.email)
        self.assertContains(edit_response, "ログアウト済み")

        switch_response = self.client.post(
            reverse("account_switch", kwargs={"pk": self.third_user.pk})
        )
        self.assertEqual(switch_response.status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.third_user.pk)
        active_user_ids = self.client.session[services.ACCOUNT_ACTIVE_USER_IDS_SESSION_KEY]
        self.assertNotIn(self.user.pk, active_user_ids)
        self.assertIn(self.other_user.pk, active_user_ids)
        self.assertIn(self.third_user.pk, active_user_ids)

        logged_out_switch_response = self.client.post(
            reverse("account_switch", kwargs={"pk": self.user.pk})
        )
        self.assertEqual(logged_out_switch_response.status_code, 302)
        self.assertTrue(logged_out_switch_response["Location"].startswith(reverse("login")))
        query = parse_qs(urlparse(logged_out_switch_response["Location"]).query)
        self.assertNotIn("email", query)
        self.assertEqual(query["account_switch"], ["1"])
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.third_user.pk)

        login_response = self.client.get(logged_out_switch_response["Location"])
        self.assertContains(login_response, f'value="{self.user.email}"')

        login_response = self.client.post(
            logged_out_switch_response["Location"],
            {"username": self.user.email, "password": self.password, "next": reverse("top")},
        )
        self.assertEqual(login_response.status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)
        active_user_ids = self.client.session[services.ACCOUNT_ACTIVE_USER_IDS_SESSION_KEY]
        self.assertIn(self.user.pk, active_user_ids)
        self.assertIn(self.other_user.pk, active_user_ids)
        self.assertIn(self.third_user.pk, active_user_ids)

    def test_remove_only_other_account(self) -> None:
        """別のアカウントだけを解除できる。"""
        group = services.link_accounts(self.user, self.other_user, created_by=self.user)
        session = self.client.session
        session[services.ACCOUNT_GROUP_SESSION_KEY] = group.pk
        session[services.ACCOUNT_ACTIVE_USER_IDS_SESSION_KEY] = [self.user.pk, self.other_user.pk]
        session.save()

        edit_response = self.client.get(reverse("account_edit"))
        self.assertContains(edit_response, "アカウント編集")
        self.assertContains(edit_response, "data-confirm-unlink")

        response = self.client.post(reverse("account_remove", kwargs={"pk": self.other_user.pk}))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("account_edit"))
        # 解除後は切替候補から消える（親子リンクが削除される）
        user_related = {
            membership.user_id
            for membership in services.get_related_memberships(self.user.account_membership.group)
        }
        self.assertNotIn(self.other_user.pk, user_related)
        self.assertFalse(AccountGroupLink.objects.exists())

        response = self.client.post(reverse("account_remove", kwargs={"pk": self.user.pk}))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("account_edit"))
        self.assertEqual(AccountMembership.objects.filter(user=self.user).count(), 1)

    def test_remove_legacy_same_group_member(self) -> None:
        # 旧仕様データ（同一グループ所属）は対象を新しいグループへ分離する
        """旧形式の同一グループの登録を解除する。"""
        group = services.ensure_account_group(self.user)
        services.ensure_account_group(self.other_user)
        AccountMembership.objects.filter(user=self.other_user).update(group=group)

        # リレーションキャッシュを避けるため再取得する
        other_user = CustomUser.objects.get(pk=self.other_user.pk)
        self.assertTrue(services.remove_account_from_group(self.user, other_user))
        other_user = CustomUser.objects.get(pk=self.other_user.pk)
        self.assertNotEqual(
            self.user.account_membership.group_id,
            other_user.account_membership.group_id,
        )


class AvatarValidationTest(TestCase):
    """プロフィール写真の検証を検証する。"""

    def test_avatar_accepts_small_png(self) -> None:
        """小さなPNG画像をプロフィールに登録できる。"""
        user = create_user()
        png_file = SimpleUploadedFile(
            "avatar.png",
            b"\x89PNG\r\n\x1a\n" + b"\x00" * 20,
            content_type="image/png",
        )

        form = UserUpdateForm(
            data={"username": user.username, "email": user.email},
            files=MultiValueDict({"avatar": [png_file]}),
            instance=user,
        )

        self.assertTrue(form.is_valid(), form.errors)

    def test_avatar_rejects_unknown_content(self) -> None:
        """判別できない画像形式を拒否する。"""
        user = create_user()
        invalid_file = SimpleUploadedFile(
            "avatar.png",
            b"not an image",
            content_type="image/png",
        )

        form = UserUpdateForm(
            data={"username": user.username, "email": user.email},
            files=MultiValueDict({"avatar": [invalid_file]}),
            instance=user,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("avatar", form.errors)
