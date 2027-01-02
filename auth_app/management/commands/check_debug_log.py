"""手動実行用の旧デバッグ通知。メールには件数のみを含める。"""

from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from auth_app.security_rules import HEADER
from project.utils import MAIL_ERRORS


def _recent_counts(path: Path, start: datetime, end: datetime) -> Counter[str]:
    """直前のログ見出しからトレースの時刻を判定し、本文は保持しない。"""
    counts: Counter[str] = Counter()
    recent = False
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            match = HEADER.match(line)
            if match:
                level, stamp, millis = match.groups()
                try:
                    logged = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S").replace(
                        microsecond=int(millis or 0) * 1000,
                        tzinfo=timezone.get_default_timezone(),
                    )
                except ValueError:
                    recent = False
                    continue
                recent = start <= logged <= end
                if recent and level in ("WARNING", "ERROR", "CRITICAL"):
                    counts[level] += 1
            elif recent and line.startswith("Traceback (most recent call last)"):
                counts["Traceback"] += 1
    return counts


class Command(BaseCommand):
    """手動で直近5分のエラー数を通知する。"""

    help = "django_debug.logの直近5分間の警告・エラー件数をメール通知"

    def handle(self, *args: object, **options: object) -> None:
        path = Path(settings.APP_LOG_DIR) / "django_debug.log"
        now = timezone.now()
        start = now - timedelta(minutes=5)
        try:
            counts = _recent_counts(path, start, now)
        except FileNotFoundError:
            self.stdout.write(self.style.WARNING("django_debug.logファイルが見つかりません"))
            return
        except (OSError, UnicodeError) as exc:
            raise CommandError("デバッグログを読み込めませんでした") from exc
        if not counts:
            self.stdout.write("過去5分間に新しいエラーログはありません")
            return
        self.send_debug_log_alert(counts, start, now)
        self.stdout.write(
            self.style.SUCCESS(f"デバッグログ通知を送信しました（{counts.total()}件）")
        )

    @staticmethod
    def send_debug_log_alert(counts: Counter[str], start: datetime, end: datetime) -> None:
        """生ログ、認証情報、スタックトレースは送信しない。"""
        lines = [
            "Django アプリケーション エラーレポート",
            f"{timezone.localtime(start):%Y-%m-%d %H:%M:%S} ～ "
            f"{timezone.localtime(end):%Y-%m-%d %H:%M:%S}",
            *(
                f"{level}　{counts[level]}件"
                for level in ("CRITICAL", "ERROR", "WARNING", "Traceback")
            ),
        ]
        try:
            delivered = send_mail(
                subject=f"【Djangoエラーレポート】アプリケーションエラー検知 ({counts.total()}件)",
                message="\n".join(lines),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[settings.SECURITY_ALERT_EMAIL],
                fail_silently=False,
            )
        except MAIL_ERRORS as exc:
            raise CommandError("デバッグログ通知を送信できませんでした") from exc
        if delivered < 1:
            raise CommandError("デバッグログ通知を送信できませんでした")
