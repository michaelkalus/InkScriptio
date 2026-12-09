"""Cache backend selection: in-process by default, Redis when CACHE_URL is set."""
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from inkscriptio.cache_config import cache_settings

LOCMEM = 'django.core.cache.backends.locmem.LocMemCache'
REDIS = 'django.core.cache.backends.redis.RedisCache'


class CacheSettingsTest(SimpleTestCase):
    def test_without_url_the_cache_stays_in_process(self):
        for url in ('', None, '   '):
            self.assertEqual(cache_settings(url)['default']['BACKEND'], LOCMEM)

    def test_redis_url_selects_the_redis_backend(self):
        for url in ('redis://redis:6379/1', 'rediss://cache.example:6380/0', 'unix:///run/redis.sock?db=1'):
            default = cache_settings(url)['default']
            self.assertEqual(default['BACKEND'], REDIS)
            self.assertEqual(default['LOCATION'], url)
            self.assertEqual(default['KEY_PREFIX'], 'inkscriptio')

    def test_surrounding_whitespace_is_ignored(self):
        self.assertEqual(cache_settings(' redis://redis:6379/1 ')['default']['LOCATION'], 'redis://redis:6379/1')

    def test_tests_never_share_a_redis_cache(self):
        # Rate-limit counters left in a shared cache would leak between test runs
        self.assertEqual(cache_settings('redis://redis:6379/1', testing=True)['default']['BACKEND'], LOCMEM)

    def test_unknown_scheme_is_a_configuration_error(self):
        with self.assertRaises(ImproperlyConfigured) as raised:
            cache_settings('memcached://cache:11211')
        self.assertIn('CACHE_URL', str(raised.exception))

    def test_error_does_not_echo_credentials(self):
        with self.assertRaises(ImproperlyConfigured) as raised:
            cache_settings('http://user:s3cret@cache:1234')
        self.assertNotIn('s3cret', str(raised.exception))

    def test_project_settings_use_the_helper(self):
        from django.conf import settings
        self.assertEqual(settings.CACHES['default']['BACKEND'], LOCMEM)
