"""メモとフォルダー。"""

from typing import TYPE_CHECKING

from app import view_exports

from .forms import MemoForm, MemoTypeForm
from .models import Memo, MemoType

if TYPE_CHECKING:
    from .views import (
        create_memo,
        delete_memo,
        edit_memo,
        memo_list,
        memo_settings,
        toggle_memo_favorite,
    )

__all__ = [
    "Memo",
    "MemoForm",
    "MemoType",
    "MemoTypeForm",
    "create_memo",
    "delete_memo",
    "edit_memo",
    "memo_list",
    "memo_settings",
    "toggle_memo_favorite",
]

__getattr__ = view_exports(__name__, __all__)
