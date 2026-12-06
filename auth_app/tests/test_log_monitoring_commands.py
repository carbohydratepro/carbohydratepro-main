"""ログ監視管理コマンドのテスト。"""

from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from auth_app.models import SecurityReportDelivery


class DailySecurityReportCommandTest(TestCase):
    def setUp(self) -> None:
        self.temporary_directory = TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.base_dir = Path(self.temporary_directory.name)

    def _write_log(self, filename: str, lines: list[str]) -> None:
        (self.base_dir / filename).write_text("\n".join(lines) + "\n", encoding="utf-8")

    @override_settings(SEND_PERIODIC_SECURITY_EMAIL=False)
    @patch("auth_app.management.commands.check_security_log.send_mail")
    def test_disabled_report_does_not_send_mail(self, send_mail_mock: MagicMock) -> None:
        with override_settings(BASE_DIR=self.base_dir, APP_LOG_DIR=self.base_dir):
            call_command("check_security_log")
        send_mail_mock.assert_not_called()

    @override_settings(
        SEND_PERIODIC_SECURITY_EMAIL=True,
        SECURITY_REPORT_MAX_DETAILS=2,
        SECURITY_ALERT_EMAIL="security@example.com",
    )
    @patch("auth_app.management.commands.check_security_log.send_mail")
    def test_report_aggregates_noise_without_copying_private_details(
        self,
        send_mail_mock: MagicMock,
    ) -> None:
        timestamp = timezone.localtime().strftime("%Y-%m-%d %H:%M:%S")
        self._write_log(
            "security.log",
            [
                f"WARNING {timestamp},000 middleware 1 1 Unauthenticated admin access attempt",
                f"WARNING {timestamp},000 services 1 1 存在しないユーザーへのログイン試行",
                f"WARNING {timestamp},000 services 1 1 特権ユーザーログイン検知 A",
                f"WARNING {timestamp},000 services 1 1 特権ユーザーログイン検知 B",
            ],
        )
        self._write_log(
            "django_debug.log",
            [
                f"WARNING {timestamp},000 log 1 1 Not Found: /wp-login.php",
                f"ERROR {timestamp},000 views 1 1 application error",
            ],
        )

        with override_settings(BASE_DIR=self.base_dir, APP_LOG_DIR=self.base_dir):
            call_command("check_security_log", hours=24)

        send_mail_mock.assert_called_once()
        call_kwargs = send_mail_mock.call_args.kwargs
        self.assertEqual(call_kwargs["recipient_list"], ["security@example.com"])
        self.assertIn("管理画面の探索: 1件", call_kwargs["message"])
        self.assertIn("ログイン失敗・ロック: 1件", call_kwargs["message"])
        self.assertIn("- ERROR: 1件", call_kwargs["message"])
        self.assertNotIn("Not Found: /wp-login.php", call_kwargs["message"])
        self.assertIn("特権ユーザーのログイン（本人確認が必要）: 2件", call_kwargs["message"])
        self.assertNotIn("application error", call_kwargs["message"])

        delivery = SecurityReportDelivery.objects.get(report_date=timezone.localdate())
        self.assertEqual(delivery.status, SecurityReportDelivery.STATUS_SENT)
        self.assertEqual(delivery.security_event_count, 4)
        self.assertEqual(delivery.critical_error_count, 1)

    @override_settings(SEND_PERIODIC_SECURITY_EMAIL=True)
    @patch("auth_app.management.commands.check_security_log.send_mail")
    def test_report_is_sent_at_most_once_per_day(self, send_mail_mock: MagicMock) -> None:
        timestamp = timezone.localtime().strftime("%Y-%m-%d %H:%M:%S")
        self._write_log(
            "security.log",
            [f"WARNING {timestamp},000 middleware 1 1 Unauthenticated admin access attempt"],
        )

        with override_settings(BASE_DIR=self.base_dir, APP_LOG_DIR=self.base_dir):
            call_command("check_security_log", hours=24)
            call_command("check_security_log", hours=24)

        send_mail_mock.assert_called_once()
        self.assertEqual(
            SecurityReportDelivery.objects.filter(
                report_date=timezone.localdate(),
                status=SecurityReportDelivery.STATUS_SENT,
            ).count(),
            1,
        )

    @override_settings(SEND_PERIODIC_SECURITY_EMAIL=True)
    @patch("auth_app.management.commands.check_security_log.send_mail")
    def test_failed_report_can_be_retried(self, send_mail_mock: MagicMock) -> None:
        timestamp = timezone.localtime().strftime("%Y-%m-%d %H:%M:%S")
        self._write_log(
            "security.log",
            [f"WARNING {timestamp},000 middleware 1 1 Unauthenticated admin access attempt"],
        )
        send_mail_mock.side_effect = [RuntimeError("SMTP error"), None]

        with override_settings(BASE_DIR=self.base_dir, APP_LOG_DIR=self.base_dir):
            with self.assertRaises(CommandError):
                call_command("check_security_log", hours=24)
            call_command("check_security_log", hours=24)

        self.assertEqual(send_mail_mock.call_count, 2)
        delivery = SecurityReportDelivery.objects.get(report_date=timezone.localdate())
        self.assertEqual(delivery.status, SecurityReportDelivery.STATUS_SENT)

    @override_settings(SEND_PERIODIC_SECURITY_EMAIL=True)
    @patch("auth_app.management.commands.check_security_log.send_mail")
    def test_report_ignores_logs_outside_window(self, send_mail_mock: MagicMock) -> None:
        timestamp = (timezone.localtime() - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
        self._write_log(
            "security.log",
            [f"WARNING {timestamp},000 middleware 1 1 Unauthenticated admin access attempt"],
        )

        with override_settings(BASE_DIR=self.base_dir, APP_LOG_DIR=self.base_dir):
            call_command("check_security_log", hours=24)

        send_mail_mock.assert_not_called()
