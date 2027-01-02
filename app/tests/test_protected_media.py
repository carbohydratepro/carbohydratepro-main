"""非公開ファイルの配信制御の検証。"""

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.http import FileResponse
from django.test import Client, TestCase, override_settings

from app.cooking.models import CookingDish
from tests.factories import UserFactory
from tests.storage import temporary_storage


class ProtectedMediaTest(TestCase):
    """非公開画像の配信制御を検証する。"""

    def setUp(self) -> None:
        media_directory = self.enterContext(temporary_storage())
        self.settings_override = override_settings(
            MEDIA_ROOT=media_directory,
            DEBUG=True,
        )
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.client = Client()
        self.user = UserFactory()
        self.other_user = UserFactory()

    def _save_file(self, path: str) -> None:
        default_storage.save(path, ContentFile(b"private-image"))

    def test_cooking_photo_requires_its_owner(self) -> None:
        """料理写真を所有者だけに返す。"""
        path = f"cooking/{self.user.pk}/dish.jpg"
        self._save_file(path)
        CookingDish.objects.create(user=self.user, title="料理", photo_1=path)

        anonymous_response = self.client.get(f"/media/{path}")
        self.client.force_login(self.other_user)
        other_response = self.client.get(f"/media/{path}")
        self.client.force_login(self.user)
        owner_response = self.client.get(f"/media/{path}")

        self.assertEqual(anonymous_response.status_code, 302)
        self.assertEqual(other_response.status_code, 404)
        self.assertEqual(owner_response.status_code, 200)
        if not isinstance(owner_response, FileResponse):
            self.fail("所有者にファイルが返されませんでした。")
        self.assertEqual(b"".join(owner_response), b"private-image")
        self.assertEqual(owner_response["Cache-Control"], "private, no-store")

    def test_avatar_requires_its_owner(self) -> None:
        """アバターを所有者だけに返す。"""
        path = "account_avatars/private.png"
        self._save_file(path)
        self.user.avatar = path
        self.user.save(update_fields=["avatar"])

        self.client.force_login(self.other_user)
        self.assertEqual(self.client.get(f"/media/{path}").status_code, 404)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(f"/media/{path}").status_code, 200)

    def test_production_response_uses_internal_nginx_redirect(self) -> None:
        """本番用の配信には内部転送を使う。"""
        path = f"cooking/{self.user.pk}/dish.jpg"
        self._save_file(path)
        CookingDish.objects.create(user=self.user, title="料理", photo_1=path)
        self.client.force_login(self.user)

        with override_settings(DEBUG=False):
            response = self.client.get(f"/media/{path}")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Accel-Redirect"], f"/_protected_media/{path}")

    def test_unknown_media_and_traversal_are_not_served(self) -> None:
        """不明なファイルと配信範囲外のパスを拒否する。"""
        self.client.force_login(self.user)
        self.assertEqual(self.client.get("/media/other/file.txt").status_code, 404)
        self.assertEqual(self.client.get("/media/cooking/../secret.txt").status_code, 404)
