"""選んだ日を含む年・月・週の目標をまとめて扱う。"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta
from django import forms
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q, QuerySet
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods

from app.models import Goal
from app.panels import private_data
from auth_app.models import CustomUser
from project.request_types import signed_in_user

from .overview import lock_owner, selected_day, target

LIMIT = 50


class GoalForm(forms.Form):
    """項目名は空白だけの入力を認めず、メモは任意とする。"""

    title = forms.CharField(max_length=100)
    note = forms.CharField(max_length=500, required=False)


@dataclass
class Period:
    """同じ日を基準にした一つの期間と、その目標一覧。"""

    key: str
    label: str
    start: date
    span: str
    step: relativedelta
    items: list[Goal] = field(default_factory=list[Goal])

    @property
    def completed(self) -> int:
        """達成済みの目標数。"""
        return sum(item.done for item in self.items)

    def adjacent(self, day: date, direction: int) -> date | None:
        """許容範囲内で前後の期間に移動する。"""
        other = day + self.step * direction
        return other if 1900 <= other.year <= 9998 else None


def _periods(day: date) -> dict[str, Period]:
    monday = day - timedelta(days=day.weekday())
    sunday = monday + timedelta(days=6)
    end = f"{sunday.month}/{sunday.day}"
    if monday.year != sunday.year:
        end = f"{sunday.year}年{end}"
    return {
        "year": Period(
            "year", "年間", day.replace(month=1, day=1), f"{day.year}年", relativedelta(years=1)
        ),
        "month": Period(
            "month",
            "月間",
            day.replace(day=1),
            f"{day.year}年{day.month}月",
            relativedelta(months=1),
        ),
        "week": Period(
            "week",
            "週間",
            monday,
            f"{monday.year}年{monday.month}/{monday.day} 〜 {end}",
            relativedelta(weeks=1),
        ),
    }


def _populate(user: CustomUser, periods: dict[str, Period]) -> None:
    selected = Q()
    for group in periods.values():
        selected |= Q(period=group.key, start=group.start)
    for item in Goal.objects.filter(selected, user=user).order_by("pk"):
        periods[item.period].items.append(item)


def _item(rows: QuerySet[Goal], request: HttpRequest) -> Goal:
    raw = request.POST.get("item", "")
    if not (raw.isascii() and raw.isdecimal() and 0 < len(raw) <= 19 and int(raw) < 2**63):
        raise Http404
    return get_object_or_404(rows, pk=int(raw))


def _save_text(rows: QuerySet[Goal], item: Goal, request: HttpRequest) -> str:
    form = GoalForm(request.POST)
    if not form.is_valid():
        return "目標は1〜100文字、メモは500文字以内で入力してください。"
    title = form.cleaned_data["title"]
    if rows.exclude(pk=item.pk).filter(title=title).exists():
        return "この期間には同じ名前の目標があります。"
    item.title = title
    item.note = form.cleaned_data["note"]
    if item.pk:
        item.revision += 1
    item.save()
    return ""


@transaction.atomic
def _update(request: HttpRequest, group: Period) -> str:
    lock_owner(request)
    user = signed_in_user(request)
    if request.POST.get("start") != group.start.isoformat():
        raise Http404
    rows = Goal.objects.filter(user=user, period=group.key, start=group.start)
    action = request.POST.get("action")
    if action == "create":
        if rows.count() >= LIMIT:
            return f"この期間に登録できる目標は{LIMIT}件までです。"
        return _save_text(rows, Goal(user=user, period=group.key, start=group.start), request)

    item = _item(rows, request)
    if str(item.revision) != request.POST.get("revision"):
        return "別の画面で更新されました。最新の内容を確認し、もう一度操作してください。"
    if action == "edit":
        return _save_text(rows, item, request)
    if action == "toggle":
        item.done = not item.done
        item.revision += 1
        item.save(update_fields=["done", "revision"])
    elif action == "delete" and request.POST.get("confirm") == "yes":
        item.delete()
    else:
        raise Http404
    return ""


def _show(
    request: HttpRequest, day: date, groups: dict[str, Period], problem: str = ""
) -> HttpResponse:
    demo = request.resolver_match is not None and request.resolver_match.url_name == "demo_goals"
    page = "demo_goals" if demo else "life_goals"
    cards = [(group, group.adjacent(day, -1), group.adjacent(day, 1)) for group in groups.values()]
    return render(
        request,
        "app/life/goals.html",
        {
            "day": day,
            "cards": cards,
            "today": timezone.localdate(),
            "is_demo": demo,
            "page_name": page,
            "problem": problem,
            "attempt": request.POST if problem else {},
            "post_url": target(page, day),
        },
        status=409 if problem else 200,
    )


@login_required
@private_data
@require_http_methods(["GET", "POST"])
def goals(request: HttpRequest) -> HttpResponse:
    """所有者と対象期間を照合し、成功後は選択日を保って再表示する。"""
    day = selected_day(request)
    groups = _periods(day)
    problem = ""
    if request.method == "POST":
        group = groups.get(request.POST.get("period", ""))
        if not group:
            raise Http404
        problem = _update(request, group)
        if not problem:
            return redirect(target("life_goals", day) + "#goal-" + group.key)
    _populate(signed_in_user(request), groups)
    return _show(request, day, groups, problem)


@require_GET
def demo_goals(request: HttpRequest) -> HttpResponse:
    """デモ用に架空の目標を表示。ログイン中も個人の記録を取得しない。"""
    day = selected_day(request)
    groups = _periods(day)
    samples = {
        "year": ["本を24冊読む", "初めての街を旅する"],
        "month": ["読書会に参加する", "本を2冊読む", "旅の予算を決める"],
        "week": ["図書館で本を借りる", "寝る前に15分読む", "行きたい場所を3つ選ぶ"],
    }
    for key, titles in samples.items():
        groups[key].items = [
            Goal(pk=index + 1, title=title, done=not index) for index, title in enumerate(titles)
        ]
    return _show(request, day, groups)
