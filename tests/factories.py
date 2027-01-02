"""
テスト用ファクトリクラス。

使い方:
    from tests.factories import UserFactory, TransactionFactory

    # デフォルト値でオブジェクトを作成
    user = UserFactory()
    transaction = TransactionFactory()

    # 特定の値を指定して作成
    user = UserFactory(email='custom@example.com')
    transaction = TransactionFactory(user=user, amount=Decimal('500.00'))

    # 複数まとめて作成
    users = UserFactory.create_batch(5)
"""

import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from factory import declarations
from factory.django import DjangoModelFactory

from app.expenses.models import Category, PaymentMethod, RecurringPayment, Transaction
from app.memo.models import Memo, MemoType
from app.models import ContactMessage
from app.shopping.models import ShoppingItem
from app.task.models import Task, TaskLabel
from auth_app.models import CustomUser, EmailVerificationToken, LoginHistory
from tests.credentials import FIXTURE_PASSWORD

# factory_boy はクラス生成時に Meta を読み取り、生成したクラスから取り除く。
if TYPE_CHECKING:
    FactoryOptions = DjangoModelFactory.Meta
else:
    FactoryOptions = object


def _numbered(pattern: str) -> declarations.Sequence:
    """連番を含む一意なテスト値を生成する。"""

    def render(number: int) -> str:
        return pattern.format(number)

    return declarations.Sequence(render)


class UserFactory(DjangoModelFactory[CustomUser]):
    """CustomUser ファクトリ。デフォルトでメール認証済み・パスワードは実行時に生成。"""

    class Meta(FactoryOptions):
        model = CustomUser

    username = _numbered("user{}")
    email = _numbered("user{}@example.com")
    is_active = True
    is_email_verified = True
    # set_password を呼び出してパスワードをハッシュ化し、その後 save() を実行
    password = declarations.PostGenerationMethodCall("set_password", FIXTURE_PASSWORD)


class LoginHistoryFactory(DjangoModelFactory[LoginHistory]):
    """LoginHistory ファクトリ。"""

    class Meta(FactoryOptions):
        model = LoginHistory

    user = declarations.SubFactory(UserFactory)
    ip_address = "127.0.0.1"
    user_agent = "TestAgent/1.0"
    success = True


class EmailVerificationTokenFactory(DjangoModelFactory[EmailVerificationToken]):
    """EmailVerificationToken ファクトリ。expires_at は save() で自動設定される。"""

    class Meta(FactoryOptions):
        model = EmailVerificationToken

    user = declarations.SubFactory(UserFactory)


class PaymentMethodFactory(DjangoModelFactory[PaymentMethod]):
    """PaymentMethod ファクトリ。"""

    class Meta(FactoryOptions):
        model = PaymentMethod

    user = declarations.SubFactory(UserFactory)
    name = _numbered("支払方法{}")


class CategoryFactory(DjangoModelFactory[Category]):
    """Category ファクトリ。"""

    class Meta(FactoryOptions):
        model = Category

    user = declarations.SubFactory(UserFactory)
    name = _numbered("カテゴリ{}")


class TransactionFactory(DjangoModelFactory[Transaction]):
    """Transaction ファクトリ。payment_method と category は user と同じユーザーに紐づく。"""

    class Meta(FactoryOptions):
        model = Transaction

    user = declarations.SubFactory(UserFactory)
    amount = Decimal("1000.00")
    date = declarations.LazyFunction(lambda: datetime.datetime.now(tz=datetime.UTC))
    transaction_type = "expense"
    major_category = "variable"
    purpose = _numbered("支出{}")
    purpose_description = ""
    payment_method = declarations.SubFactory(
        PaymentMethodFactory,
        user=declarations.SelfAttribute("..user"),
    )
    category = declarations.SubFactory(
        CategoryFactory,
        user=declarations.SelfAttribute("..user"),
    )


class RecurringPaymentFactory(DjangoModelFactory[RecurringPayment]):
    """RecurringPayment ファクトリ。デフォルトは月次・1日実行。"""

    class Meta(FactoryOptions):
        model = RecurringPayment

    user = declarations.SubFactory(UserFactory)
    purpose = _numbered("定期支払{}")
    amount = Decimal("1000.00")
    frequency = "monthly"
    days_of_month = declarations.LazyFunction(lambda: [1])
    category = declarations.SubFactory(
        CategoryFactory,
        user=declarations.SelfAttribute("..user"),
    )
    payment_method = declarations.SubFactory(
        PaymentMethodFactory,
        user=declarations.SelfAttribute("..user"),
    )


class TaskLabelFactory(DjangoModelFactory[TaskLabel]):
    """TaskLabel ファクトリ。"""

    class Meta(FactoryOptions):
        model = TaskLabel

    user = declarations.SubFactory(UserFactory)
    name = _numbered("ラベル{}")
    color = "#6c757d"


class TaskFactory(DjangoModelFactory[Task]):
    """Task ファクトリ。デフォルトは未着手・優先度中。"""

    class Meta(FactoryOptions):
        model = Task

    user = declarations.SubFactory(UserFactory)
    title = _numbered("タスク{}")
    priority = "medium"
    status = "not_started"


class MemoTypeFactory(DjangoModelFactory[MemoType]):
    """MemoType ファクトリ。"""

    class Meta(FactoryOptions):
        model = MemoType

    user = declarations.SubFactory(UserFactory)
    name = _numbered("メモ種別{}")
    color = "#6c757d"


class MemoFactory(DjangoModelFactory[Memo]):
    """Memo ファクトリ。memo_type は user と同じユーザーに紐づく。"""

    class Meta(FactoryOptions):
        model = Memo

    user = declarations.SubFactory(UserFactory)
    title = _numbered("メモ{}")
    memo_type = declarations.SubFactory(
        MemoTypeFactory,
        user=declarations.SelfAttribute("..user"),
    )
    content = ""


class ShoppingItemFactory(DjangoModelFactory[ShoppingItem]):
    """ShoppingItem ファクトリ。デフォルトは一回限り・在庫不足状態。"""

    class Meta(FactoryOptions):
        model = ShoppingItem

    user = declarations.SubFactory(UserFactory)
    title = _numbered("商品{}")
    frequency = "one_time"
    remaining_count = 0
    threshold_count = 0


class ContactMessageFactory(DjangoModelFactory[ContactMessage]):
    """ContactMessage ファクトリ。"""

    class Meta(FactoryOptions):
        model = ContactMessage

    user = declarations.SubFactory(UserFactory)
    inquiry_type = "question"
    subject = _numbered("件名{}")
    message = "テストメッセージ"
