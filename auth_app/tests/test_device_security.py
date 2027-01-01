import re
import secrets

from django.core import mail
from django.test import TestCase, Client, override_settings
from django.urls import reverse

from auth_app.device_security import digest
from .test_account_switch import create_user


@override_settings(PRIVILEGED_MFA=True, EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class DeviceTests(TestCase):
    def setUp(self):
        self.user = create_user()
        self.client.force_login(self.user)
        self.url = reverse('device_security')
        self.key = reverse('passkey_action')
        self.home = reverse('dashboard')

    def test_revocation_is_scoped_and_enforced(self):
        other = Client()
        other.force_login(self.user)
        other.get(self.url)
        target = self.user.device_visits.get()
        self.client.get(self.url)
        self.assertEqual(self.client.post(self.url, {'owner':'0','action':'others'}).status_code, 400)
        self.client.post(self.url, {'owner':self.user.pk,'action':'revoke','id':target.pk})
        self.assertRedirects(other.get(self.home), reverse('login'), fetch_redirect_response=False)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.user.device_visits.filter(revoked=False).count(), 1)

    def test_admin_gate_and_consumable_recovery(self):
        self.user.is_staff = True
        self.user.save()
        self.assertRedirects(self.client.get(self.home), self.url)
        data = {'owner':self.user.pk}
        self.assertEqual(self.client.post(self.key, {**data, 'op':'register','password':'testpass123'}).status_code, 400)
        self.client.post(self.url, {**data, 'action':'send'})
        self.client.post(self.url, {**data, 'action':'send'})
        self.assertEqual(len(mail.outbox), 1)
        code = re.search(r'[0-9]{8}', mail.outbox[0].body)[0]
        self.client.post(self.url, {**data,'action':'enroll','code':code})
        self.assertEqual(self.client.post(self.key, {**data, 'op':'register','password':'testpass123'}).status_code, 200)
        self.assertRedirects(self.client.get(self.home), self.url)
        self.user.passkeys.create(identifier='fixture',credential=b'fixture')
        recovery = secrets.token_hex(10).upper()
        self.user.backup_codes.create(digest=digest('recovery', recovery))
        self.client.post(self.url, {**data, 'action':'recover', 'code':recovery})
        self.assertFalse(self.user.backup_codes.exists())
        self.assertEqual(self.client.get(self.home).status_code, 200)
        self.client.post(self.url, {**data, 'action':'remove', 'password':'testpass123','id':self.user.passkeys.get().pk})
        self.assertTrue(self.user.passkeys.exists())
        peer = Client()
        peer.force_login(self.user)
        peer.post(self.url, {**data, 'action':'recover','code':recovery})
        self.assertRedirects(peer.get(self.home),self.url)

    def test_csrf_and_challenge_consumption(self):
        self.assertEqual(Client(enforce_csrf_checks=True).post(self.key,{'op':'signin'}).status_code,403)
        anonymous = Client()
        self.assertEqual(anonymous.post(self.key,{'op':'signin'}).status_code,200)
        self.assertEqual(anonymous.post(self.key,{'op':'complete','response':'{}'}).status_code,400)
        self.assertNotIn('ceremony',anonymous.session)
