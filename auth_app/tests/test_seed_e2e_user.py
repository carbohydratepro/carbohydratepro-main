"""画面テストの初期データ作成の検証。"""

from io import StringIO
from secrets import token_urlsafe

from django.core.management import call_command
from django.test import TestCase

from app.expenses.models import PaymentMethod
from app.habit.models import Habit
from app.memo.models import MemoType
from auth_app.models import CustomUser


class SeedE2EUserTest(TestCase):
    """テスト用利用者の初期化を検証する。"""

    def test_ui_fixtures_are_per_user_and_repeatable(self) -> None:
        """画面テストのデータを利用者別に繰り返し作成できる。"""
        for username in ("primary", "secondary"):
            email = f"{username}@example.invalid"
            for _ in range(2):
                call_command(
                    "seed_e2e_user",
                    email=email,
                    username=username,
                    password="X" + token_urlsafe(),
                    stdout=StringIO(),
                )
            user = CustomUser.objects.get(email=email)
            self.assertEqual(PaymentMethod.objects.filter(user=user, name="E2E現金").count(), 1)
            self.assertEqual(MemoType.objects.filter(user=user, name="E2Eメモ").count(), 1)
            self.assertEqual(Habit.objects.filter(user=user, title="E2E毎日の習慣").count(), 1)
