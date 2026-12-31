"""Scale quantities without modifying the saved recipe or guessing densities."""
from decimal import Decimal, ROUND_HALF_UP
import re
import unicodedata

from django.http import Http404, HttpRequest

NUMBER = r'([0-9]{1,6}(?:\.[0-9]{1,3}|/[0-9]{1,4})?)'
AMOUNT = re.compile(r'(.+?)\s+' + NUMBER + r'\s*(g|kg|mg|ml|mL|L|l|cc|個|本|枚|袋|玉|缶|束|丁|切れ|パック|合)')
SPOON = re.compile(r'(.+?)\s+(大さじ|小さじ)\s*' + NUMBER)
METRIC = {'kg': ('g', Decimal(1000)), 'mg': ('g', Decimal('0.001')),
          'l': ('ml', Decimal(1000)), 'cc': ('ml', Decimal(1))}


def servings(request: HttpRequest) -> int | None:
    value = request.GET.get('people', '')
    if not value:
        return None
    if not re.fullmatch('[1-9][0-9]?', value):
        raise Http404
    return int(value)


def ingredient(raw: str, people: int | None = None, base: int | None = None) -> tuple[str, str, Decimal]:
    line = ' '.join(unicodedata.normalize('NFKC', raw).replace('⁄', '/').split())
    m = AMOUNT.fullmatch(line)
    if m:
        name, number, unit = m.groups()
    elif (s := SPOON.fullmatch(line)):
        name, unit, number = s.groups()
    else:
        return line, '', Decimal(1)
    # Do not turn ranges, negative values, or mixed numbers into unrelated standalone amounts.
    if re.search(r'(?:[0-9]\s*$|[-~〜～–—/]\s*$)', name):
        return line, '', Decimal(1)
    whole, _, denominator = number.partition('/')
    if denominator and not int(denominator):
        return line, '', Decimal(1)
    unit, multiplier = METRIC.get(unit.lower(), (unit.lower(), Decimal(1)))
    quantity = Decimal(whole) * multiplier / Decimal(denominator or 1)
    if people and base:
        quantity = quantity * people / base
    return name, unit, quantity


def display(name: str, unit: str, amount: Decimal) -> str:
    if not unit:
        return name
    if unit == 'g' and 0 < amount < 1:
        amount, unit = amount * 1000, 'mg'
    if unit in ('g', 'ml') and amount >= 1000 and amount == amount.to_integral_value():
        amount, unit = amount / 1000, ('kg' if unit == 'g' else 'L')
    rounded = amount.quantize(Decimal('0.001'), rounding=ROUND_HALF_UP)
    qty = format((rounded if rounded else amount).normalize(), 'f')
    return name + ' ' + (unit + qty if unit in ('大さじ', '小さじ') else qty + unit)


def scaled_lines(dish, people: int | None) -> list[str]:
    result = []
    for raw in dish.ingredients.splitlines():
        if not people or not dish.servings or len(raw) > 200:
            result.append(raw)
            continue
        values = ingredient(raw, people, dish.servings)
        result.append(display(*values) if values[1] else raw)
    return result
