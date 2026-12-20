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

    def _four_calls_with_a_jump(self):
        """Three calls, then the wall clock jumps 61 s - past the end of any 60 s window."""
        now = 1_000_000.0
        results = []
        with mock.patch.object(time, 'time', side_effect=lambda: now):
            for _ in range(3):
                results.append(self._limited())
            now += 61
            results.append(self._limited())
        return results

    def test_moving_clock_lets_the_fourth_call_through(self):
        # control: without the freeze the jump starts a new window and resets the count
        self.assertEqual(self._four_calls_with_a_jump(), [False, False, False, False])

    def test_frozen_clock_keeps_all_calls_in_one_window(self):
        with frozen_ratelimit_clock(at=1_000_000.0):
            results = self._four_calls_with_a_jump()
        self.assertEqual(results, [False, False, False, True])

    def test_only_the_ratelimit_module_is_patched(self):
        with frozen_ratelimit_clock(at=5.0) as now:
            self.assertEqual(now, 5.0)
            self.assertEqual(ratelimit_core.time.time(), 5.0)
            self.assertGreater(time.time(), 5.0)
        self.assertIs(ratelimit_core.time, time)
