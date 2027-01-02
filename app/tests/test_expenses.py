"""
支出管理機能のテスト
"""

import json
from datetime import timedelta
from decimal import Decimal

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from app.expenses import selectors
from app.expenses.forms import (
    CategoryForm,
    PaymentMethodForm,
    TransactionForm,
)
from app.expenses.models import Budget, Category, PaymentMethod, Transaction
from project.utils import CHART_COLORS
from tests.credentials import FIXTURE_PASSWORD
from tests.expenses import ExpenseViewCase
from tests.factories import (
    CategoryFactory,
    PaymentMethodFactory,
    TransactionFactory,
    UserFactory,
)


class PaymentMethodModelTest(TestCase):
    """支払方法モデルのテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()

    def test_create_payment_method(self) -> None:
        """支払方法の作成テスト"""
        payment_method = PaymentMethod.objects.create(user=self.user, name="現金")
        self.assertEqual(str(payment_method), "現金")
        self.assertEqual(payment_method.user, self.user)

    def test_payment_method_max_length(self) -> None:
        """支払方法名の最大文字数テスト"""
        payment_method = PaymentMethod.objects.create(user=self.user, name="A" * 20)
        self.assertEqual(len(payment_method.name), 20)


class CategoryModelTest(TestCase):
    """カテゴリモデルのテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()

    def test_create_category(self) -> None:
        """カテゴリの作成テスト"""
        category = Category.objects.create(user=self.user, name="食費")
        self.assertEqual(str(category), "食費")
        self.assertEqual(category.user, self.user)


class TransactionModelTest(TestCase):
    """取引モデルのテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.payment_method = PaymentMethodFactory(user=self.user)
        self.category = CategoryFactory(user=self.user)

    def test_create_expense_transaction(self) -> None:
        """支出取引の作成テスト"""
        transaction = Transaction.objects.create(
            user=self.user,
            amount=Decimal("1000.00"),
            date=timezone.now(),
            transaction_type="expense",
            payment_method=self.payment_method,
            purpose="昼食",
            major_category="variable",
            category=self.category,
            purpose_description="会社近くのレストランで昼食",
        )
        self.assertEqual(transaction.transaction_type, "expense")
        self.assertEqual(transaction.amount, Decimal("1000.00"))
        self.assertIn(self.user.email, str(transaction))

    def test_create_income_transaction(self) -> None:
        """収入取引の作成テスト"""
        transaction = Transaction.objects.create(
            user=self.user,
            amount=Decimal("300000.00"),
            date=timezone.now(),
            transaction_type="income",
            payment_method=self.payment_method,
            purpose="給与",
            major_category="fixed",
            category=self.category,
            purpose_description="月給",
        )
        self.assertEqual(transaction.transaction_type, "income")

    def test_major_category_choices(self) -> None:
        """大分類の選択肢テスト"""
        choices = dict(Transaction.MAJOR_CATEGORY_TYPE_CHOICES)
        self.assertIn("variable", choices)
        self.assertIn("fixed", choices)
        self.assertIn("special", choices)


class TransactionFormTest(TestCase):
    """取引フォームのテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.payment_method = PaymentMethodFactory(user=self.user)
        self.category = CategoryFactory(user=self.user)

    def test_valid_form(self) -> None:
        """有効なフォームデータのテスト"""
        form_data = {
            "date": timezone.now().date(),
            "amount": 1000,
            "purpose": "昼食",
            "transaction_type": "expense",
            "major_category": "variable",
            "category": self.category.id,
            "payment_method": self.payment_method.id,
        }
        form = TransactionForm(data=form_data, user=self.user)
        self.assertTrue(form.is_valid())

    def test_negative_amount_invalid(self) -> None:
        """負の金額が無効であることをテスト"""
        form_data = {
            "date": timezone.now().date(),
            "amount": -100,
            "purpose": "昼食",
            "transaction_type": "expense",
            "major_category": "variable",
            "category": self.category.id,
            "payment_method": self.payment_method.id,
        }
        form = TransactionForm(data=form_data, user=self.user)
        self.assertFalse(form.is_valid())
        self.assertIn("amount", form.errors)

    def test_amount_exceeds_max_invalid(self) -> None:
        """金額上限超過が無効であることをテスト"""
        form_data = {
            "date": timezone.now().date(),
            "amount": 100000000,
            "purpose": "昼食",
            "transaction_type": "expense",
            "major_category": "variable",
            "category": self.category.id,
            "payment_method": self.payment_method.id,
        }
        form = TransactionForm(data=form_data, user=self.user)
        self.assertFalse(form.is_valid())

    def test_default_values_on_new_form(self) -> None:
        """新規フォームのデフォルト値テスト"""
        form = TransactionForm(user=self.user)
        self.assertEqual(form.fields["transaction_type"].initial, "expense")
        self.assertEqual(form.fields["major_category"].initial, "variable")


class PaymentMethodFormTest(TestCase):
    """支払方法フォームのテスト"""

    def test_valid_form(self) -> None:
        """有効なフォームデータのテスト"""
        form = PaymentMethodForm(data={"name": "現金"})
        self.assertTrue(form.is_valid())

    def test_empty_name_invalid(self) -> None:
        """空の名前が無効であることをテスト"""
        form = PaymentMethodForm(data={"name": ""})
        self.assertFalse(form.is_valid())


class CategoryFormTest(TestCase):
    """カテゴリフォームのテスト"""

    def test_valid_form(self) -> None:
        """有効なフォームデータのテスト"""
        form = CategoryForm(data={"name": "食費"})
        self.assertTrue(form.is_valid())

    def test_empty_name_invalid(self) -> None:
        """空の名前が無効であることをテスト"""
        form = CategoryForm(data={"name": ""})
        self.assertFalse(form.is_valid())


class CategoryChartColorTest(TestCase):
    """カテゴリのグラフ色（既定色・実効色）のテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.client = Client()
        self.client.force_login(self.user)

    def test_default_color_follows_palette_by_id(self) -> None:
        """色未設定カテゴリの既定色はIDに応じたパレット巡回色になる"""

        palette = CHART_COLORS["category"]
        for category_id in [1, 2, 15, 16, 0]:
            self.assertEqual(
                selectors.get_category_default_color(category_id),
                palette[(category_id or 0) % len(palette)],
            )

    def test_effective_color_prefers_explicit(self) -> None:
        """設定色があればそれを、なければ既定色を実効色として返す"""

        colored = CategoryFactory(user=self.user, chart_color="#123456")
        uncolored = CategoryFactory(user=self.user, chart_color="")
        self.assertEqual(selectors.get_effective_category_color(colored), "#123456")
        self.assertEqual(
            selectors.get_effective_category_color(uncolored),
            selectors.get_category_default_color(uncolored.id),
        )

    def test_settings_page_reflects_effective_color(self) -> None:
        """設定画面のスウォッチ・ピッカーに実効色（既定色）が反映される（旧固定色ではない）"""

        uncolored = CategoryFactory(user=self.user, chart_color="")
        expected = selectors.get_effective_category_color(uncolored)

        response = self.client.get("/carbohydratepro/expenses/settings/")
        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")
        # 実効色（パレット由来）が出力され、旧デフォルトのグレー/固定ティールは既定として出さない
        self.assertIn(expected, content)
        self.assertIn("自動", content)  # 未設定カテゴリには「自動」表示

    def test_uncolored_category_edit_defaults_to_auto(self) -> None:
        """色未設定カテゴリの編集は自動チェックON・ピッカー無効で表示される"""
        CategoryFactory(user=self.user, chart_color="")
        content = self.client.get("/carbohydratepro/expenses/settings/").content.decode("utf-8")
        self.assertIn('name="purpose-auto_color" checked', content)
        # 色ピッカーは無効化されている（自動時は送信されず未設定のまま保存される）
        self.assertRegex(content, r'name="purpose-chart_color"[^>]*disabled')

    def test_colored_category_edit_enables_picker(self) -> None:
        """色設定済みカテゴリの編集は自動チェックOFF・ピッカー有効で表示される"""
        CategoryFactory(user=self.user, chart_color="#abcdef")
        content = self.client.get("/carbohydratepro/expenses/settings/").content.decode("utf-8")
        self.assertNotIn('name="purpose-auto_color" checked', content)

    def test_edit_can_switch_to_auto(self) -> None:
        """編集で自動に切り替える（色ピッカー未送信）と色が未設定に戻る"""
        category = CategoryFactory(user=self.user, chart_color="#abcdef")
        # 自動チェックON = 色ピッカーはdisabledで未送信 → chart_color は空になる
        self.client.post(
            "/carbohydratepro/expenses/settings/",
            {
                "purpose_id": category.id,
                "edit_purpose": "true",
                "purpose-name": category.name,
                "purpose-auto_color": "on",
            },
        )
        category.refresh_from_db()
        self.assertEqual(category.chart_color, "")

    def test_edit_can_set_explicit_color(self) -> None:
        """編集で明示的な色を設定できる"""
        category = CategoryFactory(user=self.user, chart_color="")
        self.client.post(
            "/carbohydratepro/expenses/settings/",
            {
                "purpose_id": category.id,
                "edit_purpose": "true",
                "purpose-name": category.name,
                "purpose-chart_color": "#112233",
            },
        )
        category.refresh_from_db()
        self.assertEqual(category.chart_color, "#112233")

    def test_chart_uses_same_default_as_settings(self) -> None:
        """円グラフの色決定が設定画面と同じ既定色関数を使う"""

        category = CategoryFactory(user=self.user, chart_color="")
        TransactionFactory(user=self.user, category=category, transaction_type="expense")
        data = json.loads(
            selectors.build_category_chart_data(Transaction.objects.filter(user=self.user))
        )
        colors = data["datasets"][0]["backgroundColor"]
        self.assertIn(selectors.get_category_default_color(category.id), colors)


class ExpensesViewTest(ExpenseViewCase):
    """支出管理ビューのテスト"""

    def test_expense_list_requires_login(self) -> None:
        """支出一覧に認証が必要であることをテスト"""
        self.client.logout()
        response = self.client.get(reverse("expense_list"))
        self.assertEqual(response.status_code, 302)

    def test_expense_list_view(self) -> None:
        """支出一覧ビューのテスト"""
        response = self.client.get(reverse("expense_list"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "app/expenses/list.html")

    def test_expense_list_with_target_date(self) -> None:
        """対象月指定での支出一覧テスト"""
        response = self.client.get(reverse("expense_list"), {"target_date": "2024-01"})
        self.assertEqual(response.status_code, 200)

    def test_expense_list_with_search(self) -> None:
        """検索機能のテスト"""
        Transaction.objects.create(
            user=self.user,
            amount=Decimal("1000.00"),
            date=timezone.now(),
            transaction_type="expense",
            payment_method=self.payment_method,
            purpose="テスト用途",
            major_category="variable",
            category=self.category,
            purpose_description="テスト説明",
        )
        response = self.client.get(reverse("expense_list"), {"search": "テスト"})
        self.assertEqual(response.status_code, 200)

    def test_expense_list_filter_by_transaction_type(self) -> None:
        """取引タイプでのフィルタリングテスト"""
        response = self.client.get(reverse("expense_list"), {"transaction_type": "expense"})
        self.assertEqual(response.status_code, 200)

    def test_expense_list_filter_by_major_category(self) -> None:
        """大分類でのフィルタリングテスト"""
        response = self.client.get(reverse("expense_list"), {"major_category": "variable"})
        self.assertEqual(response.status_code, 200)

    def test_expense_list_filter_by_category(self) -> None:
        """カテゴリでのフィルタリングテスト"""
        response = self.client.get(reverse("expense_list"), {"category": self.category.id})
        self.assertEqual(response.status_code, 200)

    def test_expense_list_filter_by_payment_method(self) -> None:
        """支払方法でのフィルタリングテスト"""
        response = self.client.get(
            reverse("expense_list"), {"payment_method": self.payment_method.id}
        )
        self.assertEqual(response.status_code, 200)

    def test_expense_list_pagination(self) -> None:
        """ページネーションのテスト"""
        for i in range(25):
            Transaction.objects.create(
                user=self.user,
                amount=Decimal("100.00"),
                date=timezone.now(),
                transaction_type="expense",
                payment_method=self.payment_method,
                purpose=f"取引{i}",
                major_category="variable",
                category=self.category,
                purpose_description="説明",
            )
        response = self.client.get(reverse("expense_list"), {"per_page": "10", "page": "2"})
        self.assertEqual(response.status_code, 200)

    def test_expense_list_per_page_options(self) -> None:
        """ページあたり件数オプションのテスト"""
        for per_page in ["10", "20", "50", "100"]:
            response = self.client.get(reverse("expense_list"), {"per_page": per_page})
            self.assertEqual(response.status_code, 200)

    def test_expense_list_invalid_per_page(self) -> None:
        """無効なページあたり件数のテスト（デフォルト20に戻る）"""
        response = self.client.get(reverse("expense_list"), {"per_page": "999"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["per_page"], 20)

    def test_create_expenses_view_get(self) -> None:
        """支出作成ビュー（GET）のテスト"""
        response = self.client.get(reverse("create_expenses"))
        self.assertEqual(response.status_code, 200)

    def test_create_expenses_view_post(self) -> None:
        """支出作成ビュー（POST）のテスト"""
        form_data = {
            "date": timezone.now().strftime("%Y-%m-%d"),
            "amount": 1000,
            "purpose": "昼食",
            "transaction_type": "expense",
            "major_category": "variable",
            "category": self.category.id,
            "payment_method": self.payment_method.id,
            "purpose_description": "説明",
        }
        response = self.client.post(reverse("create_expenses"), form_data)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Transaction.objects.filter(purpose="昼食").exists())

    def test_edit_expenses_view_get(self) -> None:
        """支出編集ビュー（GET）のテスト"""
        transaction = Transaction.objects.create(
            user=self.user,
            amount=Decimal("1000.00"),
            date=timezone.now(),
            transaction_type="expense",
            payment_method=self.payment_method,
            purpose="昼食",
            major_category="variable",
            category=self.category,
            purpose_description="説明",
        )
        response = self.client.get(
            reverse("edit_expenses", kwargs={"transaction_id": transaction.id})
        )
        self.assertEqual(response.status_code, 200)

    def test_edit_expenses_view_post(self) -> None:
        """支出編集ビュー（POST）のテスト"""
        transaction = Transaction.objects.create(
            user=self.user,
            amount=Decimal("1000.00"),
            date=timezone.now(),
            transaction_type="expense",
            payment_method=self.payment_method,
            purpose="昼食",
            major_category="variable",
            category=self.category,
            purpose_description="説明",
        )
        form_data = {
            "date": timezone.now().strftime("%Y-%m-%d"),
            "amount": 2000,
            "purpose": "夕食",
            "transaction_type": "expense",
            "major_category": "variable",
            "category": self.category.id,
            "payment_method": self.payment_method.id,
            "purpose_description": "更新後説明",
        }
        response = self.client.post(
            reverse("edit_expenses", kwargs={"transaction_id": transaction.id}), form_data
        )
        self.assertEqual(response.status_code, 302)
        transaction.refresh_from_db()
        self.assertEqual(transaction.purpose, "夕食")

    def test_edit_expenses_other_user_forbidden(self) -> None:
        """他ユーザーの支出編集が禁止されることをテスト"""
        other_transaction = TransactionFactory()
        response = self.client.get(
            reverse("edit_expenses", kwargs={"transaction_id": other_transaction.id})
        )
        self.assertEqual(response.status_code, 404)

    def test_delete_expenses_view(self) -> None:
        """支出削除ビューのテスト"""
        transaction = Transaction.objects.create(
            user=self.user,
            amount=Decimal("1000.00"),
            date=timezone.now(),
            transaction_type="expense",
            payment_method=self.payment_method,
            purpose="昼食",
            major_category="variable",
            category=self.category,
            purpose_description="説明",
        )
        response = self.client.post(
            reverse("delete_expenses", kwargs={"transaction_id": transaction.id})
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Transaction.objects.filter(id=transaction.id).exists())

    def test_expenses_settings_view(self) -> None:
        """設定ビューのテスト"""
        response = self.client.get(reverse("expenses_settings"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "app/expenses/settings.html")

    def test_expenses_settings_add_payment_method(self) -> None:
        """支払方法追加のテスト"""
        initial_count = PaymentMethod.objects.filter(user=self.user).count()
        response = self.client.post(
            reverse("expenses_settings"), {"payment": "", "payment-name": "クレジットカード"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(PaymentMethod.objects.filter(user=self.user).count(), initial_count + 1)

    def test_expenses_settings_add_category(self) -> None:
        """カテゴリ追加のテスト"""
        initial_count = Category.objects.filter(user=self.user).count()
        response = self.client.post(
            reverse("expenses_settings"), {"purpose": "", "purpose-name": "交通費"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Category.objects.filter(user=self.user).count(), initial_count + 1)

    def test_expenses_settings_edit_payment_method(self) -> None:
        """支払方法編集のテスト"""
        response = self.client.post(
            reverse("expenses_settings"),
            {"payment_id": self.payment_method.id, "edit_payment": "", "payment-name": "更新済み"},
        )
        self.assertEqual(response.status_code, 302)
        self.payment_method.refresh_from_db()
        self.assertEqual(self.payment_method.name, "更新済み")

    def test_expenses_settings_delete_payment_method(self) -> None:
        """支払方法削除のテスト"""
        payment_to_delete = PaymentMethod.objects.create(user=self.user, name="削除用")
        response = self.client.post(
            reverse("expenses_settings"), {"payment_id": payment_to_delete.id, "delete_payment": ""}
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(PaymentMethod.objects.filter(id=payment_to_delete.id).exists())

    def test_expenses_settings_payment_limit(self) -> None:
        """支払方法の上限テスト（10件まで）"""
        for i in range(9):  # 既存の1件と合わせて10件
            PaymentMethod.objects.create(user=self.user, name=f"支払方法{i}")

        response = self.client.post(
            reverse("expenses_settings"), {"payment": "", "payment-name": "新しい支払方法"}
        )
        # 上限超過のためリダイレクトではなく同一ページ
        self.assertEqual(response.status_code, 200)

    def test_expenses_settings_category_limit(self) -> None:
        """カテゴリの上限テスト（10件まで）"""
        for i in range(9):  # 既存の1件と合わせて10件
            Category.objects.create(user=self.user, name=f"カテゴリ{i}")

        response = self.client.post(
            reverse("expenses_settings"), {"purpose": "", "purpose-name": "新しいカテゴリ"}
        )
        self.assertEqual(response.status_code, 200)


class ExpensesAjaxViewTest(ExpenseViewCase):
    """支出管理AJAXビューのテスト"""

    def test_create_expenses_ajax_success(self) -> None:
        """AJAX経由での支出作成テスト（成功）"""
        form_data = {
            "date": timezone.now().strftime("%Y-%m-%d"),
            "amount": 1000,
            "purpose": "昼食",
            "transaction_type": "expense",
            "major_category": "variable",
            "category": self.category.id,
            "payment_method": self.payment_method.id,
            "purpose_description": "説明",
        }
        response = self.client.post(
            reverse("create_expenses"), form_data, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json().get("success"))

    def test_create_expenses_ajax_invalid(self) -> None:
        """AJAX経由での無効な支出作成テスト"""
        form_data = {
            "date": "",
            "amount": -100,
            "purpose": "",
        }
        response = self.client.post(
            reverse("create_expenses"), form_data, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json().get("success"))
        self.assertIn("errors", response.json())

    def test_edit_expenses_ajax_success(self) -> None:
        """AJAX経由での支出編集テスト（成功）"""
        transaction = Transaction.objects.create(
            user=self.user,
            amount=Decimal("1000.00"),
            date=timezone.now(),
            transaction_type="expense",
            payment_method=self.payment_method,
            purpose="昼食",
            major_category="variable",
            category=self.category,
            purpose_description="説明",
        )
        form_data = {
            "date": timezone.now().strftime("%Y-%m-%d"),
            "amount": 2000,
            "purpose": "夕食",
            "transaction_type": "expense",
            "major_category": "variable",
            "category": self.category.id,
            "payment_method": self.payment_method.id,
            "purpose_description": "更新後説明",
        }
        response = self.client.post(
            reverse("edit_expenses", kwargs={"transaction_id": transaction.id}),
            form_data,
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json().get("success"))


class ExpensesChartDataTest(TestCase):
    """支出一覧のグラフデータテスト"""

    def setUp(self) -> None:
        self.client = Client()
        self.user = UserFactory()
        self.payment_method = PaymentMethodFactory(user=self.user)
        self.category = CategoryFactory(user=self.user)
        self.client.login(username=self.user.email, password=FIXTURE_PASSWORD)

    def test_chart_data_with_transactions(self) -> None:
        """取引がある場合のグラフデータテスト"""
        Transaction.objects.create(
            user=self.user,
            amount=Decimal("1000.00"),
            date=timezone.now(),
            transaction_type="expense",
            payment_method=self.payment_method,
            purpose="昼食",
            major_category="variable",
            category=self.category,
            purpose_description="説明",
        )
        response = self.client.get(reverse("expense_list"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("category_data_json", response.context)
        self.assertIn("major_category_data_json", response.context)
        self.assertIn("expense_data_json", response.context)
        self.assertIn("balance_data_json", response.context)

    def test_chart_data_without_transactions(self) -> None:
        """取引がない場合のグラフデータテスト"""
        response = self.client.get(reverse("expense_list"))
        self.assertEqual(response.status_code, 200)
        # データがない場合でもグラフ用のJSONデータが存在する
        self.assertIn("category_data_json", response.context)
        self.assertIn("major_category_data_json", response.context)

    def test_summary_values(self) -> None:
        """合計値のテスト"""
        Transaction.objects.create(
            user=self.user,
            amount=Decimal("1000.00"),
            date=timezone.now(),
            transaction_type="expense",
            payment_method=self.payment_method,
            purpose="支出1",
            major_category="variable",
            category=self.category,
            purpose_description="説明",
        )
        Transaction.objects.create(
            user=self.user,
            amount=Decimal("5000.00"),
            date=timezone.now(),
            transaction_type="income",
            payment_method=self.payment_method,
            purpose="収入1",
            major_category="fixed",
            category=self.category,
            purpose_description="説明",
        )
        response = self.client.get(reverse("expense_list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_expense"], Decimal("1000.00"))
        self.assertEqual(response.context["total_income"], Decimal("5000.00"))
        self.assertEqual(response.context["net_balance"], 4000.0)


class BudgetModelAndSelectorTest(TestCase):
    """予算モデルと予算サマリー算出のテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.payment = PaymentMethodFactory(user=self.user)
        self.cat_food = CategoryFactory(user=self.user, name="食費")
        self.cat_fun = CategoryFactory(user=self.user, name="娯楽")

    def _expense(self, category: Category, amount: int | str | Decimal) -> None:
        Transaction.objects.create(
            user=self.user,
            amount=Decimal(amount),
            date=timezone.now(),
            transaction_type="expense",
            payment_method=self.payment,
            purpose="テスト",
            major_category="variable",
            category=category,
            purpose_description="",
        )

    def test_budget_status_thresholds(self) -> None:
        """消化率に応じて ok / warning / over が返る"""

        Budget.objects.create(user=self.user, category=self.cat_food, amount=Decimal("10000"))
        self._expense(self.cat_food, "5000")  # 50% → ok
        today = timezone.localdate()
        overview = selectors.build_budget_overview(self.user, today.year, today.month)
        food_row = next(
            r for r in overview["category_rows"] if r["category"].id == self.cat_food.id
        )
        self.assertEqual(food_row["status"], "ok")
        self.assertEqual(food_row["used"], Decimal("5000"))
        self.assertEqual(food_row["remaining"], Decimal("5000"))

        self._expense(self.cat_food, "3500")  # 合計8500 = 85% → warning
        overview = selectors.build_budget_overview(self.user, today.year, today.month)
        food_row = next(
            r for r in overview["category_rows"] if r["category"].id == self.cat_food.id
        )
        self.assertEqual(food_row["status"], "warning")

        self._expense(self.cat_food, "3000")  # 合計11500 = 115% → over
        overview = selectors.build_budget_overview(self.user, today.year, today.month)
        food_row = next(
            r for r in overview["category_rows"] if r["category"].id == self.cat_food.id
        )
        self.assertEqual(food_row["status"], "over")
        self.assertEqual(overview["over_count"], 1)

    def test_overall_falls_back_to_category_sum(self) -> None:
        """全体予算が未設定ならカテゴリ予算の合計を全体の目安に使う"""

        Budget.objects.create(user=self.user, category=self.cat_food, amount=Decimal("10000"))
        Budget.objects.create(user=self.user, category=self.cat_fun, amount=Decimal("5000"))
        today = timezone.localdate()
        overview = selectors.build_budget_overview(self.user, today.year, today.month)
        self.assertFalse(overview["overall"]["has_budget"])
        self.assertEqual(overview["overall"]["limit"], Decimal("15000"))

    def test_explicit_overall_budget(self) -> None:
        """全体予算を設定すると当月支出合計と比較する"""

        Budget.objects.create(user=self.user, category=None, amount=Decimal("20000"))
        self._expense(self.cat_food, "8000")
        self._expense(self.cat_fun, "4000")
        today = timezone.localdate()
        overview = selectors.build_budget_overview(self.user, today.year, today.month)
        self.assertTrue(overview["overall"]["has_budget"])
        self.assertEqual(overview["overall"]["limit"], Decimal("20000"))
        self.assertEqual(overview["overall"]["used"], Decimal("12000"))

    def test_last_month_expense_excluded(self) -> None:
        """先月の支出は当月予算の消化に含めない"""

        Budget.objects.create(user=self.user, category=self.cat_food, amount=Decimal("10000"))
        last_month = timezone.now() - timedelta(days=40)
        Transaction.objects.create(
            user=self.user,
            amount=Decimal("9000"),
            date=last_month,
            transaction_type="expense",
            payment_method=self.payment,
            purpose="先月",
            major_category="variable",
            category=self.cat_food,
            purpose_description="",
        )
        today = timezone.localdate()
        overview = selectors.build_budget_overview(self.user, today.year, today.month)
        food_row = next(
            r for r in overview["category_rows"] if r["category"].id == self.cat_food.id
        )
        self.assertEqual(food_row["used"], Decimal("0"))


class BudgetViewTest(TestCase):
    """予算画面のテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.client = Client()
        self.client.force_login(self.user)
        self.category = CategoryFactory(user=self.user, name="食費")

    def test_budget_page_loads(self) -> None:
        """予算画面を開ける。"""
        response = self.client.get(reverse("budget"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "全体予算")
        self.assertContains(response, "カテゴリ別予算")

    def test_set_and_update_overall_budget(self) -> None:
        """全体予算を登録して金額を更新する。"""

        self.client.post(reverse("budget"), {"action": "set_overall", "amount": "50000"})
        budget = Budget.objects.get(user=self.user, category=None)
        self.assertEqual(budget.amount, Decimal("50000"))
        # 上書き（重複作成しない）
        self.client.post(reverse("budget"), {"action": "set_overall", "amount": "60000"})
        self.assertEqual(Budget.objects.filter(user=self.user, category=None).count(), 1)
        budget.refresh_from_db()
        self.assertEqual(budget.amount, Decimal("60000"))

    def test_set_category_budget(self) -> None:
        """カテゴリ別の予算を登録する。"""

        self.client.post(
            reverse("budget"),
            {
                "action": "set_category",
                "category_id": self.category.id,
                "amount": "30000",
            },
        )
        self.assertTrue(
            Budget.objects.filter(
                user=self.user, category=self.category, amount=Decimal("30000")
            ).exists()
        )

    def test_invalid_amount_rejected(self) -> None:
        """不正な予算額を拒否する。"""

        for bad in ["0", "-100", "abc", ""]:
            self.client.post(reverse("budget"), {"action": "set_overall", "amount": bad})
        self.assertFalse(Budget.objects.filter(user=self.user, category=None).exists())

    def test_delete_budget(self) -> None:
        """指定した予算を削除する。"""

        Budget.objects.create(user=self.user, category=self.category, amount=Decimal("30000"))
        self.client.post(
            reverse("budget"), {"action": "delete_category", "category_id": self.category.id}
        )
        self.assertFalse(Budget.objects.filter(user=self.user, category=self.category).exists())

    def test_cannot_set_other_users_category(self) -> None:
        """他人のカテゴリに予算を設定できない。"""
        other_cat = CategoryFactory(user=UserFactory(), name="他人カテゴリ")
        response = self.client.post(
            reverse("budget"),
            {
                "action": "set_category",
                "category_id": other_cat.id,
                "amount": "30000",
            },
        )
        self.assertEqual(response.status_code, 404)

    def test_budget_requires_login(self) -> None:
        """予算画面にはログインを求める。"""
        anon = Client()
        response = anon.get(reverse("budget"))
        self.assertIn(response.status_code, (302, 403))
