"""生活管理機能の連携と利用者の分離。"""

from datetime import date, datetime
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.db.models.deletion import RestrictedError
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.timezone import get_current_timezone

from app.cooking.quantities import scaled_lines
from app.deletion import RestoreError, archive_and_delete, restore_deleted_item
from app.expenses.models import Budget, Category, PaymentMethod, RecurringPayment, Transaction
from app.habit.models import Habit, HabitRecord
from app.life.delivery import session_scope
from app.life.overview import OverallBudget, forecast
from app.life.preferences import CARDS, DEFAULT_TABS, settings_for
from app.life.reports import comparisons, midnight
from app.models import (
    CookingDish,
    CookingHistory,
    DeletedItem,
    DeliveryReceipt,
    HomePreference,
    JournalEntry,
    MealPlan,
    PurchaseLink,
    QuickTemplate,
)
from app.shopping.models import ShoppingItem
from app.task.models import Task, TempTaskItem
from tests.factories import UserFactory
from tests.responses import ClientResponse, LifeResult


class LifeTest(TestCase):
    """生活管理機能間のデータ連携を検証する。"""

    def setUp(self) -> None:
        self.user, self.other = UserFactory(), UserFactory()
        self.client.force_login(self.user)
        self.url = reverse("life_action")

    def test_invalid_saved_search_expires_without_reusing_other_filters(self) -> None:
        """破損した保存条件は検索を再実行せず失効させる。"""
        saved = {"user": self.user.pk, "token": "resume", "until": 4102444800}
        for value in (list[str](), {**saved, "params": {"q": 3}}, {**saved, "until": "bad"}):
            session = self.client.session
            session["life_search"] = value
            session.save()
            response = self.post("search", restore="resume")
            self.assertEqual(response.json(), {"expired": True})

    def test_corrupt_preference_items_cannot_break_navigation(self) -> None:
        """古い表示設定に未知の項目や配列があっても定義済みの項目だけを表示する。"""
        HomePreference.objects.create(
            user=self.user,
            navigation=["memo_list", [], "task_list"],
            sidebar=[{}, "memo_list"],
            summary=["next", "legacy", []],
            cards=[["money"], "memos", 2],
        )
        request = RequestFactory().get("/")
        request.user = self.user
        prefs = settings_for(request)
        self.assertEqual([tab[0] for tab in prefs["tabs"]], DEFAULT_TABS)
        self.assertEqual(prefs["summary"], ["next"])
        self.assertEqual(prefs["cards"], ["memos"])
        self.assertEqual(prefs["sidebar_keys"], ["memo_list"])
        with self.assertNumQueries(0):
            self.assertIs(prefs, settings_for(request))

    def post(self, op: str, **fields: object) -> ClientResponse[LifeResult]:
        """ログイン中の利用者として操作を送る。"""
        return self.client.post(self.url, {"op": op, "owner": self.user.pk, **fields})

    def test_guard(self) -> None:
        """ログインと所有者の境界を検証する。"""
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(self.post("search", q="abc", owner=self.other.pk).status_code, 409)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        self.assertEqual(csrf.post(self.url, {"op": "search"}).status_code, 403)
        self.client.logout()
        self.assertEqual(self.post("search", q="abc").status_code, 302)

    def test_create_search_and_isolation(self) -> None:
        """登録内容を本人だけが検索できる。"""
        for kind in ["todo", "task", "memo", "shopping"]:
            self.assertEqual(self.post("create", title="検証用", kind=kind).status_code, 200)
        ShoppingItem.objects.create(user=self.other, title="検証用秘密", frequency="one_time")
        result = self.post("search", q="検証用")
        self.assertIn("no-store", result["Cache-Control"])
        self.assertEqual(len(result.json()["results"]), 4)
        self.assertNotIn("秘密", str(result.json()))
        self.assertEqual(self.post("create", kind="shopping", title=" ").status_code, 400)

    def test_finance_owner(self) -> None:
        """家計簿の登録先の所有者を確認する。"""
        pay = PaymentMethod.objects.create(user=self.user, name="現金")
        cat = Category.objects.create(user=self.other, name="食事")
        values = {
            "kind": "expense",
            "title": "昼",
            "category": cat.pk,
            "payment": pay.pk,
            "amount": 500,
        }
        self.assertEqual(self.post("create", **values).status_code, 400)
        self.assertFalse(Transaction.objects.filter(user=self.user).exists())
        values["category"] = Category.objects.create(user=self.user, name="食事").pk
        self.assertEqual(self.post("create", **values).status_code, 200)

    def test_mark_and_restore(self) -> None:
        """状態変更を元に戻せる。"""
        for who in [self.other, self.user]:
            items = {
                "habit": Habit.objects.create(user=who, title="散歩"),
                "task": Task.objects.create(user=who, title="会議", start_date=timezone.now()),
                "shopping": ShoppingItem.objects.create(user=who, title="卵", frequency="one_time"),
            }
            for kind, obj in items.items():
                mark = {"kind": kind, "day": timezone.localdate().isoformat(), "id": obj.pk}
                self.assertEqual(
                    self.post("mark", **mark, done=1).status_code, 200 if who == self.user else 404
                )
                if who == self.user:
                    self.post("mark", **mark, done=1)
                    self.post("mark", **mark, done=0)
            self.assertFalse(HabitRecord.objects.filter(habit=items["habit"]).exists())
            self.assertFalse(ShoppingItem.objects.get(pk=items["shopping"].pk).is_checked)
            self.assertEqual(Task.objects.get(pk=items["task"].pk).status, "not_started")

    def test_receipt_rejects_duplicate_and_other_account(self) -> None:
        """購入の重複と別アカウントへの保存を拒否する。"""
        item = ShoppingItem.objects.create(
            user=self.user, title="卵", is_checked=True, frequency="one_time"
        )
        alien = ShoppingItem.objects.create(
            user=self.other, title="豆", is_checked=True, frequency="one_time"
        )
        url = reverse("life_link", args=["receipt"])
        data = {
            "owner": self.user.pk,
            "items": [item.pk, alien.pk],
            "total": 120,
            "purpose": "食品",
            "category": Category.objects.create(user=self.user, name="食").pk,
            "payment": PaymentMethod.objects.create(user=self.user, name="財布").pk,
        }
        self.client.post(url, data)
        self.assertFalse(Transaction.objects.filter(user=self.user).exists())
        data["items"] = [item.pk]
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.client.post(url, data)
        self.assertEqual(Transaction.objects.get(user=self.user).amount, 120)

    def test_ingredient_and_schedule(self) -> None:
        """材料の転記と予定への変換を確認する。"""

        dish = CookingDish.objects.create(user=self.user, title="丼", ingredients="卵\n米")
        url = reverse("life_from", args=["ingredients", dish.pk])
        for _ in range(2):
            self.client.post(url, {"owner": self.user.pk, "lines": ["卵"]})
        self.assertEqual(ShoppingItem.objects.filter(user=self.user).count(), 1)
        todo = TempTaskItem.objects.create(user=self.user, title="外出")
        plan = reverse("life_link", args=["schedule"])
        for _ in range(2):
            self.client.post(plan, {"owner": self.user.pk, "todo": todo.pk, "day": "2027-01-01"})
        self.assertEqual(Task.objects.filter(user=self.user, title="外出").count(), 1)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_home_customization_is_account_bound(self) -> None:
        """ホームの配置を利用者ごとに保持する。"""

        url = reverse("life_appearance")
        data = {
            "owner": self.user.pk,
            "theme": "dark",
            "order": list(reversed(CARDS)),
            "show": ["tasks", "memos"],
        }
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(HomePreference.objects.get(user=self.user).cards, ["memos", "tasks"])
        home = self.client.get(reverse("dashboard"))
        self.assertContains(home, 'data-life-theme="dark"')
        self.assertNotContains(home, "dashboard-totals")
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(url, data).status_code, 409)
        self.assertContains(self.client.get(reverse("dashboard")), "dashboard-totals")
        self.client.post(url, {**data, "owner": self.other.pk, "theme": "bad"})
        self.assertFalse(HomePreference.objects.filter(user=self.other).exists())

    def test_retry_is_session_bound_and_idempotent(self) -> None:
        """同一セッションの再送で登録を重複させない。"""

        request = self.client.get(reverse("dashboard")).wsgi_request
        args = {
            "kind": "shopping",
            "title": "大根",
            "submission": str(uuid4()),
            "binding": session_scope(request, "binding"),
        }
        self.assertEqual(self.post("create", **{**args, "binding": "wrong"}).status_code, 409)
        self.assertEqual(self.post("create", **{**args, "title": ""}).status_code, 400)
        self.assertFalse(DeliveryReceipt.objects.filter(user=self.user).exists())
        self.assertEqual(self.post("create", **args).status_code, 200)
        self.assertTrue(self.post("create", **args).json()["replayed"])
        self.assertEqual(ShoppingItem.objects.filter(user=self.user).count(), 1)
        self.client.logout()
        self.client.force_login(self.user)
        self.assertEqual(self.post("create", **args).status_code, 409)

    def test_journal_is_private_and_rejects_stale_edits(self) -> None:
        """日記を非公開に保ち古い版の更新を拒否する。"""

        day = timezone.localdate()
        url = reverse("life_journal")
        data = {
            "day": day.isoformat(),
            "note": "今日のテスト",
            "revision": "0",
            "owner": self.user.pk,
        }
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(self.client.post(url, {**data, "note": "古いタブ"}).status_code, 409)
        self.assertEqual(JournalEntry.objects.get(user=self.user).note, data["note"])
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(url), data["note"])
        self.assertEqual(self.client.post(url, data).status_code, 404)
        self.assertEqual(self.client.get(url + "?day=bad").status_code, 404)

    def test_meals_only_link_owned_dishes(self) -> None:
        """献立には本人の料理だけを指定できる。"""

        dishes = [CookingDish.objects.create(user=u, title="丼") for u in (self.other, self.user)]
        url = reverse("life_meals")
        for index, dish in enumerate(dishes):
            values = {
                "day": timezone.localdate().isoformat(),
                "dish": dish.pk,
                "slot": "evening",
                "owner": self.user.pk,
            }
            self.client.post(url, values)
            self.assertEqual(MealPlan.objects.filter(user=self.user).count(), index)
        self.assertContains(self.client.get(url), "丼")
        meal = MealPlan.objects.get(user=self.user)
        self.client.force_login(self.other)
        self.client.post(url, {"owner": self.other.pk, "remove": meal.pk})
        self.assertTrue(MealPlan.objects.filter(pk=meal.pk).exists())

    def test_forecast_month_end_excludes_executed_and_unrelated_income(self) -> None:
        """月末の予測から実行済み分と無関係の収入を除外する。"""

        args = {
            "user": self.user,
            "purpose": "固定費",
            "amount": 500,
            "frequency": "monthly",
            "days_of_month": [30, 31],
            "category": Category.objects.create(user=self.user, name="食"),
            "payment_method": PaymentMethod.objects.create(user=self.user, name="財布"),
        }
        pay = RecurringPayment.objects.create(**args)
        day = date(2028, 2, 29)
        overall: OverallBudget = {"has_budget": True, "remaining": Decimal("1000")}
        result = forecast(self.user, day, overall)
        self.assertEqual((result["outgoing"], result["balance"], result["daily"]), (500, -500, 500))
        stamp = datetime(2028, 2, 29, 12, tzinfo=get_current_timezone())
        Transaction.objects.create(
            user=self.user,
            date=stamp,
            amount=500,
            purpose="固定費",
            payment_method=pay.payment_method,
            category=pay.category,
            transaction_type="expense",
            major_category="fixed",
        )
        self.assertEqual(forecast(self.user, day, overall)["duplicates"], [(day, "固定費", 500)])
        pay.last_executed = day
        pay.save()
        self.assertEqual(forecast(self.user, day, overall)["outgoing"], 0)
        self.assertEqual(forecast(self.other, day, overall)["balance"], 0)

    def test_archived_meals_and_receipts_keep_links(self) -> None:
        """復元した献立と購入履歴の関連付けを保つ。"""

        dish = CookingDish.objects.create(user=self.user, title="カレー")
        day = timezone.localdate()
        meal = MealPlan.objects.create(user=self.user, day=day, slot="noon", dish=dish)
        archived = archive_and_delete(dish, self.user)
        with self.assertRaises(RestoreError):
            restore_deleted_item(archived, self.other)
        restore_deleted_item(archived, self.user)
        self.assertTrue(MealPlan.objects.filter(pk=meal.pk, day=day, dish_id=meal.dish_id).exists())
        row = archive_and_delete(MealPlan.objects.get(pk=meal.pk), self.user)
        MealPlan.objects.create(user=self.user, day=day, slot="noon", dish_id=meal.dish_id)
        with self.assertRaises(RestoreError):
            restore_deleted_item(row, self.user)
        self.assertContains(self.client.get(reverse("trash") + "?kind=meal"), "カレー")
        item = ShoppingItem.objects.create(user=self.user, title="米")
        expense = Transaction.objects.create(
            user=self.user,
            amount=100,
            purpose="米",
            date=timezone.now(),
            category=Category.objects.create(user=self.user, name="食事"),
            payment_method=PaymentMethod.objects.create(user=self.user, name="財布"),
            transaction_type="expense",
            major_category="variable",
        )
        PurchaseLink.objects.create(item=item, receipt=expense)
        for obj in [expense, item]:
            restore_deleted_item(archive_and_delete(obj, self.user), self.user)
            self.assertEqual(
                PurchaseLink.objects.filter(item__user=self.user, receipt__user=self.user).count(),
                1,
            )

    def test_search_targets_page_and_day_for_owner(self) -> None:
        """横断検索で本人の該当ページと日付を開ける。"""

        day = timezone.localdate()
        JournalEntry.objects.create(user=self.other, day=day, note="固有の振り返り")
        self.assertFalse(self.post("search", q="固有の振り返り").json()["results"])
        JournalEntry.objects.create(user=self.user, day=day, note="固有の振り返り")
        dish = CookingDish.objects.create(user=self.user, title="固有の料理")
        MealPlan.objects.create(user=self.user, dish=dish, day=day, slot="evening")
        self.assertEqual(len(self.post("search", q="固有の").json()["results"]), 3)
        stamp = timezone.now()
        cat = Category.objects.create(user=self.user, name="食事")
        pay = PaymentMethod.objects.create(user=self.user, name="財布")
        for i in range(22):
            Transaction.objects.create(
                user=self.user,
                date=stamp,
                purpose=f"記録{i}",
                amount=100,
                category=cat,
                payment_method=pay,
                major_category="variable",
                transaction_type="expense",
            )
        link = self.post("search", q="記録0").json()["results"][0]["url"]
        self.assertIn("#hit-bill-", link)
        result = self.client.get(link.split("#")[0])
        self.assertContains(result, "記録0")
        self.assertEqual(result.context["transactions_page"].number, 2)

    def test_week_preview_and_checked_items_are_scoped_and_stale_safe(self) -> None:
        """週の予定と購入済み項目を所有者と版で保護する。"""

        day = timezone.localdate()
        dish = CookingDish.objects.create(
            user=self.user, title="朝ごはん", ingredients="米 0.5合\n卵 1個\n米 20g\n塩 少々"
        )
        for slot in ("morning", "noon"):
            MealPlan.objects.create(user=self.user, day=day, slot=slot, dish=dish)
        other = CookingDish.objects.create(user=self.other, title="他人", ingredients="秘密")
        MealPlan.objects.create(user=self.other, day=day, slot="evening", dish=other)
        ShoppingItem.objects.create(user=self.user, title="卵 2個", frequency="one_time")
        url = reverse("life_weekly_list")
        response = self.client.get(url)
        self.assertNotContains(response, "秘密")
        self.assertNotContains(response, "卵 2個")
        self.assertContains(response, "米 1合")
        self.assertContains(response, "米 40g")
        self.assertContains(response, "単位の違い")
        args = {
            "owner": self.user.pk,
            "version": response.context["version"],
            "items": ["0", "0", "1"],
        }
        self.assertEqual(self.client.post(url, {**args, "owner": self.other.pk}).status_code, 409)
        self.assertEqual(self.client.post(url, {**args, "items": ["999"]}).status_code, 409)
        self.assertRedirects(self.client.post(url, args), reverse("shopping_list"))
        self.assertEqual(self.client.post(url, args).status_code, 409)
        self.assertEqual(ShoppingItem.objects.filter(user=self.user).count(), 3)
        self.assertFalse(ShoppingItem.objects.filter(user=self.other).exists())
        ShoppingItem.objects.create(
            user=self.user, title="パン", frequency="one_time", is_checked=True, price=120
        )
        self.assertContains(
            self.client.get(reverse("life_link", args=["receipt"])), 'data-yen="120.00"'
        )

    def test_report_scope_period_boundaries_and_login(self) -> None:
        """集計期間の境界と閲覧権限を確認する。"""

        url = reverse("life_report")

        d = date(2028, 2, 29)
        CookingHistory.objects.create(
            dish=CookingDish.objects.create(user=self.user, title="ごはん"), cooked_on=d, count=2
        )
        moment = datetime(2028, 2, 29, 23, 59, tzinfo=get_current_timezone())
        cat = Category.objects.create(user=self.user, name="書籍")
        payment = PaymentMethod.objects.create(user=self.user, name="手元")
        for month, kind, amount in ((2, "income", 1000), (2, "expense", 250), (3, "expense", 200)):
            Transaction.objects.create(
                user=self.user,
                amount=amount,
                transaction_type=kind,
                category=cat,
                purpose="書店",
                payment_method=payment,
                date=moment.replace(month=month),
                major_category="variable",
            )
        Task.objects.create(user=self.user, start_date=moment, title="読書", status="completed")
        for user, title in ((self.user, "ストレッチ"), (self.other, "非表示の習慣")):
            JournalEntry.objects.create(user=user, day=d, note="日記本文の秘密")
            HabitRecord.objects.create(habit=Habit.objects.create(user=user, title=title), date=d)
        month = self.client.get(url, {"day": d.isoformat()})
        self.assertEqual(month.status_code, 200)
        self.assertIn("no-store", month["Cache-Control"])
        self.assertNotContains(month, "非表示の習慣")
        self.assertNotContains(month, "日記本文の秘密")
        self.assertContains(month, "ストレッチ")
        self.assertEqual(len(month.context["rows"]), 29)
        self.assertEqual(month.context["summary"]["cooked"], 2)
        latest = month.context["rows"][-1]
        self.assertEqual(
            (latest["balance"], latest["done"], latest["habits"], latest["notes"]), (750, 1, 1, 1)
        )
        year = self.client.get(url, {"mode": "year", "day": d.isoformat()})
        self.assertEqual(year.context["summary"]["balance"], 550)
        self.assertEqual(len(year.context["rows"]), 12)
        self.assertEqual(self.client.get(url, {"day": "invalid"}).status_code, 404)
        self.assertEqual(self.client.get(url, {"mode": "all"}).status_code, 404)
        self.assertEqual(self.client.post(url).status_code, 405)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(self.client.get(reverse("life_weekly_list")).status_code, 302)

    def test_resume_never_caches_or_exposes_another_account(self) -> None:
        """再開画面に他人の内容やキャッシュを残さない。"""
        url = reverse("life_reconnect")
        self.assertEqual(self.client.get(url).status_code, 403)
        headers = {"X-Life-Resume": "1"}
        self.assertEqual(
            self.client.get(url, HTTP_SEC_FETCH_SITE="cross-site", headers=headers).status_code, 403
        )
        Category.objects.create(user=self.other, name="他人の分類")
        result = self.client.get(url, headers=headers)
        self.assertIn("no-store", result["Cache-Control"])
        self.assertEqual(result.json()["owner"], str(self.user.pk))
        self.assertNotIn("他人の分類", str(result.json()))
        self.assertNotContains(self.client.get("/offline/"), self.user.username)
        self.client.logout()
        self.assertEqual(self.client.get(url, headers=headers).status_code, 302)

    def test_calendar_is_validated_and_renders_month_boundaries(self) -> None:
        """月をまたぐ日付の検証と表示を確認する。"""
        url = reverse("task_list")
        for day in ("2024-00", "bad", "9999-12"):
            self.assertEqual(self.client.get(url, {"target_date": day}).status_code, 404)
        result = self.client.get(url, {"target_date": "2028-02"})
        self.assertContains(result, "2028年02月")
        self.assertContains(result, "data-month-shift")
        self.assertContains(result, "data-date-apply")

    def test_scale_meals_and_transfer(self) -> None:
        """人数に合わせた材料を転記する。"""

        day = timezone.localdate()
        ingredients = "肉 0.5kg\n肉 250g\n水 1L\n水 500ml\n卵 1/2個\n塩 少々\n酒 大さじ1/2\n粉 1/0g"
        dish = CookingDish.objects.create(
            user=self.user, title="鍋", ingredients=ingredients, servings=2
        )
        MealPlan.objects.create(user=self.user, day=day, slot="noon", dish=dish)
        foreign = CookingDish.objects.create(
            user=self.other, title="別の料理", ingredients="水 5L", servings=2
        )
        MealPlan.objects.create(user=self.other, day=day, slot="noon", dish=foreign)
        url = reverse("life_weekly_list")
        page = self.client.get(url, {"people": "4"})
        for name in ("肉 1.5kg", "水 3L", "卵 1個", "塩 少々", "酒 大さじ1", "粉 1/0g"):
            self.assertContains(page, name)
        for invalid in ("0", "-1", "100", "1e9"):
            self.assertEqual(self.client.get(url, {"people": invalid}).status_code, 404)
        self.assertContains(
            self.client.get(reverse("life_from", args=["ingredients", dish.pk]), {"people": 4}),
            "肉 1kg",
        )
        self.assertEqual(
            self.client.get(
                reverse("life_from", args=["ingredients", foreign.pk]), {"people": 4}
            ).status_code,
            404,
        )
        dish.refresh_from_db()
        self.assertEqual(dish.ingredients, ingredients)
        dish.servings = None
        self.assertEqual(scaled_lines(dish, 3), ingredients.splitlines())

    def test_spend_comparisons_stop_at_matching_day_and_isolate(self) -> None:
        """同じ日までの支出を本人の履歴で比較する。"""

        for user in (self.user, self.other):
            cat = Category.objects.create(user=user, name="食事")
            pay = PaymentMethod.objects.create(user=user, name="財布")
            for day, amount, kind in [
                ("2024-03-01", 300, "expense"),
                ("2024-03-31", 50, "expense"),
                ("2024-02-29", 200, "expense"),
                ("2023-03-01", 50, "income"),
            ]:
                Transaction.objects.create(
                    user=user,
                    date=midnight(date.fromisoformat(day)),
                    amount=amount,
                    category=cat,
                    payment_method=pay,
                    purpose="食事",
                    transaction_type=kind,
                    major_category="variable",
                )
        with patch("app.life.reports.timezone.localdate", return_value=date(2024, 3, 30)):
            monthly, yearly = comparisons(self.user, date(2024, 3, 1), date(2024, 4, 1), False)
            self.assertEqual(monthly["last"], date(2024, 2, 29))
            self.assertEqual(
                (monthly["rate"], monthly["delta"], monthly["changes"]), (50, 100, [("食事", 100)])
            )
            self.assertEqual((yearly["rate"], yearly["balance"]), (None, -350))
            (annual,) = comparisons(self.user, date(2024, 1, 1), date(2025, 1, 1), True)
            self.assertEqual((annual["delta"], annual["income"]), (500, -50))
            self.assertFalse(comparisons(self.user, date(2024, 4, 1), date(2024, 5, 1), False))
        report = self.client.get(reverse("life_report"), {"day": "2024-03-01"})
        self.assertContains(report, "前年同月比")
        self.assertContains(report, "+75.0%")

    def test_templates_are_private_limited_and_reusable_without_dates(self) -> None:
        """登録用の定型文を日付に依存せず本人だけが再利用できる。"""

        own = self.post(
            "template_save",
            kind="task",
            title="定例",
            start="09:30",
            day="2024-03-03",
            content="private",
            submission="example",
            unused="other",
        )
        self.assertEqual(own.status_code, 200)
        (item,) = own.json()["templates"]
        self.assertIn("no-store", own["Cache-Control"])
        self.assertEqual(item["values"], {"kind": "task", "title": "定例", "start": "09:30"})
        self.assertEqual(self.post("template_save", kind="task", title="定例").status_code, 409)
        self.assertFalse(Task.objects.filter(user=self.user).exists())
        self.assertEqual(self.post("templates", owner=self.other.pk).status_code, 409)
        self.client.force_login(self.other)
        self.assertEqual(self.post("templates", owner=self.other.pk).json(), {"templates": []})
        self.assertEqual(
            self.post("template_delete", id=item["id"], owner=self.other.pk).status_code, 404
        )
        self.client.force_login(self.user)
        for i in range(7):
            self.assertEqual(
                self.post(
                    "template_save", kind="memo", title=f"標準{i}", content="内容"
                ).status_code,
                200,
            )
        self.assertEqual(self.post("template_save", kind="shopping", title="水").status_code, 400)
        self.assertEqual(self.post("template_delete", id="-123").status_code, 404)
        self.assertEqual(self.post("template_delete", id=item["id"]).status_code, 200)
        self.assertEqual(QuickTemplate.objects.filter(user=self.user).count(), 7)

    def test_template_finance_checks_ownership_on_save_and_use(self) -> None:
        """家計簿の定型設定の保存時と利用時に所有者を検証する。"""
        pay = PaymentMethod.objects.create(user=self.user, name="財布")
        cat = Category.objects.create(user=self.other, name="食事")
        values = {
            "kind": "expense",
            "title": "昼",
            "category": cat.pk,
            "payment": pay.pk,
            "amount": 300,
        }
        self.assertEqual(self.post("template_save", **values).status_code, 400)
        values["category"] = Category.objects.create(user=self.user, name="食事").pk
        entry = self.post("template_save", **values).json()["templates"][0]["values"]
        self.assertEqual(entry["amount"], "300")
        self.assertEqual(self.post("template_save", **{**values, "amount": -1}).status_code, 400)
        pay.delete()
        self.assertEqual(self.post("create", **entry).status_code, 400)
        self.assertFalse(Transaction.objects.filter(user=self.user).exists())

    def test_navigation_ownership_allowlist_and_reset(self) -> None:
        """ナビの許可項目と初期化を本人単位で検証する。"""

        url = reverse("life_appearance")
        config = {"order": list(CARDS), "show": ["money"], "theme": "auto", "owner": self.user.pk}
        choices = ["memo_list", "life_meals", "task_list"]
        for bad in (
            ["memo_list"] * 3,
            ["memo_list"],
            ["contact", "logout", "task_list"],
            ["https://example.invalid"] * 3,
        ):
            self.assertContains(self.client.post(url, dict(config, navigation=bad)), "異なる画面")
        self.assertFalse(HomePreference.objects.filter(user=self.user).exists())
        self.assertEqual(
            self.client.post(
                url, dict(config, navigation=choices, owner=self.other.pk)
            ).status_code,
            409,
        )
        self.assertEqual(self.client.post(url, dict(config, navigation=choices)).status_code, 302)
        self.assertEqual(HomePreference.objects.get(user=self.user).navigation, choices)
        self.assertFalse(HomePreference.objects.filter(user=self.other).exists())
        self.post("template_save", kind="todo", title="確認")
        self.assertEqual(self.client.post(url, dict(config, reset="1")).status_code, 302)
        self.assertFalse(HomePreference.objects.filter(user=self.user).exists())
        self.assertEqual(len(self.post("templates").json()["templates"]), 1)

    def test_retire_and_transfer(self) -> None:
        """利用を終える項目を移し替える。"""

        cat = Category.objects.create(user=self.user, name="旧")
        pay = PaymentMethod.objects.create(user=self.user, name="現金")
        vals = {
            "user": self.user,
            "purpose": "弁当",
            "transaction_type": "expense",
            "amount": 100,
            "major_category": "variable",
            "category": cat,
            "payment_method": pay,
        }
        bill = Transaction.objects.create(**vals, date=timezone.now())
        scheduled = RecurringPayment.objects.create(**vals, frequency="monthly", days_of_month=[1])
        budget = Budget.objects.create(user=self.user, category=cat, amount=200)
        url = reverse("expenses_settings")
        self.assertContains(self.client.get(url), "取引 1件")
        for key, obj in [("purpose", cat), ("payment", pay)]:
            with self.assertRaises(RestrictedError):
                obj.delete()
            self.client.post(url, {key + "_id": obj.pk, "delete_" + key: "true"})
            obj.refresh_from_db()
            self.assertTrue(obj.hidden)
        self.assertFalse(self.post("options").json()["categories"])
        self.assertFalse(DeletedItem.objects.filter(user=self.user).exists())
        foreign = Category.objects.create(user=self.other, name="別人")
        new = Category.objects.create(user=self.user, name="新")
        data = {
            "purpose_id": cat.pk,
            "delete_purpose": "true",
            "retire": "transfer",
            "confirmed": "1",
            "counts": "1,1,1,0",
        }
        self.assertEqual(self.client.post(url, dict(data, destination=foreign.pk)).status_code, 404)
        self.client.post(url, dict(data, destination=new.pk, counts="1,0,0,0"))
        self.assertTrue(Transaction.objects.filter(pk=bill.pk, category=cat).exists())
        self.client.post(url, dict(data, destination=new.pk))
        for row in [bill, scheduled, budget]:
            row.refresh_from_db()
            self.assertEqual(row.category_id, new.pk)

    def test_last_fraction_of_year(self) -> None:
        """年末の最後の一秒未満も集計対象にする。"""
        pay = PaymentMethod.objects.create(user=self.user, name="現金")
        cat = Category.objects.create(user=self.user, name="食費")
        for stamp in [
            datetime(2026, 12, 31, 23, 59, 59, 999999, tzinfo=get_current_timezone()),
            datetime(2027, 1, 1, tzinfo=get_current_timezone()),
        ]:
            Transaction.objects.create(
                user=self.user,
                category=cat,
                payment_method=pay,
                amount=600,
                purpose="夜食",
                transaction_type="expense",
                major_category="variable",
                date=stamp,
            )
        for mode, target in [("year", "2026"), ("year", "2027"), ("month", "2026-12")]:
            resp = self.client.get(
                reverse("expense_list"), {"view_mode": mode, "target_date": target}
            )
            self.assertEqual(resp.context["total_expense"], 600)
