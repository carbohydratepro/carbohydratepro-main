"""家計簿と定期支払い。"""

from typing import TYPE_CHECKING

from app import view_exports

from .forms import CategoryForm, PaymentMethodForm, TransactionForm
from .models import Category, PaymentMethod, Transaction

if TYPE_CHECKING:
    from .views import (
        create_expenses,
        delete_expenses,
        edit_expenses,
        expenses_list,
        expenses_settings,
    )

__all__ = [
    "Category",
    "CategoryForm",
    "PaymentMethod",
    "PaymentMethodForm",
    "Transaction",
    "TransactionForm",
    "create_expenses",
    "delete_expenses",
    "edit_expenses",
    "expenses_list",
    "expenses_settings",
]

__getattr__ = view_exports(__name__, __all__)
