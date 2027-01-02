"""
セキュリティ関連機能のテスト（ログインロック・IPアドレス取得・地域解決）
"""

from datetime import timedelta
from unittest.mock import patch

from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from requests import RequestException

from auth_app import services
from auth_app.forms import INVALID_LOGIN_MESSAGE
from auth_app.models import LoginHistory
from auth_app.services import get_location_from_ip
from tests.credentials import FIXTURE_PASSWORD
from tests.factories import UserFactory


class GetClientIpTest(TestCase):
    """クライアントIP取得のテスト"""

    def setUp(self) -> None:
        self.factory = RequestFactory()

    def test_remote_addr_without_forwarded_header(self) -> None:
        """X-Forwarded-For がない場合は REMOTE_ADDR を返すこと"""
        request = self.factory.get("/", REMOTE_ADDR="203.0.113.10")
        self.assertEqual(services.get_client_ip(request), "203.0.113.10")

    def test_spoofed_forwarded_for_is_ignored(self) -> None:
        """クライアントが偽装したXFF先頭値ではなく、プロキシが付加した右端の値を使うこと"""
        request = self.factory.get(
            "/",
            HTTP_X_FORWARDED_FOR="1.2.3.4, 203.0.113.10",
            REMOTE_ADDR="10.0.0.1",
        )
        self.assertEqual(services.get_client_ip(request), "203.0.113.10")


@override_settings(LOGIN_LOCKOUT_THRESHOLD=5, LOGIN_LOCKOUT_WINDOW_MINUTES=15)
class LoginLockoutTest(TestCase):
    """ログイン失敗による一時ロックのテスト"""

    def setUp(self) -> None:
        self.client = Client()
        self.password = FIXTURE_PASSWORD
        self.user = UserFactory()

    def _create_failures(self, count: int, minutes_ago: int = 0) -> None:
        login_time = timezone.now() - timedelta(minutes=minutes_ago)
        for _ in range(count):
            LoginHistory.objects.create(
                user=self.user,
                ip_address="203.0.113.10",
                success=False,
                login_time=login_time,
            )

    def test_not_locked_below_threshold(self) -> None:
        """閾値未満の失敗ではロックされないこと"""
        self._create_failures(4)
        self.assertFalse(services.is_login_locked(self.user.email))

    def test_locked_at_threshold(self) -> None:
        """閾値に達するとロックされること"""
        self._create_failures(5)
        self.assertTrue(services.is_login_locked(self.user.email))

    def test_lock_expires_after_window(self) -> None:
        """ウィンドウ経過後の失敗はカウントされないこと"""
        self._create_failures(5, minutes_ago=20)
        self.assertFalse(services.is_login_locked(self.user.email))

    def test_success_resets_failure_count(self) -> None:
        """成功後の失敗のみカウントされること"""
        self._create_failures(5, minutes_ago=10)
        LoginHistory.objects.create(
            user=self.user,
            ip_address="203.0.113.10",
            success=True,
            login_time=timezone.now() - timedelta(minutes=5),
        )
        self.assertFalse(services.is_login_locked(self.user.email))

    def test_unknown_email_is_not_locked(self) -> None:
        """存在しないメールアドレスはロック対象外であること"""
        self.assertFalse(services.is_login_locked("nonexistent@example.com"))

    def test_failures_from_one_ip_do_not_lock_other_ips(self) -> None:
        """一つの接続元の失敗で他の接続元をロックしない。"""
        self._create_failures(5)
        factory = RequestFactory()
        attacker = factory.get("/", REMOTE_ADDR="203.0.113.10")
        legitimate_user = factory.get("/", REMOTE_ADDR="203.0.113.11")

        self.assertTrue(services.is_login_locked(self.user.email, attacker))
        self.assertFalse(services.is_login_locked(self.user.email, legitimate_user))

    def test_login_rejected_while_locked_even_with_correct_password(self) -> None:
        """ロック状態を開示せず、正しいパスワードでもログインできないこと"""
        for _ in range(5):
            self.client.post(
                reverse("login"),
                {"username": self.user.email, "password": "wrongpassword"},
            )
        response = self.client.post(
            reverse("login"),
            {"username": self.user.email, "password": self.password},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, INVALID_LOGIN_MESSAGE)
        self.assertNotIn("_auth_user_id", self.client.session)

        unknown_response = self.client.post(
            reverse("login"),
            {"username": "nonexistent@example.com", "password": "wrongpassword"},
        )
        self.assertEqual(
            response.context["form"].non_field_errors(),
            unknown_response.context["form"].non_field_errors(),
        )

    def test_admin_login_uses_the_same_lockout(self) -> None:
        """管理画面でも同じログイン制限を適用する。"""
        self.user.is_staff = True
        self.user.is_superuser = True
        self.user.save(update_fields=["is_staff", "is_superuser"])
        for _ in range(5):
            self.client.post(
                reverse("secure_admin:login"),
                {"username": self.user.email, "password": "wrongpassword"},
            )

        response = self.client.post(
            reverse("secure_admin:login"),
            {"username": self.user.email, "password": self.password},
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_locked_attempt_does_not_extend_lock(self) -> None:
        """ロック中の試行では失敗履歴が増えないこと（ロックが自動解除されるため）"""
        for _ in range(5):
            self.client.post(
                reverse("login"),
                {"username": self.user.email, "password": "wrongpassword"},
            )
        failure_count = LoginHistory.objects.filter(user=self.user, success=False).count()
        self.client.post(
            reverse("login"),
            {"username": self.user.email, "password": self.password},
        )
        self.assertEqual(
            LoginHistory.objects.filter(user=self.user, success=False).count(),
            failure_count,
        )


class LoginLocationResolutionTest(TestCase):
    """ログイン履歴の地域解決のテスト"""

    def setUp(self) -> None:
        self.client = Client()
        self.password = FIXTURE_PASSWORD
        self.user = UserFactory()

    def test_bad_location_response_keeps_login_usable(self) -> None:
        """地域情報の取得失敗や不正な応答でもログイン処理を妨げない。"""
        with patch("auth_app.services.requests.get") as lookup:
            lookup.return_value.status_code = 200
            samples: list[object] = [None, {"city": []}, {"city": 1, "region": False}]
            for data in samples:
                lookup.return_value.json.return_value = data
                self.assertEqual(get_location_from_ip("192.0.2.1"), "不明")
            lookup.side_effect = RequestException("offline")
            self.assertEqual(get_location_from_ip("192.0.2.1"), "不明")

    def test_local_ip_resolved_synchronously(self) -> None:
        """ローカルIPは外部APIを呼ばず同期的に解決されること"""
        with patch("auth_app.services.requests.get") as mock_get:
            self.client.post(
                reverse("login"),
                {"username": self.user.email, "password": self.password},
            )
            mock_get.assert_not_called()
        history = LoginHistory.objects.filter(user=self.user, success=True).first()
        if history is None:
            self.fail("ログイン履歴がありません。")
        self.assertEqual(history.location, "ローカルホスト")

    def test_external_ip_does_not_block_login(self) -> None:
        """外部IPの地域解決はログイン処理をブロックしないこと"""
        with patch("auth_app.services.threading.Thread") as mock_thread:
            response = self.client.post(
                reverse("login"),
                {"username": self.user.email, "password": self.password},
                REMOTE_ADDR="203.0.113.10",
            )
            self.assertEqual(response.status_code, 302)
            mock_thread.assert_called_once()
            _, kwargs = mock_thread.call_args
            self.assertTrue(kwargs.get("daemon"))

    def test_failed_login_does_not_start_location_thread(self) -> None:
        """攻撃者が失敗試行ごとに外部照会スレッドを生成できないこと"""
        with patch("auth_app.services.threading.Thread") as mock_thread:
            self.client.post(
                reverse("login"),
                {"username": self.user.email, "password": "wrongpassword"},
                REMOTE_ADDR="203.0.113.10",
            )
        mock_thread.assert_not_called()
