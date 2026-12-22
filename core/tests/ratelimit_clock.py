"""Hold django-ratelimit's clock still in tests that count requests up to a limit.

django-ratelimit counts in fixed windows: a window ends at a point derived from
the wall clock and the cache key (django_ratelimit.core._get_window). A test
that makes N allowed calls and expects call N+1 to be refused fails whenever
those calls straddle the end of a window - the count starts again in the new
window and call N+1 is allowed. That happened in CI on
test_mcp_protocol.test_tool_rate_limit_is_tool_error.

Inside frozen_ratelimit_clock() django-ratelimit sees one fixed time, so every
call lands in the same window. Nothing else in the process is affected: only
the module's own `time` name is replaced.

Use as a context manager or a decorator:

    with frozen_ratelimit_clock():
        ...

    @frozen_ratelimit_clock()
    def test_x(self): ...

or for a whole TestCase: self.enterContext(frozen_ratelimit_clock()) in setUp.
"""
import time
import types
from contextlib import contextmanager
from unittest import mock

from django_ratelimit import core as ratelimit_core


@contextmanager
def frozen_ratelimit_clock(at=None):
    now = time.time() if at is None else at
    with mock.patch.object(ratelimit_core, 'time', types.SimpleNamespace(time=lambda: now)):
        yield now
