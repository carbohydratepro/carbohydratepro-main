"""
外部カレンダー（ICS購読）のテスト
"""

from datetime import datetime, time, timedelta
from http.server import HTTPServer
from socketserver import StreamRequestHandler
from threading import Thread
from unittest.mock import MagicMock, patch

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from urllib3.exceptions import ReadTimeoutError

from app.home_views import build_dashboard_context
from app.task import services
from app.task.models import ExternalCalendar, ExternalEvent, Task
from project.json_types import is_json_array
from tests.factories import UserFactory


def build_test_ics(base_date: datetime) -> bytes:
    """テスト用ICS（時間指定・終日・週次繰り返し）を生成する。"""
    day = base_date.strftime("%Y%m%d")
    next_day = (base_date + timedelta(days=1)).strftime("%Y%m%d")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Test//Test//EN",
        "BEGIN:VEVENT",
        "UID:single-1",
        f"DTSTART;TZID=Asia/Tokyo:{day}T100000",
        f"DTEND;TZID=Asia/Tokyo:{day}T110000",
        "SUMMARY:歯科検診",
        "END:VEVENT",
        "BEGIN:VEVENT",
        "UID:allday-1",
        f"DTSTART;VALUE=DATE:{day}",
        f"DTEND;VALUE=DATE:{next_day}",
        "SUMMARY:資源ごみの日",
        "END:VEVENT",
        "BEGIN:VEVENT",
        "UID:weekly-1",
        f"DTSTART;TZID=Asia/Tokyo:{day}T190000",
        f"DTEND;TZID=Asia/Tokyo:{day}T200000",
        "RRULE:FREQ=WEEKLY;COUNT=3",
        "SUMMARY:ジム",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(lines).encode("utf-8")


class UrlValidationTest(TestCase):
    """URL正規化とSSRF対策のテスト"""

    def test_webcal_is_converted_to_https(self) -> None:
        """webcal:// は https:// に変換されること"""
        url = services.normalize_external_calendar_url("webcal://example.com/cal.ics")
        self.assertEqual(url, "https://example.com/cal.ics")

    def test_invalid_scheme_is_rejected(self) -> None:
        """http/https 以外のスキームは拒否されること"""
        for bad_url in ["ftp://example.com/cal.ics", "file:///etc/passwd", "example.com/cal.ics"]:
            with self.assertRaises(ValueError):
                services.normalize_external_calendar_url(bad_url)

    def test_credentials_and_nonstandard_ports_are_rejected(self) -> None:
        """認証情報入りのURLと許可外ポートを拒否する。"""
        for bad_url in [
            "https://user:password@example.com/cal.ics",
            "https://example.com:8443/cal.ics",
            "http://example.com:8080/cal.ics",
        ]:
            with self.assertRaises(ValueError):
                services.normalize_external_calendar_url(bad_url)

    def test_private_hosts_are_rejected(self) -> None:
        """プライベート/ループバック/メタデータIPへのアクセスは拒否されること"""
        for host in ["127.0.0.1", "10.0.0.1", "192.168.1.1", "169.254.169.254", "localhost"]:
            with self.assertRaises(ValueError):
                services.resolve_public_ip(host, 443)

    def test_public_host_is_allowed(self) -> None:
        """グローバルIPは許可されること"""
        self.assertEqual(services.resolve_public_ip("8.8.8.8", 443), "8.8.8.8")

    def test_redirect_to_private_host_is_rejected(self) -> None:
        """リダイレクト先がプライベートIPの場合は拒否されること"""
        with patch(
            "app.task.services.request_pinned_url",
            return_value=(302, {"Location": "http://127.0.0.1/steal"}, b""),
        ):
            with self.assertRaises(ValueError):
                services.fetch_external_ics("https://93.184.216.34/cal.ics")

    def test_fetch_connects_to_the_validated_ip(self) -> None:
        """検証済みの接続先からカレンダーを取得する。"""
        with (
            patch("app.task.services.resolve_public_ip", return_value="8.8.8.8") as resolve,
            patch(
                "app.task.services.request_pinned_url",
                return_value=(200, {}, b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"),
            ) as request,
        ):
            content = services.fetch_external_ics("https://example.com/cal.ics")

        self.assertIn(b"VCALENDAR", content)
        resolve.assert_called_once_with("example.com", 443)
        request.assert_called_once_with("https://example.com/cal.ics", "8.8.8.8")

    def test_pinned_https_request_preserves_tls_hostname(self) -> None:
        """接続先を固定しても証明書の検証には元のホスト名を使う。"""
        response = MagicMock(status=200, headers={})
        response.stream.return_value = [b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"]
        pool = MagicMock()
        pool.urlopen.return_value = response

        with patch("urllib3.HTTPSConnectionPool", return_value=pool) as pool_class:
            status, _, content = services.request_pinned_url(
                "https://example.com/cal.ics",
                "8.8.8.8",
            )

        self.assertEqual(status, 200)
        self.assertIn(b"VCALENDAR", content)
        _, kwargs = pool_class.call_args
        self.assertEqual(pool_class.call_args.args[0], "8.8.8.8")
        self.assertEqual(kwargs["assert_hostname"], "example.com")
        self.assertEqual(kwargs["server_hostname"], "example.com")
        self.assertEqual(pool.urlopen.call_args.args[:2], ("GET", "/cal.ics"))

    def test_calendar_refuses_unsupported_encoding_and_invalid_length_before_reading(self) -> None:
        """不正な符号化や長さを受信前に拒否する。"""
        for headers in (
            {"Content-Encoding": "gzip"},
            {"Content-Encoding": "br"},
            {"Content-Length": "not-a-number"},
            {"Content-Length": str(services.EXTERNAL_MAX_ICS_BYTES + 1)},
            {"Content-Length": "4", "Transfer-Encoding": "chunked"},
        ):
            with self.subTest(headers=headers), patch("urllib3.HTTPSConnectionPool") as factory:
                pool = factory.return_value
                response = pool.urlopen.return_value
                response.status, response.headers = 200, headers
                with self.assertRaises(ValueError):
                    services.request_pinned_url("https://example.com/cal.ics", "8.8.8.8")
                response.stream.assert_not_called()
                response.close.assert_called_once()
                pool.close.assert_called_once()

    def test_uncompressed_body_is_bounded_without_content_length(self) -> None:
        """長さの通知がなくても受信量を制限する。"""
        with (
            patch("urllib3.HTTPSConnectionPool") as factory,
            patch.object(services, "EXTERNAL_MAX_ICS_BYTES", 4),
        ):
            response = factory.return_value.urlopen.return_value
            response.status, response.headers = 200, {}
            response.stream.return_value = [b"12", b"34"]
            self.assertEqual(
                services.request_pinned_url("https://example.com/", "8.8.8.8")[2], b"1234"
            )
            response.stream.assert_called_once_with(65536, decode_content=False)
            response.stream.return_value = [b"12", b"345"]
            with self.assertRaisesRegex(ValueError, "大きすぎ"):
                services.request_pinned_url("https://example.com/", "8.8.8.8")

    def test_truncated_response_fails_locally_without_disclosing_subscription(self) -> None:
        """途中で切れた応答のエラーに購読先を含めない。"""

        class InterruptedCalendar(StreamRequestHandler):
            """HTTP のチャンクを送信途中で切断するローカルサーバー。"""

            def handle(self) -> None:
                self.connection.settimeout(2)
                while self.rfile.readline(8192) not in (b"\r\n", b""):
                    pass
                self.wfile.write(
                    b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n4\r\nDATA\r\n"
                )

        with HTTPServer(("127.0.0.1", 0), InterruptedCalendar) as server:
            thread = Thread(
                target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
            )
            thread.start()
            try:
                url = f"http://example.com:{server.server_port}/calendar?subscription=private"
                for _ in range(5):
                    with self.assertRaisesRegex(ValueError, "正常に取得") as failure:
                        services.request_pinned_url(url, "127.0.0.1")
                    self.assertNotIn("private", str(failure.exception))
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_timeout_closes_connection_and_omits_url(self) -> None:
        """時間切れで接続を閉じ購読先を伏せる。"""

        with patch("urllib3.HTTPSConnectionPool") as factory:
            pool = factory.return_value
            pool.urlopen.side_effect = ReadTimeoutError(pool, "/private", "timeout")
            with self.assertRaisesRegex(ValueError, "正常に取得") as failure:
                services.request_pinned_url("https://example.com/private", "8.8.8.8")
            self.assertNotIn("private", str(failure.exception))
            self.assertEqual(
                factory.call_args.kwargs["timeout"].read_timeout,
                services.EXTERNAL_FETCH_TIMEOUT_SECONDS,
            )
            self.assertFalse(pool.urlopen.call_args.kwargs["retries"])
            self.assertFalse(pool.urlopen.call_args.kwargs["redirect"])
            pool.close.assert_called_once()

    def test_mixed_public_and_private_dns_answers_are_rejected(self) -> None:
        """名前解決結果に非公開の接続先が混ざる場合は拒否する。"""
        answers = [
            (2, 1, 6, "", ("8.8.8.8", 443)),
            (2, 1, 6, "", ("127.0.0.1", 443)),
        ]
        with patch("socket.getaddrinfo", return_value=answers):
            with self.assertRaises(ValueError):
                services.resolve_public_ip("example.com", 443)


class SyncExternalCalendarTest(TestCase):
    """同期処理のテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.calendar = ExternalCalendar.objects.create(
            user=self.user,
            name="テストカレンダー",
            url="https://example.com/cal.ics",
            color="#4285f4",
        )
        tomorrow = timezone.localdate() + timedelta(days=1)
        self.base_date = datetime.combine(tomorrow, time.min)

    def test_sync_creates_events_with_rrule_expansion(self) -> None:
        """時間指定・終日・RRULE展開を含むイベントが取り込まれること"""
        ics = build_test_ics(self.base_date)
        with patch("app.task.services.fetch_external_ics", return_value=ics):
            count = services.sync_external_calendar(self.calendar)

        # 単発1 + 終日1 + 週次3回 = 5件
        self.assertEqual(count, 5)
        self.assertEqual(self.calendar.events.count(), 5)

        allday = self.calendar.events.get(uid="allday-1")
        self.assertTrue(allday.all_day)
        self.assertEqual(timezone.localtime(allday.start_date).date(), self.base_date.date())
        # 排他的DTENDが包含に変換されている（同日終わり）
        self.assertEqual(timezone.localtime(allday.end_date).date(), self.base_date.date())

        timed = self.calendar.events.get(uid="single-1")
        self.assertFalse(timed.all_day)
        self.assertEqual(timezone.localtime(timed.start_date).hour, 10)

        self.assertEqual(self.calendar.events.filter(uid="weekly-1").count(), 3)

        self.calendar.refresh_from_db()
        self.assertIsNotNone(self.calendar.last_synced_at)
        self.assertEqual(self.calendar.last_error, "")

    def test_sync_replaces_existing_events(self) -> None:
        """再同期でイベントが洗い替えされ重複しないこと"""
        ics = build_test_ics(self.base_date)
        with patch("app.task.services.fetch_external_ics", return_value=ics):
            services.sync_external_calendar(self.calendar)
            services.sync_external_calendar(self.calendar)
        self.assertEqual(self.calendar.events.count(), 5)

    def test_sync_limits_recurrence_expansion_during_query(self) -> None:
        """全件展開後ではなく、クエリ段階で取り込み件数を制限すること"""
        query = MagicMock()
        empty_page: list[object] = []
        query.paginate.return_value = iter([empty_page])
        ics = build_test_ics(self.base_date)
        with (
            patch("app.task.services.fetch_external_ics", return_value=ics),
            patch("recurring_ical_events.of", return_value=query),
        ):
            count = services.sync_external_calendar(self.calendar)

        self.assertEqual(count, 0)
        page_size, range_start, range_end = query.paginate.call_args.args
        self.assertEqual(page_size, services.EXTERNAL_MAX_EVENTS)
        self.assertLess(range_start, range_end)
        query.between.assert_not_called()

    def test_sync_failure_records_error_and_keeps_events(self) -> None:
        """同期失敗時はエラーを記録し、既存イベントを保持すること"""
        ics = build_test_ics(self.base_date)
        with patch("app.task.services.fetch_external_ics", return_value=ics):
            services.sync_external_calendar(self.calendar)

        with patch(
            "app.task.services.fetch_external_ics",
            side_effect=services.CalendarFetchError("接続エラー"),
        ):
            success, message = services.sync_external_calendar_safe(self.calendar)

        self.assertFalse(success)
        self.assertIn("接続エラー", message)
        self.calendar.refresh_from_db()
        self.assertEqual(self.calendar.last_error, "接続エラー")
        self.assertEqual(self.calendar.events.count(), 5)

    def test_sync_does_not_persist_private_parser_details(self) -> None:
        """外部ライブラリの例外の本文や購読先を保存・表示しない。"""
        with patch("app.task.services.fetch_external_ics", side_effect=ValueError("private-feed")):
            success, message = services.sync_external_calendar_safe(self.calendar)
        self.assertFalse(success)
        self.calendar.refresh_from_db()
        self.assertNotIn("private-feed", message)
        self.assertEqual(self.calendar.last_error, message)


class ExternalCalendarViewTest(TestCase):
    """タスク設定画面の外部カレンダー管理のテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.client = Client()
        self.client.force_login(self.user)

    def test_settings_page_shows_external_calendar_section(self) -> None:
        """設定画面に外部カレンダーセクションが表示されること"""
        response = self.client.get("/carbohydratepro/tasks/settings/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "外部カレンダーの取り込み")

    def test_outlook_ics_subscription_is_read_only(self) -> None:
        """外部から購読する予定は読み取りに限る。"""

        settings_url = reverse("task_settings")
        url = "https://outlook.office365.com/owa/calendar/example/calendar.ics"
        sample = build_test_ics(
            datetime.combine(timezone.localdate() + timedelta(days=1), time.min)
        )
        with patch("app.task.services.fetch_external_ics", return_value=sample):
            response = self.client.post(
                settings_url,
                {
                    "add_external_calendar": "1",
                    "name": "Outlook",
                    "url": url,
                    "color": "#4285f4",
                },
            )
        self.assertRedirects(response, settings_url)
        calendar = ExternalCalendar.objects.get(user=self.user, url=url)
        self.assertEqual(calendar.events.count(), 5)
        settings = self.client.get(settings_url)
        self.assertContains(settings, "Webから購読")
        self.assertContains(settings, "読み取り専用")

    def test_add_external_calendar(self) -> None:
        """外部カレンダーを追加すると即時同期されること"""
        with patch(
            "app.task.services.sync_external_calendar_safe",
            return_value=(True, "5件のイベントを取り込みました。"),
        ) as mock_sync:
            response = self.client.post(
                "/carbohydratepro/tasks/settings/",
                {
                    "add_external_calendar": "1",
                    "name": "Googleカレンダー",
                    "url": "webcal://calendar.google.com/calendar/ical/test/basic.ics",
                    "color": "#4285f4",
                },
            )
        self.assertRedirects(response, "/carbohydratepro/tasks/settings/")
        calendar = ExternalCalendar.objects.get(user=self.user)
        self.assertEqual(calendar.name, "Googleカレンダー")
        # webcal:// が https:// に正規化されている
        self.assertTrue(calendar.url.startswith("https://"))
        mock_sync.assert_called_once()

    def test_add_duplicate_url_is_rejected(self) -> None:
        """同じURLの二重登録はエラーになること"""
        ExternalCalendar.objects.create(
            user=self.user,
            name="既存",
            url="https://example.com/cal.ics",
        )
        with patch("app.task.services.sync_external_calendar_safe", return_value=(True, "")):
            self.client.post(
                "/carbohydratepro/tasks/settings/",
                {
                    "add_external_calendar": "1",
                    "name": "重複",
                    "url": "https://example.com/cal.ics",
                    "color": "#4285f4",
                },
            )
        self.assertEqual(ExternalCalendar.objects.filter(user=self.user).count(), 1)

    def test_invalid_url_is_rejected(self) -> None:
        """不正なスキームのURLは登録できないこと"""
        self.client.post(
            "/carbohydratepro/tasks/settings/",
            {
                "add_external_calendar": "1",
                "name": "不正",
                "url": "ftp://example.com/cal.ics",
                "color": "#4285f4",
            },
        )
        self.assertEqual(ExternalCalendar.objects.count(), 0)

    def test_delete_external_calendar(self) -> None:
        """外部カレンダーを削除できること"""
        calendar = ExternalCalendar.objects.create(
            user=self.user,
            name="削除対象",
            url="https://example.com/cal.ics",
        )
        self.client.post(
            "/carbohydratepro/tasks/settings/",
            {
                "delete_external_calendar": "1",
                "external_calendar_id": calendar.id,
            },
        )
        self.assertEqual(ExternalCalendar.objects.count(), 0)

    def test_cannot_manage_other_users_calendar(self) -> None:
        """他ユーザーの外部カレンダーは操作できないこと"""
        other_calendar = ExternalCalendar.objects.create(
            user=UserFactory(),
            name="他人の",
            url="https://example.com/other.ics",
        )
        response = self.client.post(
            "/carbohydratepro/tasks/settings/",
            {
                "delete_external_calendar": "1",
                "external_calendar_id": other_calendar.id,
            },
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(ExternalCalendar.objects.count(), 1)


class ExternalEventDisplayTest(TestCase):
    """外部イベントの表示統合のテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.client = Client()
        self.client.force_login(self.user)
        self.calendar = ExternalCalendar.objects.create(
            user=self.user,
            name="Google",
            url="https://example.com/cal.ics",
            color="#4285f4",
        )
        today = timezone.localdate()
        start = timezone.make_aware(datetime.combine(today, time(15, 0)))
        self.event = ExternalEvent.objects.create(
            calendar=self.calendar,
            uid="ev-1",
            title="外部の打ち合わせ",
            start_date=start,
            end_date=start + timedelta(hours=1),
            all_day=False,
        )

    def test_dashboard_includes_external_events(self) -> None:
        """ダッシュボードの今日のタスクに外部イベントが含まれること"""
        context = build_dashboard_context(self.user)
        today = context["today_tasks"]
        if not is_json_array(today):
            self.fail("予定の一覧がありません。")
        titles: list[str] = []
        for item in today:
            if not isinstance(item, (Task, ExternalEvent)):
                self.fail("予定以外のオブジェクトが含まれています。")
            titles.append(item.title)
        self.assertIn("外部の打ち合わせ", titles)
        self.assertEqual(context["today_tasks_count"], 1)

    def test_day_api_includes_external_events(self) -> None:
        """日別タスクAPIに外部イベントが読み取り専用で含まれること"""
        today = timezone.localdate().strftime("%Y-%m-%d")
        response = self.client.get(f"/carbohydratepro/tasks/day/{today}/")
        data = response.json()
        self.assertTrue(data["success"])
        external = [t for t in data["tasks"] if t.get("is_external")]
        self.assertEqual(len(external), 1)
        self.assertEqual(external[0]["title"], "外部の打ち合わせ")
        self.assertEqual(external[0]["calendar"]["color"], "#4285f4")

    def test_month_view_shows_external_events(self) -> None:
        """月カレンダーに外部イベントが表示されること"""
        response = self.client.get("/carbohydratepro/tasks/?view_mode=month")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "外部の打ち合わせ")
        self.assertContains(response, "external-event")

    def test_day_view_shows_external_events_without_edit(self) -> None:
        """日表示ガントに外部イベントが編集リンクなしで表示されること"""
        today = timezone.localdate().strftime("%Y-%m-%d")
        response = self.client.get(f"/carbohydratepro/tasks/?view_mode=day&target_date={today}")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "外部の打ち合わせ")
        self.assertContains(response, "gantt-bar-external")
        # 外部イベントには編集モーダルのonclickが付かない
        content = response.content.decode("utf-8")
        self.assertNotIn(f"openEditTaskModal({self.event.id})", content)
