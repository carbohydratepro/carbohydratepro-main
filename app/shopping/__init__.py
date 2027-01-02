"""買い物の管理。"""

from typing import TYPE_CHECKING

from app import view_exports

from .forms import ShoppingItemForm
from .models import ShoppingItem

if TYPE_CHECKING:
    from .views import (
        create_shopping_item,
        delete_shopping_item,
        edit_shopping_item,
        shopping_list,
        update_shopping_count,
    )

__all__ = [
    "ShoppingItem",
    "ShoppingItemForm",
    "create_shopping_item",
    "delete_shopping_item",
    "edit_shopping_item",
    "shopping_list",
    "update_shopping_count",
]

__getattr__ = view_exports(__name__, __all__)
