from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from app.expenses.models import Category, PaymentMethod, Transaction
from app.habit.models import Habit, HabitRecord
from app.memo.models import Memo
from app.shopping.models import ShoppingItem
from app.task.models import Task, TempTaskItem
from tests.factories import UserFactory


class LifeTest(TestCase):
    def setUp(self):
        self.user, self.other = UserFactory(), UserFactory()
        self.client.force_login(self.user)
        self.url = reverse('life_action')

    def post(self, op, **fields):
        return self.client.post(self.url, {'op': op, 'owner': self.user.pk, **fields})

    def test_guard(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(self.post('search', q='abc', owner=self.other.pk).status_code, 409)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        self.assertEqual(csrf.post(self.url, {'op': 'search'}).status_code, 403)
        self.client.logout()
        self.assertEqual(self.post('search', q='abc').status_code, 302)

    def test_create_search_and_isolation(self):
        for kind in ['todo', 'task', 'memo', 'shopping']:
            self.assertEqual(self.post('create', title='検証用', kind=kind).status_code, 200)
        ShoppingItem.objects.create(user=self.other, title='検証用秘密', frequency='one_time')
        result = self.post('search', q='検証用')
        self.assertIn('no-store', result['Cache-Control'])
        self.assertEqual(len(result.json()['results']), 4)
        self.assertNotIn('秘密', str(result.json()))
        self.assertEqual(self.post('create', kind='shopping', title=' ').status_code, 400)

    def test_finance_owner(self):
        pay = PaymentMethod.objects.create(user=self.user, name='現金')
        cat = Category.objects.create(user=self.other, name='食事')
        values = dict(kind='expense', title='昼', category=cat.pk, payment=pay.pk, amount=500)
        self.assertEqual(self.post('create', **values).status_code, 400)
        self.assertFalse(Transaction.objects.filter(user=self.user).exists())
        values['category'] = Category.objects.create(user=self.user, name='食事').pk
        self.assertEqual(self.post('create', **values).status_code, 200)

    def test_mark_and_restore(self):
        for who in [self.other, self.user]:
            items = {'habit': Habit.objects.create(user=who, title='散歩'),
                     'task': Task.objects.create(user=who, title='会議', start_date=timezone.now()),
                     'shopping': ShoppingItem.objects.create(user=who, title='卵', frequency='one_time')}
            for kind, obj in items.items():
                mark = dict(kind=kind, day=timezone.localdate().isoformat(), id=obj.pk)
                self.assertEqual(self.post('mark', **mark, done=1).status_code, 200 if who == self.user else 404)
                if who == self.user:
                    self.post('mark', **mark, done=1)
                    self.post('mark', **mark, done=0)
            self.assertFalse(HabitRecord.objects.filter(habit=items['habit']).exists())
            self.assertFalse(ShoppingItem.objects.get(pk=items['shopping'].pk).is_checked)
            self.assertEqual(Task.objects.get(pk=items['task'].pk).status, 'not_started')

    def test_receipt_rejects_duplicate_and_other_account(self):
        item = ShoppingItem.objects.create(user=self.user, title='卵', is_checked=True, frequency='one_time')
        alien = ShoppingItem.objects.create(user=self.other, title='豆', is_checked=True, frequency='one_time')
        url = reverse('life_link', args=['receipt'])
        data = {'owner': self.user.pk, 'items': [item.pk, alien.pk], 'total': 120, 'purpose': '食品',
                'category': Category.objects.create(user=self.user, name='食').pk,
                'payment': PaymentMethod.objects.create(user=self.user, name='財布').pk}
        self.client.post(url, data)
        self.assertFalse(Transaction.objects.filter(user=self.user).exists())
        data['items'] = [item.pk]
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.client.post(url, data)
        self.assertEqual(Transaction.objects.get(user=self.user).amount, 120)

    def test_ingredient_and_schedule(self):
        from app.models import CookingDish
        dish = CookingDish.objects.create(user=self.user, title='丼', ingredients='卵\n米')
        url = reverse('life_from', args=['ingredients', dish.pk])
        for _ in range(2):
            self.client.post(url, {'owner': self.user.pk, 'lines': ['卵']})
        self.assertEqual(ShoppingItem.objects.filter(user=self.user).count(), 1)
        todo = TempTaskItem.objects.create(user=self.user, title='外出')
        plan = reverse('life_link', args=['schedule'])
        for _ in range(2):
            self.client.post(plan, {'owner': self.user.pk, 'todo': todo.pk, 'day': '2027-01-01'})
        self.assertEqual(Task.objects.filter(user=self.user, title='外出').count(), 1)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_home_customization_is_account_bound(self):
        from app.life.preferences import CARDS
        from app.models import HomePreference
        url = reverse('life_appearance')
        data = {'owner': self.user.pk, 'theme': 'dark', 'order': list(reversed(CARDS)), 'show': ['tasks', 'memos']}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(HomePreference.objects.get(user=self.user).cards, ['memos', 'tasks'])
        home = self.client.get(reverse('dashboard'))
        self.assertContains(home, 'data-life-theme="dark"')
        self.assertNotContains(home, 'dashboard-totals')
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(url, data).status_code, 409)
        self.assertContains(self.client.get(reverse('dashboard')), 'dashboard-totals')
        self.client.post(url, {**data, 'owner': self.other.pk, 'theme': 'bad'})
        self.assertFalse(HomePreference.objects.filter(user=self.other).exists())

    def test_retry_is_session_bound_and_idempotent(self):
        from uuid import uuid4
        from app.life.delivery import session_scope
        from app.models import DeliveryReceipt
        request = self.client.get(reverse('dashboard')).wsgi_request
        args = {'kind': 'shopping', 'title': '大根', 'submission': str(uuid4()),
                'binding': session_scope(request, 'binding')}
        self.assertEqual(self.post('create', **{**args, 'binding': 'wrong'}).status_code, 409)
        self.assertEqual(self.post('create', **{**args, 'title': ''}).status_code, 400)
        self.assertFalse(DeliveryReceipt.objects.filter(user=self.user).exists())
        self.assertEqual(self.post('create', **args).status_code, 200)
        self.assertTrue(self.post('create', **args).json()['replayed'])
        self.assertEqual(ShoppingItem.objects.filter(user=self.user).count(), 1)
        self.client.logout()
        self.client.force_login(self.user)
        self.assertEqual(self.post('create', **args).status_code, 409)
