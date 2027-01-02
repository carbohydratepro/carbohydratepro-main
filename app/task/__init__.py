"""予定とToDoの管理。"""

from typing import TYPE_CHECKING

from app import view_exports

from .forms import TaskForm, TaskLabelForm
from .models import Task, TaskLabel

if TYPE_CHECKING:
    from .views import create_task, delete_task, edit_task, get_day_tasks, task_list, task_settings

__all__ = [
    "Task",
    "TaskForm",
    "TaskLabel",
    "TaskLabelForm",
    "create_task",
    "delete_task",
    "edit_task",
    "get_day_tasks",
    "task_list",
    "task_settings",
]

__getattr__ = view_exports(__name__, __all__)
