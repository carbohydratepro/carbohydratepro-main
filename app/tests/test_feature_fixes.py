"""2026-07-26 機能修正の回帰テスト。"""

from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal

from django import forms
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from app.expenses import selectors as expense_selectors
from app.expenses.forms import RecurringPaymentForm, TransactionForm
from app.expenses.models import Category, PaymentMethod, Transaction
from app.task.forms import TaskForm
from app.task.models import TaskLabel
from app.templatetags.app_filters import money_size_class
from tests.factories import UserFactory


class ExpenseFeatureFixTest(TestCase):
    """家計簿の詳細絞り込み・表示順・グラフ改善を検証する。"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.client.force_login(self.user)
        self.food = Category.objects.create(user=self.user, name="食費", sort_order=0)
        self.transport = Category.objects.create(
            user=self.user,
            name="交通費",
            sort_order=1,
        )
        self.card = PaymentMethod.objects.create(
            user=self.user,
            name="クレジットカード",
            sort_order=0,
        )
        self.cash = PaymentMethod.objects.create(user=self.user, name="現金", sort_order=1)
        self.food_card = self._create_transaction("外食", self.food, self.card)
        self.transport_card = self._create_transaction("電車", self.transport, self.card)
        self._create_transaction("食材", self.food, self.cash)

    def _create_transaction(
        self,
        purpose: str,
        category: Category,
        payment_method: PaymentMethod,
    ) -> Transaction:
        return Transaction.objects.create(
            user=self.user,
            amount=Decimal("1000"),
            date=timezone.now(),
            transaction_type="expense",
            payment_method=payment_method,
            purpose=purpose,
            major_category="variable",
            category=category,
            purpose_description="",
        )

    def test_multiple_include_and_exclude_filters_are_combined(self) -> None:
        """同一種別はOR、異なる種別とNOTはANDで組み合わさる。"""
        start, end, _ = expense_selectors.get_date_range(timezone.localdate().strftime("%Y-%m"))
        result = expense_selectors.get_transactions(
            self.user,
            start,
            end,
            category_ids=[self.food.pk, self.transport.pk],
            excluded_payment_method_ids=[self.cash.pk],
        )

        self.assertEqual(
            list(result.order_by("pk")),
            [self.food_card, self.transport_card],
        )

    def test_expense_list_preserves_repeated_filter_conditions(self) -> None:
        """複数の絞り込み条件を一覧に維持する。"""
        response = self.client.get(
            reverse("expense_list"),
            {
                "target_date": timezone.localdate().strftime("%Y-%m"),
                "category": [self.food.pk, self.transport.pk],
                "exclude_payment_method": [self.cash.pk],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["filter_categories"], [self.food.pk, self.transport.pk])
        self.assertEqual(response.context["excluded_payment_methods"], [self.cash.pk])
        self.assertContains(response, "外食")
        self.assertContains(response, "電車")
        self.assertNotContains(response, "食材")

    def test_chart_filter_request_returns_only_filtered_transaction_list(self) -> None:
        """グラフから指定した条件に合う取引だけを返す。"""
        response = self.client.get(
            reverse("expense_list"),
            {
                "target_date": timezone.localdate().strftime("%Y-%m"),
                "category": self.food.pk,
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "app/expenses/_transaction_list.html")
        self.assertTemplateNotUsed(response, "app/expenses/list.html")
        self.assertContains(response, "外食")
        self.assertContains(response, "食材")
        self.assertNotContains(response, "電車")
        self.assertNotContains(response, "categoryPieChart")

    def test_summary_amounts_have_center_alignment_class(self) -> None:
        """合計額に中央揃えを適用する。"""
        response = self.client.get(reverse("expense_list"))

        self.assertContains(response, "summary-money-value", count=3)

    def test_required_choice_fields_do_not_show_blank_option(self) -> None:
        """必須欄に空の選択肢を残さない。"""
        transaction_form = TransactionForm(user=self.user)
        recurring_form = RecurringPaymentForm(user=self.user)

        for form in (transaction_form, recurring_form):
            for field_name in ("transaction_type", "major_category"):
                field = form.fields[field_name]
                if not isinstance(field, forms.ChoiceField):
                    self.fail(field_name)
                self.assertNotIn("", [option[0] for option in field.widget.choices])

    def test_chart_data_contains_filter_values_and_balance_label(self) -> None:
        """グラフに検索値と残高の凡例を含める。"""
        transactions = Transaction.objects.filter(user=self.user)
        category_data = json.loads(expense_selectors.build_category_chart_data(transactions))
        major_data = json.loads(expense_selectors.build_major_category_chart_data(transactions))
        _, balance_json = expense_selectors.build_daily_chart_data(
            transactions,
            [timezone.localdate().isoformat()],
        )

        self.assertIn(str(self.food.pk), category_data["filterValues"])
        self.assertEqual(major_data["filterValues"], ["variable"])
        self.assertEqual(json.loads(balance_json)["datasets"][0]["label"], "収支")

    def test_month_comparison_uses_previous_month_and_all_recorded_months(self) -> None:
        """前月と記録のある全月を比較に使う。"""
        start_date, end_date, _ = expense_selectors.get_date_range(
            timezone.localdate().strftime("%Y-%m")
        )
        previous_month = (start_date - timedelta(days=1)).replace(day=1)
        older_month = (previous_month - timedelta(days=1)).replace(day=1)

        amounts_by_month = [
            (start_date, Decimal("9000"), Decimal("0")),
            (previous_month, Decimal("12000"), Decimal("6000")),
            (older_month, Decimal("15000"), Decimal("9000")),
        ]
        for month_start, income, expense in amounts_by_month:
            if income:
                Transaction.objects.create(
                    user=self.user,
                    amount=income,
                    date=month_start + timedelta(days=5),
                    transaction_type="income",
                    payment_method=self.card,
                    purpose="比較用収入",
                    major_category="variable",
                    category=self.food,
                    purpose_description="",
                )
            if expense:
                Transaction.objects.create(
                    user=self.user,
                    amount=expense,
                    date=month_start + timedelta(days=6),
                    transaction_type="expense",
                    payment_method=self.card,
                    purpose="比較用支出",
                    major_category="variable",
                    category=self.food,
                    purpose_description="",
                )

        comparison_json, month_count = expense_selectors.build_month_comparison_chart_data(
            self.user,
            start_date,
            end_date,
        )
        comparison = json.loads(comparison_json)

        self.assertEqual(month_count, 3)
        self.assertEqual(
            comparison["labels"][1], f"{previous_month.year}年{previous_month.month}月"
        )
        self.assertEqual(comparison["datasets"][0]["data"], [9000.0, 12000.0, 12000.0])
        self.assertEqual(comparison["datasets"][1]["data"], [3000.0, 6000.0, 6000.0])
        self.assertEqual(comparison["datasets"][2]["data"], [6000.0, 6000.0, 6000.0])

    def test_new_settings_are_appended_and_can_be_reordered(self) -> None:
        """新しい設定を末尾に追加して並べ替えられる。"""
        response = self.client.post(
            reverse("expenses_settings"),
            {"payment": "1", "payment-name": "電子マネー"},
        )
        self.assertRedirects(response, reverse("expenses_settings"))
        electronic = PaymentMethod.objects.get(user=self.user, name="電子マネー")
        self.assertGreater(electronic.sort_order, self.cash.sort_order)

        response = self.client.post(
            reverse("expenses_settings"),
            {
                "payment_id": electronic.pk,
                "move_payment": "1",
                "direction": "up",
            },
        )
        self.assertRedirects(response, reverse("expenses_settings"))
        names = list(PaymentMethod.objects.filter(user=self.user).values_list("name", flat=True))
        self.assertEqual(names, ["クレジットカード", "電子マネー", "現金"])


class ScheduleFeatureFixTest(TestCase):
    """スケジュールの週開始・表示順・既定ラベルを検証する。"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.client = Client()
        self.client.force_login(self.user)
        self.work = TaskLabel.objects.create(
            user=self.user,
            name="仕事",
            color="#112233",
            sort_order=0,
        )
        self.private = TaskLabel.objects.create(
            user=self.user,
            name="プライベート",
            color="#445566",
            sort_order=1,
        )

    def test_week_start_setting_changes_calendar_order(self) -> None:
        """週の開始設定に合わせて曜日を並べる。"""
        response = self.client.post(
            reverse("task_settings"),
            {"update_week_start": "1", "week_start": "monday"},
        )
        self.assertRedirects(response, reverse("task_settings"))
        self.assertEqual(self.client.session["task_week_start"], "monday")

        calendar_response = self.client.get(reverse("task_list"))
        self.assertEqual(calendar_response.context["weekday_labels"][0], "月")

    def test_default_label_is_used_by_new_task_form(self) -> None:
        """新規予定で既定のラベルを選ぶ。"""
        response = self.client.post(
            reverse("task_settings"),
            {"set_default_label": "1", "label_id": self.private.pk},
        )
        self.assertRedirects(response, reverse("task_settings"))
        self.private.refresh_from_db()
        self.assertTrue(self.private.is_default)
        self.assertEqual(TaskForm(user=self.user).fields["label"].initial, self.private)

    def test_label_can_be_reordered_without_touching_other_user(self) -> None:
        """ラベルの並べ替えを本人の設定に限る。"""
        other_user = UserFactory()
        other_label = TaskLabel.objects.create(
            user=other_user,
            name="他ユーザー",
            sort_order=0,
        )
        response = self.client.post(
            reverse("task_settings"),
            {"move_label": "1", "label_id": self.private.pk, "direction": "up"},
        )
        self.assertRedirects(response, reverse("task_settings"))

        names = list(TaskLabel.objects.filter(user=self.user).values_list("name", flat=True))
        self.assertEqual(names, ["プライベート", "仕事"])
        other_label.refresh_from_db()
        self.assertEqual(other_label.sort_order, 0)

    def test_settings_has_explicit_edit_and_default_controls(self) -> None:
        """編集操作と既定値を設定画面に明示する。"""
        response = self.client.get(reverse("task_settings"))
        self.assertContains(response, "仕事を編集")
        self.assertContains(response, "仕事を既定にする")
        self.assertContains(response, "保存")

    def test_week_start_uses_native_labelled_radio_controls(self) -> None:
        """週の開始曜日をラベル付きのラジオボタンで選べる。"""
        response = self.client.get(reverse("task_settings"))

        self.assertContains(response, 'id="week-start-sunday"')
        self.assertContains(response, 'for="week-start-sunday"')
        self.assertContains(response, 'id="week-start-monday"')
        self.assertContains(response, 'for="week-start-monday"')
        self.assertNotContains(response, 'data-toggle="buttons"')

    def test_schedule_settings_wording_and_week_start_saves_on_change(self) -> None:
        """開始曜日の変更を直ちに保存する。"""
        response = self.client.get(reverse("task_settings"))

        self.assertContains(response, "スケジュール設定")
        self.assertContains(response, "スケジュールに戻る")
        self.assertNotContains(response, "タスク設定")
        self.assertContains(
            response,
            (
                '<noscript><button type="submit" '
                'class="btn btn-primary btn-sm ml-2">保存</button></noscript>'
            ),
        )


class ResponsiveAndDashboardFixTest(SimpleTestCase):
    """金額表示とホーム簡易情報の表示契約を検証する。"""

    def test_money_size_class_changes_at_eight_digits(self) -> None:
        """8桁から金額の文字サイズを調整する。"""
        self.assertEqual(money_size_class(9_999_999), "money-value")
        self.assertEqual(money_size_class(10_000_000), "money-value money-value-long")


class DashboardBriefInfoTest(TestCase):
    """ホームの概要と任意の天気表示を検証する。"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.client = Client()
        self.client.force_login(self.user)

    def test_dashboard_shows_brief_information_and_opt_in_weather(self) -> None:
        """ホームに概要と利用者が有効にした天気を表示する。"""
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "今日のひとこと")
        self.assertContains(response, "今日は何の日を見る")
        self.assertContains(response, "現在地の天気")
        self.assertContains(response, "天気を表示")
        self.assertContains(response, "Open-Meteo")
