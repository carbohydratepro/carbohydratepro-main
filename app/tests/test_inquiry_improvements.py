"""Regression coverage for account-private inquiry, board and aggregate views."""

from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from app.models import ActivityLog, ContactMessage
from app.task.models import Task, TempTaskItem, TempTaskSet
from tests.factories import UserFactory


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class InquiryChangesTests(TestCase):
    """問い合わせの下書きと操作記録を検証する。"""

    def setUp(self) -> None:
        self.owner = UserFactory()
        self.other = UserFactory()
        self.client.force_login(self.owner)

    def test_contact_popup_ownership_status_and_draft(self) -> None:
        """本人の問い合わせの状態と下書きを確認する。"""
        url = reverse("contact")
        scope = self.client.get(url).context["draft_scope"]
        self.assertEqual(self.client.get(url).context["draft_scope"], scope)
        invalid = self.client.post(url, {"subject": "incomplete"})
        self.assertEqual(invalid.context["draft_scope"], scope)
        self.client.post(
            url,
            {"subject": "改善", "message": "<script>test</script>", "inquiry_type": "improvement"},
        )
        self.assertEqual(len(mail.outbox), 1)
        contact = ContactMessage.objects.get(user=self.owner)
        admin = UserFactory(is_superuser=True, is_staff=True)
        staff = Client()
        staff.force_login(admin)
        staff.post(reverse("manage_contact_update", args=[contact.pk]), {"status": "declined"})
        contact.refresh_from_db()
        self.assertEqual(contact.status, "declined")
        response = self.client.get(url)
        self.assertNotEqual(scope, response.context["draft_scope"])
        self.assertContains(response, "対応しない")
        self.assertContains(response, "&lt;script&gt;test&lt;/script&gt;")
        self.assertNotContains(response, "<script>test</script>")
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(url, {"q": "改善"}), "script&gt;test")
        self.assertEqual(
            self.client.get(reverse("contact_detail", args=[contact.pk])).status_code, 404
        )

    def test_copy_requires_ownership_and_keeps_source(self) -> None:
        """コピー元の所有者を確認し元データを残す。"""
        source = Task.objects.create(user=self.owner, title="見積もり")
        foreign = Task.objects.create(user=self.other, title="他人の予定")
        mine = TempTaskSet.objects.create(user=self.owner, name="仕事")
        theirs = TempTaskSet.objects.create(user=self.other, name="他人")
        url = reverse("copy_task_to_board", args=[source.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {"set_id": "bad"}).status_code, 400)
        self.assertEqual(self.client.post(url, {"set_id": theirs.pk}).status_code, 404)
        other_url = reverse("copy_task_to_board", args=[foreign.pk])
        self.assertEqual(self.client.post(other_url, {"set_id": mine.pk}).status_code, 404)
        self.assertFalse(TempTaskItem.objects.exists())
        self.assertEqual(self.client.post(url, {"set_id": mine.pk}).status_code, 201)
        task = TempTaskItem.objects.get(user=self.owner)
        self.assertEqual((task.title, task.task_set, task.status), (source.title, mine, "todo"))
        self.assertTrue(Task.objects.filter(pk=source.pk, user=self.owner).exists())
        another = TempTaskSet.objects.create(user=self.owner, name="別")
        TempTaskItem.objects.create(user=self.owner, task_set=another, title="別タスク")
        TempTaskItem.objects.create(user=self.other, task_set=theirs, title="非表示")
        data = self.client.get(reverse("temp_task_api")).json()["tasks"]
        self.assertEqual({item["task_set_id"] for item in data}, {mine.pk, another.pk})

    def test_settings_only_count_success_and_never_log_raw_urls(self) -> None:
        """成功した設定変更だけを数えURLを記録しない。"""
        url = reverse("task_settings")
        self.client.get(url, {"q": "private-query"})
        for value in ("invalid", "monday"):
            self.client.post(url, {"week_start": value, "update_week_start": "1"})
        logs = ActivityLog.objects.filter(user=self.owner, page="tasks")
        self.assertEqual(logs.filter(action="settings").count(), 1)
        self.assertEqual(logs.filter(action="view").count(), 1)
        self.assertFalse(logs.filter(route__contains="private-query").exists())
        contact = ContactMessage.objects.create(
            user=self.owner, inquiry_type="question", subject="内容", message="非公開"
        )
        self.client.get(reverse("contact_detail", args=[contact.pk]))
        self.assertIn("<int:contact_id>", ActivityLog.objects.get(page="contact").route)
        self.assertEqual(self.client.get(reverse("manage_analytics")).status_code, 403)
        self.client.force_login(UserFactory(is_superuser=True, is_staff=True))
        response = self.client.get(reverse("manage_analytics"))
        self.assertContains(response, "設定保存")
        self.assertContains(response, "tasks/settings/")
        self.assertNotContains(response, "private-query")
