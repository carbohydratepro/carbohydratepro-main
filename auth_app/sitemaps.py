"""サイトマップ定義"""

from typing import TYPE_CHECKING

from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from project.public_pages import INDEXED_DEMOS

if TYPE_CHECKING:
    PageSitemap = Sitemap[str]
else:
    PageSitemap = Sitemap


class PublicPagesSitemap(PageSitemap):
    """公開ページのサイトマップ"""

    protocol = "https"
    changefreq = "weekly"

    def items(self) -> list[str]:
        return [
            "top",
            "login",
            "signup",
            *INDEXED_DEMOS,
        ]

    def location(self, item: str) -> str:
        return reverse(item)

    def priority(self, item: str) -> float:  # type: ignore[override]
        """サイトマップでの優先度を返す。"""
        if item == "top":
            return 1.0
        if item.startswith("demo_"):
            return 0.7
        return 0.5
