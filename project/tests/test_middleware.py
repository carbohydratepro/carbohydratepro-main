"""
ミドルウェアのテスト
"""

from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.http import Http404, HttpRequest, HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.urls import path

from auth_app.models import CustomUser
from project.middleware import AdminSecurityMiddleware, MaintenanceModeMiddleware
from tests.credentials import FIXTURE_PASSWORD

User = CustomUser


def _dummy_view(request: HttpRequest) -> HttpResponse:
    return HttpResponse("OK")


# AdminSecurityMiddleware のブロック検証用URLconf（本体には admin を含む名前のURLがないため）
urlpatterns = [
    path("fake-admin/", _dummy_view, name="fake_admin_page"),
]


class MaintenanceModeMiddlewareTest(TestCase):
    """MaintenanceModeMiddleware のテスト"""

    def setUp(self) -> None:
        self.factory = RequestFactory()
        self.middleware = MaintenanceModeMiddleware(_dummy_view)

    @override_settings(MAINTENANCE_MODE=True)
    def test_returns_503_during_maintenance(self) -> None:
        """メンテナンスモード中は503を返す"""
        request = self.factory.get("/")
        request.user = AnonymousUser()
        response = self.middleware(request)
        self.assertEqual(response.status_code, 503)

    @override_settings(MAINTENANCE_MODE=False)
    def test_passes_through_when_not_maintenance(self) -> None:
        """メンテナンスモード無効時は通常レスポンスを返す"""
        request = self.factory.get("/")
        request.user = AnonymousUser()
        response = self.middleware(request)
        self.assertEqual(response.status_code, 200)

    @override_settings(MAINTENANCE_MODE=True)
    def test_staff_can_bypass_maintenance(self) -> None:
        """スタッフユーザーはメンテナンスをバイパスできる"""
        request = self.factory.get("/")
        staff_user = User.accounts().create_user(
            username="staff", email="staff@example.com", password=FIXTURE_PASSWORD, is_staff=True
        )
        request.user = staff_user
        response = self.middleware(request)
        self.assertEqual(response.status_code, 200)

    @override_settings(MAINTENANCE_MODE=True)
    def test_static_files_bypass_maintenance(self) -> None:
        """静的ファイルはメンテナンス中でも通過する"""
        request = self.factory.get("/static/app/styles.css")
        request.user = AnonymousUser()
        response = self.middleware(request)
        self.assertEqual(response.status_code, 200)


class AdminSecurityMiddlewareTest(TestCase):
    """AdminSecurityMiddleware のテスト"""

    def setUp(self) -> None:
        self.factory = RequestFactory()
        self.middleware = AdminSecurityMiddleware(_dummy_view)

    @override_settings(ADMIN_ENABLED=False)
    def test_unnamed_url_pattern_does_not_crash(self) -> None:
        """url_name が None の名前なしURLパターンでも500にならない（本番障害の回帰テスト）"""
        # /admin/ は名前なしパターンのため resolve 結果の url_name が None になる
        request = self.factory.get("/admin/")
        request.user = AnonymousUser()
        response = self.middleware(request)
        self.assertEqual(response.status_code, 200)

    @override_settings(ADMIN_ENABLED=False)
    def test_unresolvable_path_passes_through(self) -> None:
        """resolve できないパスは通常処理を続行する"""
        request = self.factory.get("/no-such-path-xyz/")
        request.user = AnonymousUser()
        response = self.middleware(request)
        self.assertEqual(response.status_code, 200)

    @override_settings(ADMIN_ENABLED=False, ROOT_URLCONF="project.tests.test_middleware")
    def test_blocks_admin_named_url(self) -> None:
        """url_name に admin を含むURLは404でブロックされる"""
        request = self.factory.get("/fake-admin/")
        request.user = AnonymousUser()
        with self.assertRaises(Http404):
            self.middleware(request)

    @override_settings(ADMIN_ENABLED=False)
    def test_secure_admin_is_blocked(self) -> None:
        """secure_admin 名前空間も無効時は404でブロックされる"""
        request = self.factory.get("/system-control-panel/")
        request.user = AnonymousUser()
        with self.assertRaises(Http404):
            self.middleware(request)

    @override_settings(ADMIN_ENABLED=True)
    def test_no_blocking_when_admin_enabled(self) -> None:
        """ADMIN_ENABLED=True のときはブロックしない"""
        request = self.factory.get("/system-control-panel/")
        request.user = AnonymousUser()
        response = self.middleware(request)
        self.assertEqual(response.status_code, 200)


class LegacyAdminUrlTest(TestCase):
    """旧 /admin/ URL のテスト"""

    def test_legacy_admin_url_returns_404(self) -> None:
        """/admin/ は500ではなく404を返す（Http404 を raise しない旧実装の回帰テスト）"""
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 404)


class RobotsTxtTest(TestCase):
    """公開設定と本番用の配信経路を検証する。"""

    def test_does_not_disclose_admin_path(self) -> None:
        """管理用のURLを公開しない。"""
        response = self.client.get("/robots.txt")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "system-control-panel")


class MaintenanceModeComposeTest(TestCase):
    """本番で .env の MAINTENANCE_MODE が gunicorn に届くこと（2026-10-26 に届いていなかった）。"""

    def test_gunicorn_receives_maintenance_mode_from_env_file(self) -> None:
        """実行環境からメンテナンス設定を読み取る。"""

        compose = (Path(settings.BASE_DIR) / "docker-compose-production.yml").read_text(
            encoding="utf-8"
        )
        gunicorn_block = compose.split("\n  gunicorn:", 1)[1].split("\n  nginx:", 1)[0]
        self.assertIn("- MAINTENANCE_MODE=${MAINTENANCE_MODE:-False}", gunicorn_block)

    def test_production_containers_do_not_mount_writable_source_code(self) -> None:
        """本番コンテナに書き込み可能なソースを共有しない。"""

        root = Path(settings.BASE_DIR)
        compose = (root / "docker-compose-production.yml").read_text(encoding="utf-8")
        gunicorn_block = compose.split("\n  gunicorn:", 1)[1].split("\n  nginx:", 1)[0]
        cron_block = compose.split("\n  cron:", 1)[1].split("\nvolumes:", 1)[0]

        self.assertNotIn("- .:/code", compose)
        self.assertIn("read_only: true", gunicorn_block)
        self.assertIn("read_only: true", cron_block)
        self.assertIn("cap_drop:\n      - ALL", gunicorn_block)
        self.assertIn("USER app", (root / "Dockerfile").read_text(encoding="utf-8"))
        for line in (root / "crontab").read_text(encoding="utf-8").splitlines():
            if line and not line.startswith(("#", "PATH=")):
                self.assertIn(" app ", line)
