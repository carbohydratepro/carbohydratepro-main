"""習慣トラッカーのモデル・ビューテスト"""

from datetime import timedelta

from django.db import IntegrityError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from app.habit import selectors
from app.habit.models import Habit, HabitRecord
from auth_app.models import CustomUser
from tests.credentials import FIXTURE_PASSWORD

User = CustomUser


class HabitModelTest(TestCase):
    """習慣の符号と一日一件の記録を検証する。"""

    def setUp(self) -> None:
        self.user = User.accounts().create_user(
            username="testuser", email="test@example.com", password=FIXTURE_PASSWORD
        )
        self.habit = Habit.objects.create(
            user=self.user,
            title="読書",
            frequency="daily",
            coefficient=1,
            is_positive=True,
        )

    def test_str(self) -> None:
        """習慣名を表示する。"""
        self.assertEqual(str(self.habit), "読書")

    def test_signed_coefficient_positive(self) -> None:
        """良い習慣の係数を加算する。"""
        self.assertEqual(self.habit.signed_coefficient, 1)

    def test_signed_coefficient_negative(self) -> None:
        """控える習慣の係数を減算する。"""
        self.habit.is_positive = False
        self.assertEqual(self.habit.signed_coefficient, -1)

    def test_color_positive(self) -> None:
        """良い習慣を緑で表示する。"""
        self.assertEqual(self.habit.color, "#28a745")

    def test_color_negative(self) -> None:
        """控える習慣を赤で表示する。"""
        self.habit.is_positive = False
        self.assertEqual(self.habit.color, "#dc3545")

    def test_habit_record_unique_together(self) -> None:
        """同じ習慣の記録は一日一件に限る。"""
        today = timezone.localdate()
        HabitRecord.objects.create(habit=self.habit, date=today)

        with self.assertRaises(IntegrityError):
            HabitRecord.objects.create(habit=self.habit, date=today)

    def test_habit_record_effective_signed_coefficient_default(self) -> None:
        """未指定の記録には習慣の係数を用いる。"""
        today = timezone.localdate()
        record = HabitRecord.objects.create(habit=self.habit, date=today)
        self.assertEqual(record.effective_signed_coefficient, 1)

    def test_habit_record_effective_signed_coefficient_override(self) -> None:
        """個別に入力した係数を優先する。"""
        today = timezone.localdate()
        record = HabitRecord.objects.create(habit=self.habit, date=today, coefficient=5)
        self.assertEqual(record.effective_signed_coefficient, 5)

    def test_habit_record_effective_signed_coefficient_negative_override(self) -> None:
        """個別係数にも習慣の符号を反映する。"""
        self.habit.is_positive = False
        self.habit.save()
        today = timezone.localdate()
        record = HabitRecord.objects.create(habit=self.habit, date=today, coefficient=3)
        self.assertEqual(record.effective_signed_coefficient, -3)


class HabitSelectorsTest(TestCase):
    """習慣の取得と日別集計を検証する。"""

    def setUp(self) -> None:
        self.user = User.accounts().create_user(
            username="testuser2", email="test2@example.com", password=FIXTURE_PASSWORD
        )
        self.habit_good = Habit.objects.create(
            user=self.user,
            title="運動",
            frequency="daily",
            coefficient=2,
            is_positive=True,
        )
        self.habit_bad = Habit.objects.create(
            user=self.user,
            title="飲酒",
            frequency="daily",
            coefficient=1,
            is_positive=False,
        )

    def test_get_habits_returns_active(self) -> None:
        """有効な習慣を一覧に含める。"""
        habits = selectors.get_habits(self.user)
        self.assertEqual(habits.count(), 2)

    def test_get_habits_excludes_inactive(self) -> None:
        """無効な習慣を一覧から除外する。"""
        self.habit_bad.is_active = False
        self.habit_bad.save()
        habits = selectors.get_habits(self.user)
        self.assertEqual(habits.count(), 1)

    def test_get_habits_frequency_order(self) -> None:
        """日 → 週 → 月 の順になること"""
        Habit.objects.create(
            user=self.user, title="月次", frequency="monthly", coefficient=1, is_positive=True
        )
        Habit.objects.create(
            user=self.user, title="週次", frequency="weekly", coefficient=1, is_positive=True
        )
        habits = list(selectors.get_habits(self.user))
        freqs = [h.frequency for h in habits]
        # daily が先頭にまとまること
        self.assertEqual(freqs[0], "daily")
        self.assertEqual(freqs[1], "daily")
        self.assertIn("weekly", freqs)
        self.assertEqual(freqs[-1], "monthly")

    def test_get_heatmap_data_accumulates_scores(self) -> None:
        """日別の点数に複数の記録を合算する。"""
        today = timezone.localdate()
        HabitRecord.objects.create(habit=self.habit_good, date=today)
        HabitRecord.objects.create(habit=self.habit_bad, date=today)
        data = selectors.get_heatmap_data(self.user, end_date=today)
        # +2 + (-1) = 1
        self.assertAlmostEqual(data[today.isoformat()], 1.0)

    def test_get_heatmap_data_score_zero_key_exists(self) -> None:
        """相殺されてスコア0でもキーが存在すること"""
        habit_neg = Habit.objects.create(
            user=self.user,
            title="相殺",
            frequency="daily",
            coefficient=2,
            is_positive=False,
        )
        today = timezone.localdate()
        HabitRecord.objects.create(habit=self.habit_good, date=today)
        HabitRecord.objects.create(habit=habit_neg, date=today)
        data = selectors.get_heatmap_data(self.user, end_date=today)
        self.assertIn(today.isoformat(), data)
        self.assertAlmostEqual(data[today.isoformat()], 0.0)

    def test_get_heatmap_data_uses_record_coefficient(self) -> None:
        """記録時に上書きした係数が使われること"""
        today = timezone.localdate()
        HabitRecord.objects.create(habit=self.habit_good, date=today, coefficient=5)
        data = selectors.get_heatmap_data(self.user, end_date=today)
        self.assertAlmostEqual(data[today.isoformat()], 5.0)

    def test_get_today_status_completed_flag(self) -> None:
        """当日の記録を達成済みとして返す。"""
        today = timezone.localdate()
        HabitRecord.objects.create(habit=self.habit_good, date=today)
        status = selectors.get_today_status(self.user, today)
        completed = {s["id"]: s["completed"] for s in status}
        self.assertTrue(completed[self.habit_good.id])
        self.assertFalse(completed[self.habit_bad.id])

    def test_get_week_data(self) -> None:
        """週の各日に記録を割り当てる。"""
        today = timezone.localdate()
        dow = today.weekday()
        week_start = today - timedelta(days=dow)
        HabitRecord.objects.create(habit=self.habit_good, date=today)
        rows = selectors.get_week_data(self.user, week_start)
        good_row = next(r for r in rows if r["id"] == self.habit_good.id)
        self.assertEqual(good_row["done_count"], 1)


class HabitViewTest(TestCase):
    """習慣の操作と日付の検証を検証する。"""

    def setUp(self) -> None:
        self.user = User.accounts().create_user(
            username="viewuser", email="view@example.com", password=FIXTURE_PASSWORD
        )
        self.user.is_email_verified = True
        self.user.save()
        self.client = Client()
        self.client.login(email="view@example.com", password=FIXTURE_PASSWORD)
        self.habit = Habit.objects.create(
            user=self.user,
            title="ジョギング",
            frequency="daily",
            coefficient=2,
            is_positive=True,
        )

    def test_dashboard_accessible(self) -> None:
        """習慣の一覧画面を開ける。"""
        resp = self.client.get(reverse("habit_dashboard"))
        self.assertEqual(resp.status_code, 200)

    def test_dashboard_with_past_date(self) -> None:
        """過去の日付で記録を確認できる。"""
        yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
        resp = self.client.get(reverse("habit_dashboard") + f"?date={yesterday}")
        self.assertEqual(resp.status_code, 200)

    def test_create_habit(self) -> None:
        """入力内容を新しい習慣として保存する。"""
        resp = self.client.post(
            reverse("create_habit"),
            {
                "title": "瞑想",
                "frequency": "daily",
                "coefficient": 1,
                "is_positive": "true",
                "weekly_goal": 0,
                "monthly_goal": 0,
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(Habit.objects.filter(title="瞑想", user=self.user).exists())

    def test_toggle_habit_creates_record(self) -> None:
        """一度目の操作で達成を記録する。"""
        today = timezone.localdate().isoformat()
        resp = self.client.post(
            reverse("toggle_habit"),
            {
                "habit_id": self.habit.id,
                "date": today,
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["completed"])
        self.assertTrue(HabitRecord.objects.filter(habit=self.habit, date=today).exists())

    def test_toggle_habit_with_coefficient_override(self) -> None:
        """達成時に指定した係数を記録する。"""
        today = timezone.localdate().isoformat()
        resp = self.client.post(
            reverse("toggle_habit"),
            {
                "habit_id": self.habit.id,
                "date": today,
                "coefficient": "5",
            },
        )
        self.assertEqual(resp.status_code, 200)
        record = HabitRecord.objects.get(habit=self.habit, date=today)
        self.assertEqual(record.coefficient, 5)

    def test_toggle_habit_deletes_record_on_second_call(self) -> None:
        """再度の操作で達成を取り消す。"""
        today = timezone.localdate().isoformat()
        self.client.post(reverse("toggle_habit"), {"habit_id": self.habit.id, "date": today})
        resp = self.client.post(reverse("toggle_habit"), {"habit_id": self.habit.id, "date": today})
        data = resp.json()
        self.assertFalse(data["completed"])
        self.assertFalse(HabitRecord.objects.filter(habit=self.habit, date=today).exists())

    def test_undo_uses_the_stored_coefficient(self) -> None:
        """取消時に異なる係数が送られても実際の加点だけを戻す。"""
        url = reverse("toggle_habit")
        payload = {"habit_id": self.habit.pk, "coefficient": "8"}
        saved = self.client.post(url, payload).json()
        undone = self.client.post(url, {**payload, "coefficient": "1"}).json()
        self.assertEqual(abs(saved["score_delta"]), 8)
        self.assertEqual(undone["score_delta"], -saved["score_delta"])
        self.assertFalse(HabitRecord.objects.filter(habit=self.habit).exists())

    def test_unknown_owner_and_malformed_ids_do_not_expose_internal_details(self) -> None:
        """他人の習慣や範囲外の識別子で登録しない。"""
        other = User.accounts().create_user(username="other", email="other@example.invalid")
        foreign = Habit.objects.create(user=other, title="他人の記録")
        for key in (foreign.pk, 2**70, "abc"):
            with self.subTest(key=key):
                response = self.client.post(reverse("toggle_habit"), {"habit_id": key})
                self.assertEqual(response.status_code, 400)
                self.assertNotIn("Habit", response.json()["error"])
        self.assertFalse(HabitRecord.objects.exists())

    def test_toggle_habit_rejects_future_date(self) -> None:
        """未来の日付には達成を記録できない。"""
        future = (timezone.localdate() + timedelta(days=1)).isoformat()
        resp = self.client.post(
            reverse("toggle_habit"), {"habit_id": self.habit.id, "date": future}
        )
        self.assertEqual(resp.status_code, 400)

    def test_habit_status_json(self) -> None:
        """指定日の達成状況を返す。"""
        today = timezone.localdate().isoformat()
        resp = self.client.get(reverse("habit_status_json") + f"?date={today}")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("status", data)

    def test_invalid_heatmap_year_falls_back_to_recent_dates(self) -> None:
        """日付に変換できない年でも画面と切り替え用の応答が一致する。"""
        recent = self.client.get(reverse("habit_heatmap_json")).json()
        for value in ("0", "-1", "10000", "9" * 40, "invalid"):
            with self.subTest(value=value):
                response = self.client.get(reverse("habit_dashboard"), {"year": value})
                self.assertEqual(response.status_code, 200)
                self.assertIsNone(response.context["selected_year"])
                reply = self.client.get(reverse("habit_heatmap_json"), {"year": value})
                self.assertEqual(reply.status_code, 200)
                self.assertEqual(reply.json(), recent)

    def test_habit_heatmap_json(self) -> None:
        """年の指定なしで日別集計を返す。"""
        resp = self.client.get(reverse("habit_heatmap_json"))
        self.assertEqual(resp.status_code, 200)

    def test_habit_heatmap_json_with_year(self) -> None:
        """指定年の日別集計を返す。"""
        resp = self.client.get(reverse("habit_heatmap_json") + "?year=2026")
        self.assertEqual(resp.status_code, 200)

    def test_delete_habit(self) -> None:
        """指定した習慣を削除する。"""
        resp = self.client.post(reverse("delete_habit", args=[self.habit.id]))
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(Habit.objects.filter(id=self.habit.id).exists())

    def test_habit_list_accessible(self) -> None:
        """習慣の管理画面を開ける。"""
        resp = self.client.get(reverse("habit_list"))
        self.assertEqual(resp.status_code, 200)

    def test_habit_status_json_old_date(self) -> None:
        """habit_status_json は過去7日より古い日付にも対応すること（週/年ビュー詳細表示のため）"""
        old_date = (timezone.localdate() - timedelta(days=30)).isoformat()
        resp = self.client.get(reverse("habit_status_json") + f"?date={old_date}")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("status", data)

    def test_habit_status_json_rejects_future_date(self) -> None:
        """未来の達成状況を要求すると拒否する。"""
        future = (timezone.localdate() + timedelta(days=1)).isoformat()
        resp = self.client.get(reverse("habit_status_json") + f"?date={future}")
        self.assertEqual(resp.status_code, 400)
