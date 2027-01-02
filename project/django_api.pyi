"""アプリが使う Django の動的 API を、モデル・引数・戻り値まで限定して宣言する。"""

from typing import Protocol

from django.http import HttpRequest, HttpResponse
from django.urls import URLPattern

from app.cooking.forms import BaseCookingStepFormSet, CookingStepForm, StepForms
from app.cooking.models import CookingDish, CookingStep
from auth_app.sitemaps import PageSitemap

class _StepFactory(Protocol):
    def inlineformset_factory(
        self,
        parent_model: type[CookingDish],
        model: type[CookingStep],
        *,
        form: type[CookingStepForm],
        formset: type[BaseCookingStepFormSet],
        fields: list[str],
        extra: int,
        can_delete: bool,
        max_num: int,
        validate_max: bool,
    ) -> type[StepForms]: ...

class _SitemapViews(Protocol):
    def sitemap(
        self, request: HttpRequest, sitemaps: dict[str, type[PageSitemap] | PageSitemap]
    ) -> HttpResponse: ...

class _StaticURLs(Protocol):
    def static(self, prefix: str, *, document_root: str) -> list[URLPattern]: ...

step_factory: _StepFactory
sitemap_views: _SitemapViews
static_urls: _StaticURLs
