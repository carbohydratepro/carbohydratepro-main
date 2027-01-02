"""project URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/stable/topics/http/urls/
"""

from django.apps import apps
from django.conf import settings
from django.contrib import admin
from django.contrib.admin.sites import AdminSite
from django.http import Http404, HttpRequest, HttpResponse
from django.urls import include, path
from django.views.generic import TemplateView

from app.media_views import protected_media
from app.task.views import calendar_feed
from auth_app.forms import LockedAdminAuthenticationForm
from auth_app.models import CustomUser
from auth_app.sitemaps import PublicPagesSitemap
from project.django_api import sitemap_views, static_urls


# 管理サイトのカスタマイズ
class SecureAdminSite(AdminSite):
    """管理権限を検証する専用サイト。"""

    site_header = "システム管理"
    site_title = "システム管理"
    index_title = "システム管理"
    login_form = LockedAdminAuthenticationForm

    def has_permission(self, request: HttpRequest) -> bool:
        # スーパーユーザーかつスタッフのみアクセス可能
        user = request.user
        return (
            isinstance(user, CustomUser) and user.is_active and user.is_superuser and user.is_staff
        )


# カスタム管理サイトのインスタンス作成
secure_admin_site = SecureAdminSite(name="secure_admin")

# 既存の登録済みモデルを新しい管理サイトに移行

for app_config in apps.get_app_configs():
    for model in app_config.get_models():
        if admin.site.is_registered(model):
            model_admin = admin.site.get_model_admin(model)
            admin.register(model, site=secure_admin_site)(type(model_admin))


# 旧管理URL用のビュー（Http404 は return ではなく raise しないと500になる）
def admin_not_found(request: HttpRequest) -> HttpResponse:
    """非公開の管理画面の所在を明かさない。"""
    raise Http404("Page not found")


# robots.txt配信用のビュー
def robots_txt(request: HttpRequest) -> HttpResponse:
    """検索エンジン向けに公開範囲を示す。"""
    site_url = f"{settings.SITE_PROTOCOL}://{settings.SITE_DOMAIN}"
    lines = [
        "User-agent: *",
        "# 認証が必要なページはクロール禁止",
        "Disallow: /carbohydratepro/",
        "Disallow: /admin/",
        "Disallow: /password_reset/",
        "Disallow: /password_change/",
        "Disallow: /edit/",
        "Disallow: /verify-email/",
        "",
        f"Sitemap: {site_url}/sitemap.xml",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")


def public_sitemap(request: HttpRequest) -> HttpResponse:
    """認証なしで閲覧できるページからサイトマップを生成する。"""
    return sitemap_views.sitemap(request, sitemaps={"static": PublicPagesSitemap})


urlpatterns = [
    # 本番では ADMIN_ENABLED=False のときミドルウェアが404にする
    path("system-control-panel/", secure_admin_site.urls),
    # 元の管理URLは404エラーを返す
    path("admin/", admin_not_found),
    # SEO
    path("robots.txt", robots_txt),
    path("sitemap.xml", public_sitemap, name="django.contrib.sitemaps.views.sitemap"),
    # PWA: Service Worker はルートスコープで配信する必要がある
    path(
        "sw.js",
        TemplateView.as_view(template_name="sw.js", content_type="application/javascript"),
        name="service_worker",
    ),
    path("offline/", TemplateView.as_view(template_name="offline.html"), name="offline"),
    # ICSカレンダー配信（トークン認証のためログイン不要）
    path("calendar/<uuid:token>.ics", calendar_feed, name="calendar_feed"),
    path("media/<path:file_path>", protected_media, name="protected_media"),
    path("carbohydratepro/", include("app.urls")),
    path("", include("auth_app.urls")),
]

if settings.DEBUG:
    urlpatterns += static_urls.static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
