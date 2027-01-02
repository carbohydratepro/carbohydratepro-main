"""家計簿の画面操作を始めるためのログインと初期データ。"""

from django.test import TestCase

from tests.credentials import FIXTURE_PASSWORD
from tests.factories import CategoryFactory, PaymentMethodFactory, UserFactory


class ExpenseViewCase(TestCase):
    """本人の支払い方法とカテゴリを作成し、実際の認証を通す。"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.payment_method = PaymentMethodFactory(user=self.user)
        self.category = CategoryFactory(user=self.user)
        self.client.login(username=self.user.email, password=FIXTURE_PASSWORD)
