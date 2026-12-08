"""Deployed version: resolution order, footer and the About page."""
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from core import version

CHANGELOG_RELEASED = """# Changelog

## [Unreleased]

## [0.6.0] - 2026-12-08

### Added

- Something
"""

CHANGELOG_AHEAD = """# Changelog

## [Unreleased]

### Added

- A change that is not released yet

## [0.6.0] - 2026-12-08

- Something
"""


class VersionBase(SimpleTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        version.get_version.cache_clear()
        self.addCleanup(version.get_version.cache_clear)
        patcher = mock.patch.dict('os.environ', {}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        import os
        os.environ.pop('APP_VERSION', None)

    def write(self, name, text):
        (self.base / name).write_text(text, encoding='utf-8')

    def no_git(self):
        return mock.patch('core.version.subprocess.run', side_effect=OSError('no git'))

    def git(self, out, code=0):
        return mock.patch('core.version.subprocess.run',
                          return_value=mock.Mock(returncode=code, stdout=out))


class ResolutionTest(VersionBase):
    def test_build_argument_wins(self):
        self.write('VERSION', 'v0.5.0')
        with mock.patch.dict('os.environ', {'APP_VERSION': 'v0.6.0-3-gabc1234'}), self.git('v9.9.9'):
            info = version.get_version(self.base)
        self.assertEqual(info['full'], 'v0.6.0-3-gabc1234')
        self.assertEqual(info['tag'], 'v0.6.0')
        self.assertEqual(info['ahead'], 3)
        self.assertEqual(info['commit'], 'abc1234')
        self.assertEqual(info['label'], 'v0.6.0+3')
        self.assertFalse(info['is_release'])

    def test_exact_tag_is_a_release(self):
        self.write('CHANGELOG.md', CHANGELOG_RELEASED)
        with mock.patch.dict('os.environ', {'APP_VERSION': 'v0.6.0'}):
            info = version.get_version(self.base)
        self.assertEqual(info['label'], 'v0.6.0')
        self.assertTrue(info['is_release'])
        self.assertEqual(info['ahead'], 0)
        self.assertEqual(info['commit'], '')
        self.assertEqual(str(info['release_date']), '2026-12-08')

    def test_version_file_from_git_archive(self):
        self.write('VERSION', 'v0.6.0-1-g0123abc\n')
        with self.git('v9.9.9'):
            info = version.get_version(self.base)
        self.assertEqual(info['label'], 'v0.6.0+1')

    def test_unsubstituted_version_file_falls_through_to_git(self):
        self.write('VERSION', '$Format:%(describe:tags)$\n')
        with self.git('v0.6.0-12-gdeadbee\n'):
            info = version.get_version(self.base)
        self.assertEqual(info['label'], 'v0.6.0+12')
        self.assertEqual(info['commit'], 'deadbee')

    def test_unsafe_values_are_ignored(self):
        self.write('CHANGELOG.md', CHANGELOG_RELEASED)
        with mock.patch.dict('os.environ', {'APP_VERSION': '<script>alert(1)</script>'}), self.no_git():
            info = version.get_version(self.base)
        self.assertEqual(info['label'], 'v0.6.0')

    def test_changelog_fallback_released(self):
        self.write('CHANGELOG.md', CHANGELOG_RELEASED)
        with self.no_git():
            info = version.get_version(self.base)
        self.assertEqual(info['label'], 'v0.6.0')
        self.assertTrue(info['is_release'])
        self.assertIsNone(info['ahead'])
        self.assertEqual(info['source'], 'changelog')

    def test_changelog_fallback_with_unreleased_changes(self):
        self.write('CHANGELOG.md', CHANGELOG_AHEAD)
        with self.no_git():
            info = version.get_version(self.base)
        self.assertEqual(info['label'], 'v0.6.0+dev')
        self.assertFalse(info['is_release'])
        self.assertEqual(info['tag'], 'v0.6.0')

    def test_bare_commit_uses_the_changelog_for_the_release(self):
        self.write('CHANGELOG.md', CHANGELOG_AHEAD)
        with self.git('0123abc\n'):
            info = version.get_version(self.base)
        self.assertEqual(info['label'], 'v0.6.0+dev')
        self.assertEqual(info['commit'], '0123abc')
        self.assertEqual(info['full'], '0123abc')

    def test_nothing_known(self):
        with self.git('', code=128):
            info = version.get_version(self.base)
        self.assertEqual(info['label'], 'dev')
        self.assertEqual(info['tag'], '')
        self.assertFalse(info['is_release'])

    def test_release_date_only_for_the_matching_release(self):
        self.write('CHANGELOG.md', CHANGELOG_RELEASED)
        with mock.patch.dict('os.environ', {'APP_VERSION': 'v0.5.0-2-gabc1234'}):
            info = version.get_version(self.base)
        self.assertIsNone(info['release_date'])

    def test_repository_changelog_is_parseable(self):
        from django.conf import settings
        release = version.latest_release(settings.BASE_DIR)
        self.assertIsNotNone(release)
        self.assertRegex(release['version'], r'^\d+\.\d+\.\d+')


FAKE = {
    'full': 'v0.6.0-3-gabc1234', 'tag': 'v0.6.0', 'ahead': 3, 'commit': 'abc1234',
    'label': 'v0.6.0+3', 'is_release': False, 'release_date': None, 'source': 'build',
}


class PagesTest(TestCase):
    def setUp(self):
        patcher = mock.patch('core.context_processors.get_version', return_value=dict(FAKE))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.user = User.objects.create_user('ver', 'ver@example.com', 'pw')

    def login(self):
        self.client.force_login(self.user, backend='django.contrib.auth.backends.ModelBackend')

    def test_login_page_shows_no_version(self):
        response = self.client.get(reverse('accounts:login'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'v0.6.0')
        self.assertNotContains(response, 'abc1234')
        self.assertNotContains(response, reverse('core:about'))

    def test_about_requires_login(self):
        response = self.client.get(reverse('core:about'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('accounts:login'), response['Location'])

    def test_footer_for_a_signed_in_user_links_to_about(self):
        self.login()
        response = self.client.get(reverse('core:about'))
        self.assertContains(response, 'InkScriptio v0.6.0+3')
        self.assertContains(response, 'href="%s"' % reverse('core:about'))

    def test_about_shows_the_full_version(self):
        self.login()
        response = self.client.get(reverse('core:about'))
        self.assertContains(response, 'v0.6.0-3-gabc1234')
        self.assertContains(response, 'abc1234')
        self.assertContains(response, 'data-version-state="ahead"')

    def test_about_says_when_the_release_itself_is_deployed(self):
        import datetime
        self.login()
        released = dict(FAKE, full='v0.6.0', ahead=0, commit='', label='v0.6.0',
                        is_release=True, release_date=datetime.date(2026, 12, 8))
        with mock.patch('core.context_processors.get_version', return_value=released):
            response = self.client.get(reverse('core:about'))
        self.assertContains(response, 'data-version-state="release"')
        self.assertNotContains(response, 'data-version-state="ahead"')
