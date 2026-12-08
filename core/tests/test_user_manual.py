"""User manual view: static MkDocs build served at /manual/ in two languages."""
import tempfile
from pathlib import Path

from django.contrib.auth.models import User
from django.test import TestCase, override_settings


class UserManualViewTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name) / 'user_manual'
        (root / 'en').mkdir(parents=True)
        (root / 'index.html').write_text('cesky uvod', encoding='utf-8')
        (root / 'record.html').write_text('cesky zaznam', encoding='utf-8')
        (root / 'en' / 'index.html').write_text('english home', encoding='utf-8')
        (root / 'en' / 'record.html').write_text('english record', encoding='utf-8')
        static_root = Path(cls._tmp.name) / 'static_root'
        static_root.mkdir()
        cls._settings = override_settings(
            STATICFILES_DIRS=[cls._tmp.name],
            STATIC_ROOT=str(static_root),
        )
        cls._settings.enable()

    @classmethod
    def tearDownClass(cls):
        cls._settings.disable()
        cls._tmp.cleanup()
        super().tearDownClass()

    def _body(self, response):
        return b''.join(response.streaming_content).decode('utf-8')

    def test_root_serves_czech_manual_for_czech_visitor(self):
        response = self.client.get('/manual/', headers={'accept-language': 'cs'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._body(response), 'cesky uvod')

    def test_root_redirects_english_visitor_to_english_manual(self):
        response = self.client.get('/manual/', headers={'accept-language': 'en'})
        self.assertRedirects(
            response, '/manual/en/index.html', fetch_redirect_response=False
        )

    def test_root_follows_language_saved_in_profile(self):
        user = User.objects.create_user('reader', password='x')
        user.profile.language = 'en'
        user.profile.save()
        self.client.force_login(user)
        response = self.client.get('/manual/', headers={'accept-language': 'cs'})
        self.assertRedirects(
            response, '/manual/en/index.html', fetch_redirect_response=False
        )

    def test_explicit_czech_page_is_never_redirected(self):
        # The language switcher in the English manual links to ../index.html.
        for path in ('/manual/index.html', '/manual/record.html'):
            response = self.client.get(path, headers={'accept-language': 'en'})
            self.assertEqual(response.status_code, 200, path)
            self.assertIn('cesky', self._body(response))

    def test_english_pages_are_served(self):
        response = self.client.get('/manual/en/record.html')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._body(response), 'english record')

    def test_directory_path_serves_its_index(self):
        response = self.client.get('/manual/en/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._body(response), 'english home')

    def test_root_stays_czech_when_english_build_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'user_manual'
            root.mkdir()
            (root / 'index.html').write_text('jen cesky', encoding='utf-8')
            with override_settings(STATICFILES_DIRS=[tmp]):
                response = self.client.get(
                    '/manual/', headers={'accept-language': 'en'}
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self._body(response), 'jen cesky')

    def test_missing_page_and_traversal_return_404(self):
        self.assertEqual(self.client.get('/manual/nope.html').status_code, 404)
        self.assertEqual(self.client.get('/manual/../manage.py').status_code, 404)
        self.assertEqual(
            self.client.get('/manual/en/%2e%2e/%2e%2e/manage.py').status_code, 404
        )
