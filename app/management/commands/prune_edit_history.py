from django.core.management.base import BaseCommand
from app.life.history import since
from app.models import EditHistory


class Command(BaseCommand):
    help = '期限切れの更新履歴を削除'

    def handle(self, *args, **options):
        count, _ = EditHistory.objects.filter(saved__lt=since()).delete()
        self.stdout.write(f'Expired revisions removed: {count}')
