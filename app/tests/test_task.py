"""
タスク管理機能のテスト
"""
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone

import json

from app.task.models import Task, TaskLabel, TempTaskItem, TempTaskSet
from app.task.forms import TaskForm, TaskLabelForm
from tests.factories import UserFactory, TaskLabelFactory


class TaskLabelModelTest(TestCase):
    """タスクラベルモデルのテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()

    def test_create_task_label(self) -> None:
        """タスクラベルの作成テスト"""
        label = TaskLabel.objects.create(
            user=self.user,
            name='重要',
            color='#FF0000'
        )
        self.assertEqual(str(label), '重要')
        self.assertEqual(label.color, '#FF0000')

    def test_label_default_color(self) -> None:
        """デフォルト色のテスト"""
        label = TaskLabel.objects.create(
            user=self.user,
            name='テスト'
        )
        self.assertEqual(label.color, '#6c757d')

    def test_label_ordering(self) -> None:
        """ラベルの並び順テスト（登録順）"""
        TaskLabel.objects.create(user=self.user, name='Zラベル')
        TaskLabel.objects.create(user=self.user, name='Aラベル')
        labels = TaskLabel.objects.filter(user=self.user)
        self.assertEqual(labels[0].name, 'Zラベル')


class TaskModelTest(TestCase):
    """タスクモデルのテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.label = TaskLabelFactory(user=self.user)

    def test_create_basic_task(self) -> None:
        """基本的なタスクの作成テスト"""
        task = Task.objects.create(
            user=self.user,
            title='会議の準備',
            priority='high',
            status='not_started',
            description='資料を作成する'
        )
        self.assertEqual(str(task), '会議の準備 - 未着手')
        self.assertEqual(task.priority, 'high')
        self.assertEqual(task.status, 'not_started')

    def test_create_task_with_label(self) -> None:
        """ラベル付きタスクの作成テスト"""
        task = Task.objects.create(
            user=self.user,
            title='プロジェクト進捗報告',
            label=self.label,
            priority='medium',
            status='in_progress'
        )
        self.assertEqual(task.label, self.label)
        self.assertEqual(task.label.name, self.label.name)

    def test_create_task_with_dates(self) -> None:
        """日時付きタスクの作成テスト"""
        start = timezone.now()
        end = start + timedelta(hours=2)
        task = Task.objects.create(
            user=self.user,
            title='ミーティング',
            start_date=start,
            end_date=end,
            all_day=False,
            status='not_started'
        )
        self.assertEqual(task.start_date, start)
        self.assertEqual(task.end_date, end)
        self.assertFalse(task.all_day)

    def test_create_all_day_task(self) -> None:
        """終日タスクの作成テスト"""
        task = Task.objects.create(
            user=self.user,
            title='休暇',
            all_day=True,
            start_date=timezone.now(),
            status='not_started'
        )
        self.assertTrue(task.all_day)

    def test_create_daily_recurring_task(self) -> None:
        """毎日繰り返しタスクの作成テスト"""
        task = Task.objects.create(
            user=self.user,
            title='日報作成',
            frequency='daily',
            repeat_interval=1,
            repeat_count=30,
            status='not_started'
        )
        self.assertEqual(task.frequency, 'daily')
        self.assertEqual(task.repeat_interval, 1)
        self.assertEqual(task.repeat_count, 30)

    def test_create_weekly_recurring_task(self) -> None:
        """毎週繰り返しタスクの作成テスト"""
        task = Task.objects.create(
            user=self.user,
            title='週次ミーティング',
            frequency='weekly',
            repeat_interval=1,
            repeat_count=10,
            status='not_started'
        )
        self.assertEqual(task.frequency, 'weekly')
        self.assertEqual(task.repeat_count, 10)

    def test_create_monthly_recurring_task(self) -> None:
        """毎月繰り返しタスクの作成テスト"""
        task = Task.objects.create(
            user=self.user,
            title='月次報告',
            frequency='monthly',
            repeat_interval=1,
            repeat_count=12,
            status='not_started'
        )
        self.assertEqual(task.frequency, 'monthly')

    def test_create_yearly_recurring_task(self) -> None:
        """毎年繰り返しタスクの作成テスト"""
        task = Task.objects.create(
            user=self.user,
            title='年次レビュー',
            frequency='yearly',
            repeat_interval=1,
            repeat_count=5,
            status='not_started'
        )
        self.assertEqual(task.frequency, 'yearly')

    def test_task_with_parent(self) -> None:
        """親タスクを持つタスクの作成テスト（繰り返しインスタンス）"""
        parent_task = Task.objects.create(
            user=self.user,
            title='定期タスク',
            frequency='weekly',
            status='not_started'
        )
        child_task = Task.objects.create(
            user=self.user,
            title='定期タスク - インスタンス',
            parent_task=parent_task,
            status='completed'
        )
        self.assertEqual(child_task.parent_task, parent_task)
        self.assertIn(child_task, parent_task.recurring_instances.all())

    def test_task_ordering(self) -> None:
        """タスクの並び順テスト（作成日降順）"""
        task1 = Task.objects.create(
            user=self.user,
            title='古いタスク',
            status='not_started'
        )
        task2 = Task.objects.create(
            user=self.user,
            title='新しいタスク',
            status='not_started'
        )
        tasks = Task.objects.filter(user=self.user)
        self.assertEqual(tasks[0], task2)
        self.assertEqual(tasks[1], task1)

    def test_priority_choices(self) -> None:
        """優先度の選択肢テスト"""
        choices = dict(Task.PRIORITY_CHOICES)
        self.assertIn('high', choices)
        self.assertIn('medium', choices)
        self.assertIn('low', choices)

    def test_status_choices(self) -> None:
        """ステータスの選択肢テスト"""
        choices = dict(Task.STATUS_CHOICES)
        self.assertIn('not_started', choices)
        self.assertIn('in_progress', choices)
        self.assertIn('completed', choices)


class TaskFormTest(TestCase):
    """タスクフォームのテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.label = TaskLabelFactory(user=self.user)

    def test_valid_basic_form(self) -> None:
        """有効な基本フォームのテスト"""
        form = TaskForm(
            user=self.user,
            data={
                'title': 'テストタスク',
                'priority': 'medium',
                'status': 'not_started',
                'description': 'テスト内容',
                'frequency': '',
                'repeat_interval': 1,
                'all_day': False,
            }
        )
        self.assertTrue(form.is_valid())

    def test_form_without_title_invalid(self) -> None:
        """タイトルなしのフォームが無効であることをテスト"""
        form = TaskForm(
            user=self.user,
            data={
                'title': '',
                'priority': 'low',
                'status': 'not_started',
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn('title', form.errors)

    def test_form_with_label(self) -> None:
        """ラベル付きフォームのテスト"""
        form = TaskForm(
            user=self.user,
            data={
                'title': '新機能開発',
                'label': self.label.id,
                'priority': 'high',
                'status': 'in_progress',
                'frequency': '',
                'repeat_interval': 1,
            }
        )
        self.assertTrue(form.is_valid())

    def test_recurring_form_without_repeat_count_invalid(self) -> None:
        """繰り返しタスクで繰り返し回数なしが無効であることをテスト"""
        form = TaskForm(
            user=self.user,
            data={
                'title': '繰り返しタスク',
                'frequency': 'daily',
                'repeat_interval': 1,
                'repeat_count': '',
                'priority': 'medium',
                'status': 'not_started',
            }
        )
        self.assertFalse(form.is_valid())

    def test_recurring_form_rejects_excessive_repeat_count(self) -> None:
        form = TaskForm(
            user=self.user,
            data={
                'title': '過剰な繰り返し',
                'frequency': 'daily',
                'repeat_interval': 1,
                'repeat_count': 1000000,
                'priority': 'medium',
                'status': 'not_started',
            },
        )

        self.assertFalse(form.is_valid())
        self.assertIn('repeat_count', form.errors)

    def test_form_start_date_without_time_invalid(self) -> None:
        """終日でない場合に開始日のみで開始時刻なしが無効であることをテスト"""
        form = TaskForm(
            user=self.user,
            data={
                'title': 'テストタスク',
                'priority': 'medium',
                'status': 'not_started',
                'start_date': timezone.now().date(),
                'all_day': False,
                'frequency': '',
                'repeat_interval': 1,
            }
        )
        self.assertFalse(form.is_valid())

    def test_form_all_day_valid(self) -> None:
        """終日タスクのフォームが有効であることをテスト"""
        form = TaskForm(
            user=self.user,
            data={
                'title': '終日イベント',
                'priority': 'medium',
                'status': 'not_started',
                'start_date': timezone.now().date(),
                'end_date': timezone.now().date(),
                'all_day': True,
                'frequency': '',
                'repeat_interval': 1,
            }
        )
        self.assertTrue(form.is_valid())


class TaskLabelFormTest(TestCase):
    """タスクラベルフォームのテスト"""

    def test_valid_form(self) -> None:
        """有効なフォームのテスト"""
        form = TaskLabelForm(data={
            'name': '緊急',
            'color': '#FFA500'
        })
        self.assertTrue(form.is_valid())

    def test_form_without_name_invalid(self) -> None:
        """名前なしのフォームが無効であることをテスト"""
        form = TaskLabelForm(data={
            'name': '',
            'color': '#FFA500'
        })
        self.assertFalse(form.is_valid())


class TaskViewTest(TestCase):
    """タスク管理ビューのテスト"""

    def setUp(self) -> None:
        self.client = Client()
        self.user = UserFactory()
        self.label = TaskLabelFactory(user=self.user)
        self.client.login(username=self.user.email, password='testpass123')

    def test_task_list_requires_login(self) -> None:
        """タスク一覧に認証が必要であることをテスト"""
        self.client.logout()
        response = self.client.get(reverse('task_list'))
        self.assertEqual(response.status_code, 302)

    def test_task_list_view(self) -> None:
        """タスク一覧ビューのテスト"""
        Task.objects.create(
            user=self.user,
            title='テストタスク',
            priority='medium',
            status='not_started'
        )
        response = self.client.get(reverse('task_list'))
        self.assertEqual(response.status_code, 200)

    def test_task_list_with_search(self) -> None:
        """検索機能のテスト"""
        Task.objects.create(
            user=self.user,
            title='検索対象タスク',
            priority='medium',
            status='not_started'
        )
        response = self.client.get(reverse('task_list'), {'search': '検索対象'})
        self.assertEqual(response.status_code, 200)

    def test_task_list_filter_by_status(self) -> None:
        """ステータスでのフィルタリングテスト"""
        response = self.client.get(reverse('task_list'), {'status': 'not_started'})
        self.assertEqual(response.status_code, 200)

    def test_task_list_filter_by_priority(self) -> None:
        """優先度でのフィルタリングテスト"""
        response = self.client.get(reverse('task_list'), {'priority': 'high'})
        self.assertEqual(response.status_code, 200)

    def test_task_list_filter_by_label(self) -> None:
        """ラベルでのフィルタリングテスト"""
        response = self.client.get(reverse('task_list'), {'label': self.label.id})
        self.assertEqual(response.status_code, 200)

    def test_create_task_view_get(self) -> None:
        """タスク作成ビュー（GET）のテスト"""
        response = self.client.get(reverse('create_task'))
        self.assertEqual(response.status_code, 200)

    def test_create_task_view_post(self) -> None:
        """タスク作成ビュー（POST）のテスト"""
        data = {
            'title': '新しいタスク',
            'priority': 'high',
            'status': 'not_started',
            'description': '重要な作業',
            'frequency': '',
            'repeat_interval': 1,
            'all_day': False,
        }
        response = self.client.post(reverse('create_task'), data)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Task.objects.filter(title='新しいタスク').exists())

    def test_create_recurring_task(self) -> None:
        """繰り返しタスク作成のテスト"""
        data = {
            'title': '毎週のタスク',
            'frequency': 'weekly',
            'repeat_interval': 1,
            'repeat_count': 5,
            'priority': 'medium',
            'status': 'not_started',
            'all_day': False,
        }
        response = self.client.post(reverse('create_task'), data)
        self.assertEqual(response.status_code, 302)
        task = Task.objects.get(title='毎週のタスク')
        self.assertEqual(task.frequency, 'weekly')
        self.assertEqual(task.repeat_count, 5)

    def test_edit_task_view_get(self) -> None:
        """タスク編集ビュー（GET）のテスト"""
        task = Task.objects.create(
            user=self.user,
            title='編集テスト',
            priority='low',
            status='not_started'
        )
        response = self.client.get(reverse('edit_task', kwargs={'task_id': task.id}))
        self.assertEqual(response.status_code, 200)

    def test_edit_task_view_post(self) -> None:
        """タスク編集ビュー（POST）のテスト"""
        task = Task.objects.create(
            user=self.user,
            title='ステータス変更テスト',
            priority='medium',
            status='not_started'
        )
        data = {
            'title': 'ステータス変更テスト',
            'priority': 'medium',
            'status': 'completed',
            'frequency': '',
            'repeat_interval': 1,
        }
        response = self.client.post(reverse('edit_task', kwargs={'task_id': task.id}), data)
        self.assertEqual(response.status_code, 302)
        task.refresh_from_db()
        self.assertEqual(task.status, 'completed')

    def test_edit_task_other_user_forbidden(self) -> None:
        """他ユーザーのタスク編集が禁止されることをテスト"""
        other_user = UserFactory()
        other_task = Task.objects.create(
            user=other_user,
            title='他ユーザータスク',
            priority='medium',
            status='not_started'
        )
        response = self.client.get(reverse('edit_task', kwargs={'task_id': other_task.id}))
        self.assertEqual(response.status_code, 404)

    def test_delete_task_view(self) -> None:
        """タスク削除ビューのテスト"""
        task = Task.objects.create(
            user=self.user,
            title='削除テスト',
            priority='low',
            status='not_started'
        )
        response = self.client.post(reverse('delete_task', kwargs={'task_id': task.id}))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Task.objects.filter(id=task.id).exists())

    def test_get_day_tasks_view(self) -> None:
        """日別タスク取得ビューのテスト"""
        today = timezone.now().date()
        Task.objects.create(
            user=self.user,
            title='今日のタスク',
            start_date=timezone.now(),
            priority='medium',
            status='not_started'
        )
        response = self.client.get(reverse('get_day_tasks', kwargs={'date': today.strftime('%Y-%m-%d')}))
        self.assertEqual(response.status_code, 200)

    def test_task_settings_view(self) -> None:
        """タスク設定ビューのテスト"""
        response = self.client.get(reverse('task_settings'))
        self.assertEqual(response.status_code, 200)

    def test_task_settings_add_label(self) -> None:
        """ラベル追加のテスト"""
        initial_count = TaskLabel.objects.filter(user=self.user).count()
        response = self.client.post(reverse('task_settings'), {
            'create_label': '',
            'name': '新ラベル',
            'color': '#FF0000'
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(TaskLabel.objects.filter(user=self.user).count(), initial_count + 1)

    def test_task_settings_edit_label(self) -> None:
        """ラベル編集のテスト"""
        response = self.client.post(reverse('task_settings'), {
            'label_id': self.label.id,
            'edit_label': '',
            'name': '更新済みラベル',
            'color': '#00FF00'
        })
        self.assertEqual(response.status_code, 302)
        self.label.refresh_from_db()
        self.assertEqual(self.label.name, '更新済みラベル')

    def test_task_settings_delete_label(self) -> None:
        """ラベル削除のテスト"""
        label_to_delete = TaskLabel.objects.create(user=self.user, name='削除用')
        response = self.client.post(reverse('task_settings'), {
            'label_id': label_to_delete.id,
            'delete_label': ''
        })
        self.assertEqual(response.status_code, 302)
        self.assertFalse(TaskLabel.objects.filter(id=label_to_delete.id).exists())


class TaskAjaxViewTest(TestCase):
    """タスクAJAXビューのテスト"""

    def setUp(self) -> None:
        self.client = Client()
        self.user = UserFactory()
        self.client.login(username=self.user.email, password='testpass123')

    def test_create_task_ajax_success(self) -> None:
        """AJAX経由でのタスク作成テスト（成功）"""
        data = {
            'title': 'AJAXタスク',
            'priority': 'high',
            'status': 'not_started',
            'frequency': '',
            'repeat_interval': 1,
            'all_day': False,
        }
        response = self.client.post(
            reverse('create_task'),
            data,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json().get('success'))

    def test_edit_task_ajax_success(self) -> None:
        """AJAX経由でのタスク編集テスト（成功）"""
        task = Task.objects.create(
            user=self.user,
            title='編集対象',
            priority='medium',
            status='not_started'
        )
        data = {
            'title': '編集後タスク',
            'priority': 'high',
            'status': 'in_progress',
            'frequency': '',
            'repeat_interval': 1,
        }
        response = self.client.post(
            reverse('edit_task', kwargs={'task_id': task.id}),
            data,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json().get('success'))


class RecurringTaskTest(TestCase):
    """繰り返しタスクの詳細テスト"""

    def setUp(self) -> None:
        self.user = UserFactory()

    def test_recurring_task_creates_child_tasks(self) -> None:
        """繰り返しタスクが子タスクを正しく生成するかのテスト"""
        from app.task.services import create_recurring_tasks

        parent_task = Task.objects.create(
            user=self.user,
            title='毎日のタスク',
            frequency='daily',
            repeat_interval=1,
            repeat_count=5,
            start_date=timezone.now(),
            end_date=timezone.now() + timedelta(hours=1),
            status='not_started'
        )

        create_recurring_tasks(parent_task)

        # 子タスクが5個生成されることを確認
        child_tasks = Task.objects.filter(parent_task=parent_task)
        self.assertEqual(child_tasks.count(), 5)

        # 各子タスクの開始日が正しく設定されていることを確認
        for i, child in enumerate(child_tasks.order_by('start_date'), start=1):
            expected_date = parent_task.start_date + timedelta(days=i)
            self.assertEqual(child.start_date.date(), expected_date.date())
            self.assertEqual(child.title, parent_task.title)
            self.assertEqual(child.status, 'not_started')

    def test_recurring_task_without_start_date_no_children(self) -> None:
        """開始日なしの繰り返しタスクは子タスクを生成しないテスト"""
        from app.task.services import create_recurring_tasks

        parent_task = Task.objects.create(
            user=self.user,
            title='開始日なしタスク',
            frequency='daily',
            repeat_interval=1,
            repeat_count=3,
            status='not_started'
        )

        create_recurring_tasks(parent_task)

        # 子タスクが生成されないことを確認
        child_tasks = Task.objects.filter(parent_task=parent_task)
        self.assertEqual(child_tasks.count(), 0)

    def test_service_rejects_excessive_repeat_count(self) -> None:
        from app.task.services import create_recurring_tasks

        parent_task = Task.objects.create(
            user=self.user,
            title='過剰な繰り返し',
            frequency='daily',
            repeat_interval=1,
            repeat_count=1000000,
            start_date=timezone.now(),
        )

        with self.assertRaises(ValidationError):
            create_recurring_tasks(parent_task)
        self.assertFalse(Task.objects.filter(parent_task=parent_task).exists())

    def test_delete_parent_task_deletes_children(self) -> None:
        """親タスク削除時に子タスクもカスケード削除されるテスト"""
        from app.task.services import create_recurring_tasks

        parent_task = Task.objects.create(
            user=self.user,
            title='削除テスト',
            frequency='weekly',
            repeat_interval=1,
            repeat_count=3,
            start_date=timezone.now(),
            status='not_started'
        )

        create_recurring_tasks(parent_task)

        # 子タスクが3個あることを確認
        self.assertEqual(Task.objects.filter(parent_task=parent_task).count(), 3)

        # 親タスクを削除（削除後はpkがNoneになるため事前に保存）
        parent_task_pk = parent_task.pk
        parent_task.delete()

        # 子タスクも削除されることを確認
        self.assertEqual(Task.objects.filter(parent_task_id=parent_task_pk).count(), 0)

    def test_update_recurring_task_regenerates_children(self) -> None:
        """繰り返しタスクの更新時に子タスクが再生成されるテスト"""
        from app.task.services import create_recurring_tasks

        parent_task = Task.objects.create(
            user=self.user,
            title='更新テスト',
            frequency='daily',
            repeat_interval=1,
            repeat_count=3,
            start_date=timezone.now(),
            status='not_started'
        )

        create_recurring_tasks(parent_task)
        initial_count = Task.objects.filter(parent_task=parent_task).count()
        self.assertEqual(initial_count, 3)

        # 繰り返し回数を変更
        parent_task.repeat_count = 5
        parent_task.save()

        # 既存の子タスクを削除して再生成
        Task.objects.filter(parent_task=parent_task).delete()
        create_recurring_tasks(parent_task)

        # 新しい子タスクが5個生成されることを確認
        updated_count = Task.objects.filter(parent_task=parent_task).count()
        self.assertEqual(updated_count, 5)

    def test_weekly_recurring_task_dates(self) -> None:
        """毎週繰り返しタスクの日付が正しく設定されるテスト"""
        from app.task.services import create_recurring_tasks

        start = timezone.now()
        parent_task = Task.objects.create(
            user=self.user,
            title='毎週タスク',
            frequency='weekly',
            repeat_interval=1,
            repeat_count=4,
            start_date=start,
            status='not_started'
        )

        create_recurring_tasks(parent_task)

        child_tasks = Task.objects.filter(parent_task=parent_task).order_by('start_date')
        for i, child in enumerate(child_tasks, start=1):
            expected_date = start + timedelta(weeks=i)
            self.assertEqual(child.start_date.date(), expected_date.date())

    def test_monthly_recurring_task_dates(self) -> None:
        """毎月繰り返しタスクの日付が正しく設定されるテスト"""
        from app.task.services import create_recurring_tasks
        from dateutil.relativedelta import relativedelta

        start = timezone.now()
        parent_task = Task.objects.create(
            user=self.user,
            title='毎月タスク',
            frequency='monthly',
            repeat_interval=1,
            repeat_count=3,
            start_date=start,
            status='not_started'
        )

        create_recurring_tasks(parent_task)

        child_tasks = Task.objects.filter(parent_task=parent_task).order_by('start_date')
        for i, child in enumerate(child_tasks, start=1):
            expected_date = start + relativedelta(months=i)
            self.assertEqual(child.start_date.date(), expected_date.date())


    def test_short_month_does_not_shift_following_occurrences(self) -> None:
        from datetime import datetime, timezone as tz

        from app.task.services import create_recurring_tasks

        for frequency, start, interval, expected in (
            ('monthly', (2026, 12, 29), 1, [(2027, 1, 29), (2027, 2, 28), (2027, 3, 29)]),
            ('monthly', (2028, 1, 31), 1, [(2028, 2, 29), (2028, 3, 31), (2028, 4, 30)]),
            ('monthly', (2026, 12, 31), 2, [(2027, 2, 28), (2027, 4, 30), (2027, 6, 30)]),
            ('yearly', (2028, 2, 29), 2, [(2030, 2, 28), (2032, 2, 29)]),
        ):
            with self.subTest(start=start, frequency=frequency, interval=interval):
                parent = Task.objects.create(
                    user=self.user, title='月末の予定', frequency=frequency,
                    repeat_interval=interval, repeat_count=len(expected),
                    start_date=datetime(*start, 10, tzinfo=tz.utc),
                    end_date=datetime(*start, 11, tzinfo=tz.utc),
                )
                create_recurring_tasks(parent)
                children = Task.objects.filter(parent_task=parent).order_by('start_date')
                self.assertEqual(
                    list(children.values_list('start_date', 'end_date')),
                    [(datetime(*d, 10, tzinfo=tz.utc), datetime(*d, 11, tzinfo=tz.utc)) for d in expected],
                )


class TaskFormEdgeCaseTest(TestCase):
    """タスクフォームのエッジケーステスト"""

    def setUp(self) -> None:
        self.user = UserFactory()

    def test_end_date_before_start_date_invalid(self) -> None:
        """終了日時が開始日時より前の場合が無効であることをテスト"""
        form = TaskForm(
            user=self.user,
            data={
                'title': 'テストタスク',
                'priority': 'medium',
                'status': 'not_started',
                'start_date': (timezone.now() + timedelta(days=1)).date(),
                'start_time': '10:00',
                'end_date': timezone.now().date(),
                'end_time': '09:00',
                'all_day': False,
                'frequency': '',
                'repeat_interval': 1,
            }
        )
        self.assertFalse(form.is_valid())

    def test_all_day_task_time_set_correctly(self) -> None:
        """終日タスクの時刻が00:00〜23:59に正しく設定されるテスト"""
        form = TaskForm(
            user=self.user,
            data={
                'title': '終日タスク',
                'priority': 'medium',
                'status': 'not_started',
                'start_date': timezone.now().date(),
                'end_date': timezone.now().date(),
                'all_day': True,
                'frequency': '',
                'repeat_interval': 1,
            }
        )
        self.assertTrue(form.is_valid())
        cleaned_data = form.cleaned_data

        # 開始時刻が00:00に設定されていることを確認
        self.assertEqual(cleaned_data['start_date'].time().hour, 0)
        self.assertEqual(cleaned_data['start_date'].time().minute, 0)

        # 終了時刻が23:59に設定されていることを確認
        self.assertEqual(cleaned_data['end_date'].time().hour, 23)
        self.assertEqual(cleaned_data['end_date'].time().minute, 59)

    def test_recurring_task_without_interval_invalid(self) -> None:
        """繰り返しタスクで間隔なしが無効であることをテスト"""
        form = TaskForm(
            user=self.user,
            data={
                'title': '繰り返しタスク',
                'frequency': 'daily',
                'repeat_interval': '',
                'repeat_count': 5,
                'priority': 'medium',
                'status': 'not_started',
            }
        )
        self.assertFalse(form.is_valid())


class TempTaskBoardViewTest(TestCase):
    """一時タスクボードビューのテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.client = Client()

    def test_board_view_requires_login(self) -> None:
        """未ログイン時はリダイレクトされることを確認"""
        response = self.client.get(reverse('temp_task_board'))
        self.assertNotEqual(response.status_code, 200)
        self.assertIn(response.status_code, [301, 302])

    def test_board_view_accessible_when_logged_in(self) -> None:
        """ログイン時にボード画面が表示されることを確認"""
        self.client.force_login(self.user)
        response = self.client.get(reverse('temp_task_board'))
        self.assertEqual(response.status_code, 200)

    def test_board_view_uses_correct_template(self) -> None:
        """正しいテンプレートが使用されることを確認"""
        self.client.force_login(self.user)
        response = self.client.get(reverse('temp_task_board'))
        self.assertTemplateUsed(response, 'app/task/board.html')


class TempTaskApiTest(TestCase):
    """一時タスク API のテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.other_user = UserFactory()
        self.client = Client()

    def test_api_requires_login(self) -> None:
        """未ログイン時はリダイレクトされることを確認"""
        response = self.client.get(reverse('temp_task_api'))
        self.assertIn(response.status_code, [301, 302])

    def test_get_tasks_returns_empty_list(self) -> None:
        """タスクなし時に空リストが返ることを確認"""
        self.client.force_login(self.user)
        response = self.client.get(reverse('temp_task_api'))
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertEqual(data['tasks'], [])

    def test_create_task(self) -> None:
        """タスク作成APIのテスト"""
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('temp_task_api'),
            data=json.dumps({'title': 'テストタスク', 'status': 'todo'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201)
        data = json.loads(response.content)
        self.assertEqual(data['title'], 'テストタスク')
        self.assertEqual(data['status'], 'todo')
        self.assertTrue(TempTaskItem.objects.filter(user=self.user, title='テストタスク').exists())

    def test_create_task_invalid_status(self) -> None:
        """不正なステータスで作成失敗することを確認"""
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('temp_task_api'),
            data=json.dumps({'title': 'タスク', 'status': 'invalid'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

    def test_create_task_empty_title(self) -> None:
        """空タイトルで作成失敗することを確認"""
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('temp_task_api'),
            data=json.dumps({'title': '', 'status': 'todo'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

    def test_get_tasks_returns_only_own_tasks(self) -> None:
        """自分のタスクのみ返ることを確認"""
        TempTaskItem.objects.create(user=self.user, title='自分のタスク', status='todo')
        TempTaskItem.objects.create(user=self.other_user, title='他人のタスク', status='todo')

        self.client.force_login(self.user)
        response = self.client.get(reverse('temp_task_api'))
        data = json.loads(response.content)
        self.assertEqual(len(data['tasks']), 1)
        self.assertEqual(data['tasks'][0]['title'], '自分のタスク')

    def test_update_task(self) -> None:
        """タスク更新APIのテスト"""
        task = TempTaskItem.objects.create(user=self.user, title='元のタイトル', status='todo')
        self.client.force_login(self.user)
        response = self.client.put(
            reverse('temp_task_detail_api', args=[task.id]),
            data=json.dumps({'title': '新しいタイトル', 'status': 'doing'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        task.refresh_from_db()
        self.assertEqual(task.title, '新しいタイトル')
        self.assertEqual(task.status, 'doing')

    def test_update_other_users_task_returns_404(self) -> None:
        """他人のタスクを更新できないことを確認"""
        task = TempTaskItem.objects.create(user=self.other_user, title='他人のタスク', status='todo')
        self.client.force_login(self.user)
        response = self.client.put(
            reverse('temp_task_detail_api', args=[task.id]),
            data=json.dumps({'title': '書き換え'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 404)

    def test_delete_task(self) -> None:
        """タスク削除APIのテスト"""
        task = TempTaskItem.objects.create(user=self.user, title='削除するタスク', status='todo')
        self.client.force_login(self.user)
        response = self.client.delete(reverse('temp_task_detail_api', args=[task.id]))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(TempTaskItem.objects.filter(id=task.id).exists())

    def test_clear_all_tasks(self) -> None:
        """全削除APIのテスト"""
        TempTaskItem.objects.create(user=self.user, title='タスク1', status='todo')
        TempTaskItem.objects.create(user=self.user, title='タスク2', status='doing')
        TempTaskItem.objects.create(user=self.other_user, title='他人のタスク', status='todo')

        self.client.force_login(self.user)
        response = self.client.delete(reverse('temp_task_clear_api'))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(TempTaskItem.objects.filter(user=self.user).exists())
        # 他人のタスクは削除されない
        self.assertTrue(TempTaskItem.objects.filter(user=self.other_user).exists())


class TempTaskSetApiTest(TestCase):
    """一時タスクセット API のテスト"""

    def setUp(self) -> None:
        self.user = UserFactory()
        self.other_user = UserFactory()
        self.client = Client()

    def test_sets_api_requires_login(self) -> None:
        """未ログイン時はリダイレクトされることを確認"""
        response = self.client.get(reverse('temp_task_sets_api'))
        self.assertIn(response.status_code, [301, 302])

    def test_get_sets_creates_default_on_empty(self) -> None:
        """セットがない場合にデフォルトセットが自動作成される"""
        self.client.force_login(self.user)
        response = self.client.get(reverse('temp_task_sets_api'))
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertEqual(len(data['sets']), 1)
        self.assertEqual(data['sets'][0]['name'], 'デフォルト')

    def test_get_sets_assigns_unset_tasks_to_default(self) -> None:
        """既存の未割り当てタスクがデフォルトセットへ移される"""
        task = TempTaskItem.objects.create(user=self.user, title='既存タスク', status='todo')
        self.assertIsNone(task.task_set)

        self.client.force_login(self.user)
        self.client.get(reverse('temp_task_sets_api'))

        task.refresh_from_db()
        self.assertIsNotNone(task.task_set)

    def test_create_set(self) -> None:
        """セット作成APIのテスト"""
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('temp_task_sets_api'),
            data=json.dumps({'name': '仕事用'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201)
        data = json.loads(response.content)
        self.assertEqual(data['name'], '仕事用')
        self.assertTrue(TempTaskSet.objects.filter(user=self.user, name='仕事用').exists())

    def test_create_set_empty_name_fails(self) -> None:
        """空名のセット作成は失敗する"""
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('temp_task_sets_api'),
            data=json.dumps({'name': ''}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

    def test_rename_set(self) -> None:
        """セットリネームAPIのテスト"""
        task_set = TempTaskSet.objects.create(user=self.user, name='元の名前')
        self.client.force_login(self.user)
        response = self.client.put(
            reverse('temp_task_set_detail_api', args=[task_set.id]),
            data=json.dumps({'name': '新しい名前'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        task_set.refresh_from_db()
        self.assertEqual(task_set.name, '新しい名前')

    def test_delete_set(self) -> None:
        """セット削除APIのテスト（2セット以上ある場合）"""
        s1 = TempTaskSet.objects.create(user=self.user, name='セット1')
        s2 = TempTaskSet.objects.create(user=self.user, name='セット2')
        self.client.force_login(self.user)
        response = self.client.delete(reverse('temp_task_set_detail_api', args=[s2.id]))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(TempTaskSet.objects.filter(id=s2.id).exists())
        self.assertTrue(TempTaskSet.objects.filter(id=s1.id).exists())

    def test_delete_last_set_fails(self) -> None:
        """最後の1セットは削除できない"""
        task_set = TempTaskSet.objects.create(user=self.user, name='唯一のセット')
        self.client.force_login(self.user)
        response = self.client.delete(reverse('temp_task_set_detail_api', args=[task_set.id]))
        self.assertEqual(response.status_code, 400)
        self.assertTrue(TempTaskSet.objects.filter(id=task_set.id).exists())

    def test_tasks_filtered_by_set(self) -> None:
        """set_idでタスクがフィルタリングされる"""
        s1 = TempTaskSet.objects.create(user=self.user, name='セット1')
        s2 = TempTaskSet.objects.create(user=self.user, name='セット2')
        TempTaskItem.objects.create(user=self.user, task_set=s1, title='セット1のタスク', status='todo')
        TempTaskItem.objects.create(user=self.user, task_set=s2, title='セット2のタスク', status='todo')

        self.client.force_login(self.user)
        response = self.client.get(reverse('temp_task_api') + f'?set_id={s1.id}')
        data = json.loads(response.content)
        self.assertEqual(len(data['tasks']), 1)
        self.assertEqual(data['tasks'][0]['title'], 'セット1のタスク')
