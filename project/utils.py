"""
共通ユーティリティ関数
"""

import logging
import re
from email.errors import MessageError
from typing import TypedDict

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)


# SMTPException は OSError の派生型。メール送信失敗でも保存済みデータを保つ。
MAIL_ERRORS = (OSError, MessageError, ValueError, RuntimeError, ImproperlyConfigured)


def strip_html_tags(html_content: str) -> str:
    """HTMLタグを除去してプレーンテキストを返す"""
    text = re.sub("<[^<]+?>", "", html_content)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def send_html_email(
    subject: str,
    template_name: str,
    context: dict[str, object],
    recipient_list: list[str],
    from_email: str | None = None,
) -> bool:
    """
    HTMLメールを送信する

    Args:
        subject: メール件名
        template_name: HTMLテンプレートのパス
        context: テンプレートに渡すコンテキスト
        recipient_list: 送信先メールアドレスのリスト
        from_email: 送信元メールアドレス（省略時はDEFAULT_FROM_EMAIL）

    Returns:
        送信成功時はTrue、失敗時はFalse
    """
    if from_email is None:
        from_email = settings.DEFAULT_FROM_EMAIL

    try:
        html_message = render_to_string(template_name, context)
        text_message = strip_html_tags(html_message)

        email_message = EmailMultiAlternatives(
            subject=subject, body=text_message, from_email=from_email, to=recipient_list
        )
        email_message.attach_alternative(html_message, "text/html")
        if email_message.send() != 1:
            logger.warning("No email delivered")
            return False

        logger.info("Email delivery completed (recipients=%d)", len(recipient_list))
        return True

    except Exception as e:
        # 独自のメールバックエンドが送信失敗を任意の例外で報告する場合もある。
        logger.error("Email delivery failed (%s)", type(e).__name__)
        return False


# グラフ用カラーパレット
class ChartColors(TypedDict):
    """各グラフが利用する配色。"""

    category: list[str]
    major_category: dict[str, str]
    no_data: str
    expense_bar: str
    balance_line: str


CHART_COLORS: ChartColors = {
    # カテゴリ別パレット（カテゴリIDのmod割り当てで色を固定）
    "category": [
        "#FF6B6B",
        "#4ECDC4",
        "#45B7D1",
        "#96CEB4",
        "#FFEAA7",
        "#DDA0DD",
        "#98D8C8",
        "#F7DC6F",
        "#BB8FCE",
        "#85C1E9",
        "#F1948A",
        "#82E0AA",
        "#F8C471",
        "#AED6F1",
        "#A9DFBF",
    ],
    "major_category": {
        "variable": "#E74C3C",
        "fixed": "#3498DB",
        "special": "#9B59B6",
    },
    "no_data": "#BDC3C7",
    "expense_bar": "#FF6384",
    "balance_line": "#36A2EB",
}

# 大分類の日本語ラベル
MAJOR_CATEGORY_LABELS = {
    "variable": "変動費",
    "fixed": "固定費",
    "special": "特別費",
}
