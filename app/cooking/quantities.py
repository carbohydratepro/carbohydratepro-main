"""Scale quantities without modifying the saved recipe or guessing densities."""

import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal

from django.http import Http404, HttpRequest

from .models import CookingDish

NUMBER = r"([0-9]{1,6}(?:\.[0-9]{1,3}|/[0-9]{1,4})?)"
AMOUNT = re.compile(
    r"(.+?)\s+" + NUMBER + r"\s*(g|kg|mg|ml|mL|L|l|cc|個|本|枚|袋|玉|缶|束|丁|切れ|パック|合)"
)
SPOON = re.compile(r"(.+?)\s+(大さじ|小さじ)\s*" + NUMBER)
METRIC = {
    "kg": ("g", Decimal(1000)),
    "mg": ("g", Decimal("0.001")),
    "l": ("ml", Decimal(1000)),
    "cc": ("ml", Decimal(1)),
}


def servings(request: HttpRequest) -> int | None:
    """人数を換算に使える値に整える。"""
    value = request.GET.get("people", "")
    if not value:
        return None
    if not re.fullmatch("[1-9][0-9]?", value):
        raise Http404
    return int(value)


def ingredient(
    raw: str, people: int | None = None, base: int | None = None
) -> tuple[str, str, Decimal]:
    """材料名と数量の境界を読み取る。"""
    line = " ".join(unicodedata.normalize("NFKC", raw).replace("\u2044", "/").split())
    m = AMOUNT.fullmatch(line)
    if m:
        name, number, unit = m.groups()
    elif s := SPOON.fullmatch(line):
        name, unit, number = s.groups()
    else:
        return line, "", Decimal(1)
    # Do not turn ranges, negative values, or mixed numbers into unrelated standalone amounts.
    if re.search(r"(?:[0-9]\s*$|[-~\u301c～\u2013\u2014/]\s*$)", name):
        return line, "", Decimal(1)
    whole, _, denominator = number.partition("/")
    if denominator and not int(denominator):
        return line, "", Decimal(1)
    unit, multiplier = METRIC.get(unit.lower(), (unit.lower(), Decimal(1)))
    quantity = Decimal(whole) * multiplier / Decimal(denominator or 1)
    if people and base:
        quantity = quantity * people / base
    return name, unit, quantity


def display(name: str, unit: str, amount: Decimal) -> str:
    """換算した数量を表示用に整える。"""
    if not unit:
        return name
    if unit == "g" and 0 < amount < 1:
        amount, unit = amount * 1000, "mg"
    if unit in ("g", "ml") and amount >= 1000 and amount == amount.to_integral_value():
        amount, unit = amount / 1000, ("kg" if unit == "g" else "L")
    rounded = amount.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    qty = format((rounded if rounded else amount).normalize(), "f")
    return name + " " + (unit + qty if unit in ("大さじ", "小さじ") else qty + unit)


def scaled_lines(dish: CookingDish, people: int | None) -> list[str]:
    """指定人数に応じて材料ごとの分量を計算する。"""
    result: list[str] = []
    for raw in dish.ingredients.splitlines():
        if not people or not dish.servings or len(raw) > 200:
            result.append(raw)
            continue
        values = ingredient(raw, people, dish.servings)
        result.append(display(*values) if values[1] else raw)
    return result
