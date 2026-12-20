"""The frozen django-ratelimit clock keeps every call of a test in one window."""
import time
from unittest import mock

from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, override_settings
from django_ratelimit import core as ratelimit_core
from django_ratelimit.core import is_ratelimited

from core.tests.ratelimit_clock import frozen_ratelimit_clock


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                                       'LOCATION': 'ratelimit-clock-test'}},
                   RATELIMIT_USE_CACHE='default')
class FrozenRatelimitClockTest(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def _window_end(self, key, period=60):
        return ratelimit_core._get_window(key, period)

    def _limited(self):
        request = RequestFactory().get('/', REMOTE_ADDR='192.0.2.10')
        return is_ratelimited(request, group='clock-test', key='ip', rate='3/m', increment=True)

    def test_window_does_not_move_while_frozen(self):
        with frozen_ratelimit_clock(at=1_000_000.0):
            first = self._window_end('k')
            with mock.patch.object(time, 'time', return_value=9_000_000.0):
                self.assertEqual(self._window_end('k'), first)

    def test_calls_across_a_window_end_still_reach_the_limit(self):
        # Start one second before the window of this key ends: with a moving clock
        # the fourth call would fall into the next window and be allowed.
        with frozen_ratelimit_clock(at=0):
            end = self._window_end(b'probe')
        with frozen_ratelimit_clock(at=end - 1):
            results = [self._limited() for _ in range(4)]
        self.assertEqual(results, [False, False, False, True])

    def test_only_the_ratelimit_module_is_patched(self):
        with frozen_ratelimit_clock(at=5.0) as now:
            self.assertEqual(now, 5.0)
            self.assertEqual(ratelimit_core.time.time(), 5.0)
            self.assertGreater(time.time(), 5.0)
        self.assertIs(ratelimit_core.time, time)
