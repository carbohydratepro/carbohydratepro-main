"""編集履歴を整理する管理コマンド。"""

from django.core.management.base import BaseCommand

from app.life.history import since
from app.models import EditHistory


class Command(BaseCommand):
    """保存期限を過ぎた編集履歴を整理する。"""

    help = '期限切れの更新履歴を削除'

    def handle(self, *args: object, **options: object) -> None:
        count, _ = EditHistory.objects.filter(saved__lt=since()).delete()
        self.stdout.write(f'Expired revisions removed: {count}')
