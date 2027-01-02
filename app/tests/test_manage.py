"""管理パネルのテスト"""

import json

from django.test import Client, TestCase
from django.urls import reverse

from app.models import ContactMessage
from auth_app.models import CustomUser
from tests.factories import UserFactory


def make_superuser() -> CustomUser:
    """管理者権限のある利用者を用意する。"""
    u = UserFactory()
    u.is_superuser = True
    u.is_staff = True
    u.is_email_verified = True
    u.save()
    return u


def make_staff_user() -> CustomUser:
    """スタッフ権限だけを付けた利用者を用意する。"""
    u = UserFactory()
    u.is_staff = True
    u.is_email_verified = True
    u.save()
    return u


def make_normal_user() -> CustomUser:
    """管理権限のない利用者を用意する。"""
    u = UserFactory()
    u.is_email_verified = True
    u.save()
    return u


class ManageDashboardTest(TestCase):
    """管理画面の閲覧権限を検証する。"""

    def setUp(self) -> None:
        self.superuser = make_superuser()
        self.staff_user = make_staff_user()
        self.normal_user = make_normal_user()
        self.client = Client()

    def test_dashboard_requires_login(self) -> None:
        """管理画面にはログインを求める。"""
        response = self.client.get(reverse("manage_dashboard"))
        self.assertIn(response.status_code, [301, 302])

    def test_dashboard_blocked_for_normal_user(self) -> None:
        """一般利用者の管理画面へのアクセスを拒否する。"""
        self.client.force_login(self.normal_user)
        response = self.client.get(reverse("manage_dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_dashboard_blocked_for_staff(self) -> None:
        """スタッフユーザーはアクセス不可"""
        self.client.force_login(self.staff_user)
        response = self.client.get(reverse("manage_dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_dashboard_accessible_to_superuser(self) -> None:
        """管理者は概要を閲覧できる。"""
        self.client.force_login(self.superuser)
        response = self.client.get(reverse("manage_dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "app/manage/dashboard.html")


class ManageContactsTest(TestCase):
    """問い合わせ管理と返信権限を検証する。"""

    def setUp(self) -> None:
        self.superuser = make_superuser()
        self.staff_user = make_staff_user()
        self.normal_user = make_normal_user()

        self.contact = ContactMessage.objects.create(
            user=self.normal_user,
            inquiry_type="bug",
            subject="テスト",
            message="バグがあります",
            status="open",
        )
        self.client = Client()

    def test_contacts_blocked_for_staff(self) -> None:
        """スタッフの問い合わせ一覧へのアクセスを拒否する。"""
        self.client.force_login(self.staff_user)
        response = self.client.get(reverse("manage_contacts"))
        self.assertEqual(response.status_code, 403)

    def test_contacts_blocked_for_normal(self) -> None:
        """一般利用者の問い合わせ一覧へのアクセスを拒否する。"""
        self.client.force_login(self.normal_user)
        response = self.client.get(reverse("manage_contacts"))
        self.assertEqual(response.status_code, 403)

    def test_contacts_accessible_to_superuser(self) -> None:
        """管理者は問い合わせを閲覧できる。"""
        self.client.force_login(self.superuser)
        response = self.client.get(reverse("manage_contacts"))
        self.assertEqual(response.status_code, 200)

    def test_contacts_filter_by_status(self) -> None:
        """問い合わせを対応状況で絞り込む。"""
        self.client.force_login(self.superuser)
        response = self.client.get(reverse("manage_contacts") + "?status=open")
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.contact, response.context["contacts"])

    def test_update_contact_status(self) -> None:
        """問い合わせの対応状況を更新する。"""
        self.client.force_login(self.superuser)
        self.client.post(
            reverse("manage_contact_update", args=[self.contact.id]),
            {"status": "in_progress"},
        )
        self.contact.refresh_from_db()
        self.assertEqual(self.contact.status, "in_progress")

    def test_update_contact_blocked_for_staff(self) -> None:
        """スタッフには対応状況を変更させない。"""
        self.client.force_login(self.staff_user)
        response = self.client.post(
            reverse("manage_contact_update", args=[self.contact.id]),
            {"status": "resolved"},
        )
        self.assertEqual(response.status_code, 403)
        self.contact.refresh_from_db()
        self.assertEqual(self.contact.status, "open")

    def test_update_contact_with_reply(self) -> None:
        """返信を伴う対応更新を反映する。"""
        self.client.force_login(self.superuser)
        self.client.post(
            reverse("manage_contact_update", args=[self.contact.id]),
            {"status": "resolved", "admin_reply": "対応しました"},
        )
        self.contact.refresh_from_db()
        self.assertEqual(self.contact.status, "resolved")
        self.assertEqual(self.contact.admin_reply, "対応しました")
        self.assertIsNotNone(self.contact.admin_reply_at)

    def test_cannot_update_with_invalid_status(self) -> None:
        """未定義の対応状況を拒否する。"""
        self.client.force_login(self.superuser)
        self.client.post(
            reverse("manage_contact_update", args=[self.contact.id]),
            {"status": "invalid_status"},
        )
        self.contact.refresh_from_db()
        self.assertEqual(self.contact.status, "open")


class ManageUsersTest(TestCase):
    """利用者一覧と集計の閲覧制限を検証する。"""

    def setUp(self) -> None:
        self.superuser = make_superuser()
        self.staff_user = make_staff_user()
        self.client = Client()

    def test_users_blocked_for_staff(self) -> None:
        """スタッフには利用者一覧を見せない。"""
        self.client.force_login(self.staff_user)
        response = self.client.get(reverse("manage_users"))
        self.assertEqual(response.status_code, 403)

    def test_users_accessible_to_superuser(self) -> None:
        """管理者は利用者一覧を閲覧できる。"""
        self.client.force_login(self.superuser)
        response = self.client.get(reverse("manage_users"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "app/manage/users.html")

    def test_stats_api_blocked_for_staff(self) -> None:
        """スタッフには統計データを返さない。"""
        self.client.force_login(self.staff_user)
        response = self.client.get(reverse("manage_users_stats_api"))
        self.assertEqual(response.status_code, 403)

    def test_stats_api_returns_json(self) -> None:
        """統計をJSONで返す。"""
        self.client.force_login(self.superuser)
        response = self.client.get(reverse("manage_users_stats_api"))
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertIn("labels", data)
        self.assertIn("new_counts", data)
        self.assertIn("total_counts", data)

    def test_stats_api_limits_invalid_periods(self) -> None:
        """集計期間の未入力・負数・過大な値は安全な範囲に収める。"""
        self.client.force_login(self.superuser)
        url = reverse("manage_users_stats_api")
        for days in ("", "invalid", "-100000000000", "9" * 100):
            with self.subTest(days=days):
                self.assertEqual(self.client.get(url, {"days": days}).status_code, 200)

    def test_stats_api_monthly(self) -> None:
        """月ごとの統計を確認する。"""
        self.client.force_login(self.superuser)
        response = self.client.get(reverse("manage_users_stats_api") + "?period=monthly&days=90")
        self.assertEqual(response.status_code, 200)

    def test_stats_api_verified_only(self) -> None:
        """確認済みアカウントだけを集計する。"""
        self.client.force_login(self.superuser)
        response = self.client.get(reverse("manage_users_stats_api") + "?verified_only=1")
        self.assertEqual(response.status_code, 200)
