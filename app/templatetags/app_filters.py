"""日付・金額・検索結果の表示用フィルター。"""

import re
from decimal import Decimal
from typing import overload

from django import template
from django.forms import BoundField
from django.utils.html import escape, format_html, format_html_join

register = template.Library()


@register.filter(name="add_class")
def add_class(value: BoundField, arg: str) -> str:
    """フォーム部品に表示用のクラスを付ける。"""
    return value.as_widget(attrs={"class": arg})


@register.filter(name="highlight")
def highlight(text: object, search: str | None) -> str:
    """元の文字列で検索し、分割後の各部分を個別にエスケープする。"""
    if not search:
        return escape(text)
    parts = re.split(f"({re.escape(search)})", str(text), flags=re.IGNORECASE)
    return format_html_join(
        "",
        "{}",
        (
            (format_html("<mark>{}</mark>", part) if index % 2 else escape(part),)
            for index, part in enumerate(parts)
        ),
    )


@register.filter(name="comma_format")
def comma_format(value: object) -> str:
    """数値を三桁区切りでフォーマットするフィルター"""
    if value is None:
        return "0"

    try:
        # まず数値型に変換
        if isinstance(value, str):
            # 文字列の場合
            if "." in value:
                num_value = float(value)
            else:
                num_value = int(value)
        elif isinstance(value, Decimal):
            # Decimal型の場合、floatに変換してから整数化
            num_value = float(value)
        elif isinstance(value, (int, float)):
            num_value = value
        else:
            # その他の型はそのまま返す
            return str(value)

        # 整数部分のみを取り出して三桁区切り
        int_value = int(num_value)
        return f"{int_value:,}"
    except ValueError, TypeError, AttributeError:
        # エラーが発生した場合は元の値を返す
        return str(value)


@register.filter(name="money_size_class")
def money_size_class(value: object) -> str:
    """金額の桁数に応じた折り返し防止用CSSクラスを返す。"""
    try:
        digit_count = len(str(abs(int(Decimal(str(value))))))
    except ValueError, TypeError, ArithmeticError:
        digit_count = 1
    return "money-value money-value-long" if digit_count >= 8 else "money-value"


@overload
def darker(color: str, factor: float = 0.7) -> str: ...


@overload
def darker(color: None, factor: float = 0.7) -> None: ...


@register.filter(name="darker")
def darker(color: str | None, factor: float = 0.7) -> str | None:
    """色を暗くするフィルター"""
    if not color:
        return color

    # #記号を除去
    color = color.lstrip("#")

    # 16進数カラーコードをRGBに変換
    try:
        if len(color) == 3:
            # 3桁の場合は6桁に変換 (#RGB -> #RRGGBB)
            color = "".join([c * 2 for c in color])

        if len(color) != 6:
            return f"#{color}"

        # RGBに分割
        r = int(color[0:2], 16)
        g = int(color[2:4], 16)
        b = int(color[4:6], 16)

        # 各成分を暗くする
        r = int(r * factor)
        g = int(g * factor)
        b = int(b * factor)

        # 16進数に戻す
        return f"#{r:02x}{g:02x}{b:02x}"
    except ValueError, TypeError:
        # エラーが発生した場合は元の色を返す
        return f"#{color}" if not color.startswith("#") else color
