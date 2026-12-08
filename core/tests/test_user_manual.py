"""Manual view: static MkDocs build served at /manual/ in two languages."""
import tempfile
from pathlib import Path

from django.contrib.auth.models import User
from django.test import TestCase, override_settings


def _page(root, relative, text):
    target = root / relative / 'index.html'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding='utf-8')


class UserManualViewTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name) / 'user_manual'
        _page(root, '', 'cesky uvod')
        _page(root, 'user', 'cesky prehled')
        _page(root, 'user/record', 'cesky zaznam')
        _page(root, 'admin/installation', 'ceska instalace')
        _page(root, 'en', 'english home')
        _page(root, 'en/user', 'english overview')
        _page(root, 'en/user/record', 'english record')
        (root / 'assets').mkdir()
        (root / 'assets' / 'site.css').write_text('body{}', encoding='utf-8')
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

    def _get(self, path, language='cs'):
        return self.client.get(path, headers={'accept-language': language})

    def test_root_serves_czech_manual_for_czech_visitor(self):
        response = self._get('/manual/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._body(response), 'cesky uvod')

    def test_root_redirects_english_visitor_to_english_manual(self):
        response = self._get('/manual/', 'en')
        self.assertRedirects(response, '/manual/en/', fetch_redirect_response=False)

    def test_root_follows_language_saved_in_profile(self):
        user = User.objects.create_user('reader', password='x')
        user.profile.language = 'en'
        user.profile.save()
        self.client.force_login(user)
        response = self._get('/manual/')
        self.assertRedirects(response, '/manual/en/', fetch_redirect_response=False)

    def test_explicit_czech_page_is_never_redirected(self):
        # The language switcher in the English manual links to the Czech page.
        response = self._get('/manual/user/record/', 'en')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._body(response), 'cesky zaznam')

    def test_english_and_admin_pages_are_served(self):
        self.assertEqual(self._body(self._get('/manual/en/user/record/')), 'english record')
        self.assertEqual(self._body(self._get('/manual/en/')), 'english home')
        self.assertEqual(
            self._body(self._get('/manual/admin/installation/')), 'ceska instalace'
        )

    def test_directory_without_trailing_slash_redirects(self):
        response = self._get('/manual/user/record')
        self.assertRedirects(
            response, '/manual/user/record/', status_code=301,
            fetch_redirect_response=False,
        )

    def test_files_are_served_with_their_content_type(self):
        response = self._get('/manual/assets/site.css')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/css')

    def test_addresses_from_before_the_split_redirect(self):
        cases = {
            '/manual/record.html': '/manual/user/record/',
            '/manual/en/record.html': '/manual/en/user/record/',
        }
        for old, new in cases.items():
            response = self._get(old)
            self.assertRedirects(
                response, new, status_code=301, fetch_redirect_response=False,
                msg_prefix=old,
            )

    def test_old_home_address_still_opens_the_manual(self):
        self.assertEqual(self._body(self._get('/manual/index.html')), 'cesky uvod')
        self.assertEqual(self._body(self._get('/manual/en/index.html')), 'english home')

    def test_root_stays_czech_when_english_build_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            _page(Path(tmp) / 'user_manual', '', 'jen cesky')
            with override_settings(STATICFILES_DIRS=[tmp]):
                response = self._get('/manual/', 'en')
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self._body(response), 'jen cesky')

    def test_missing_page_and_traversal_return_404(self):
        self.assertEqual(self._get('/manual/nope.html').status_code, 404)
        self.assertEqual(self._get('/manual/nope/').status_code, 404)
        self.assertEqual(self._get('/manual/../manage.py').status_code, 404)
        self.assertEqual(
            self._get('/manual/en/%2e%2e/%2e%2e/manage.py').status_code, 404
        )
