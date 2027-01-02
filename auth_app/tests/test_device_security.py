"""端末管理と追加認証の検証。"""

import re
import secrets

from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from auth_app.device_security import Ceremony, digest
from tests.credentials import FIXTURE_PASSWORD

from .test_account_switch import create_user


@override_settings(
    PRIVILEGED_MFA=True, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
)
class DeviceTests(TestCase):
    """端末認証と失効処理を検証する。"""

    def setUp(self) -> None:
        self.user = create_user()
        self.client.force_login(self.user)
        self.url = reverse("device_security")
        self.key = reverse("passkey_action")
        self.home = reverse("dashboard")

    def test_revocation_is_scoped_and_enforced(self) -> None:
        """指定した端末だけを失効させる。"""
        other = Client()
        other.force_login(self.user)
        other.get(self.url)
        target = self.user.device_visits.get()
        self.client.get(self.url)
        self.assertEqual(
            self.client.post(self.url, {"owner": "0", "action": "others"}).status_code, 400
        )
        self.client.post(self.url, {"owner": self.user.pk, "action": "revoke", "id": target.pk})
        self.assertRedirects(other.get(self.home), reverse("login"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.user.device_visits.filter(revoked=False).count(), 1)

    def test_admin_gate_and_consumable_recovery(self) -> None:
        """管理者用の追加認証と一度限りの復旧手段を検証する。"""
        self.user.is_staff = True
        self.user.save()
        self.assertRedirects(self.client.get(self.home), self.url)
        data = {"owner": self.user.pk}
        self.assertEqual(
            self.client.post(
                self.key, {**data, "op": "register", "password": FIXTURE_PASSWORD}
            ).status_code,
            400,
        )
        self.client.post(self.url, {**data, "action": "send"})
        self.client.post(self.url, {**data, "action": "send"})
        self.assertEqual(len(mail.outbox), 1)
        match = re.search(r"[0-9]{8}", str(mail.outbox[0].body))
        if match is None:
            self.fail("確認コードがありません。")
        code = match[0]
        self.client.post(self.url, {**data, "action": "enroll", "code": code})
        self.assertEqual(
            self.client.post(
                self.key, {**data, "op": "register", "password": FIXTURE_PASSWORD}
            ).status_code,
            200,
        )
        self.assertRedirects(self.client.get(self.home), self.url)
        self.user.passkeys.create(identifier="fixture", credential=b"fixture")
        recovery = secrets.token_hex(10).upper()
        self.user.backup_codes.create(digest=digest("recovery", recovery))
        self.client.post(self.url, {**data, "action": "recover", "code": recovery})
        self.assertFalse(self.user.backup_codes.exists())
        self.assertEqual(self.client.get(self.home).status_code, 200)
        self.client.post(
            self.url,
            {
                **data,
                "action": "remove",
                "password": FIXTURE_PASSWORD,
                "id": self.user.passkeys.get().pk,
            },
        )
        self.assertTrue(self.user.passkeys.exists())
        peer = Client()
        peer.force_login(self.user)
        peer.post(self.url, {**data, "action": "recover", "code": recovery})
        self.assertRedirects(peer.get(self.home), self.url)

    def test_csrf_and_challenge_consumption(self) -> None:
        """CSRF検証と認証要求の使い切りを確認する。"""
        self.assertEqual(
            Client(enforce_csrf_checks=True).post(self.key, {"op": "signin"}).status_code, 403
        )
        anonymous = Client()
        self.assertEqual(anonymous.post(self.key, {"op": "signin"}).status_code, 200)
        self.assertEqual(
            anonymous.post(self.key, {"op": "complete", "response": "{}"}).status_code, 400
        )
        self.assertNotIn("ceremony", anonymous.session)

    def test_invalid_credential_shapes_are_rejected_and_consumed(self) -> None:
        """形式の不正な応答を拒否し再利用も許さない。"""
        for payload in ("null", "[]", '"not a credential"', "[" * 1200 + "]" * 1200):
            with self.subTest(shape=payload[:8]):
                anonymous = Client()
                self.assertEqual(anonymous.post(self.key, {"op": "signin"}).status_code, 200)
                response = anonymous.post(self.key, {"op": "complete", "response": payload})
                self.assertEqual(response.status_code, 400)
                self.assertNotIn("ceremony", anonymous.session)
                self.assertNotIn("_auth_user_id", anonymous.session)

    def test_ceremony_checks_owner_expiry_and_structure(self) -> None:
        """認証要求の所有者・有効期限・構造を照合する。"""

        state: list[object] = ["verify", 100, {}, "1"]
        self.assertIsNotNone(Ceremony.read(state, "1", 280))
        self.assertIsNone(Ceremony.read(state, "2", 100))
        self.assertIsNone(Ceremony.read(state, "1", 281))
        self.assertIsNone(Ceremony.read(state, "1", 99))
        samples: list[object] = [None, [], [1], ["verify", 100, [], "1"], ["other", 100, {}, "1"]]
        for malformed in samples:
            self.assertIsNone(Ceremony.read(malformed, "1", 100))
