"""Cache backend selection for settings.CACHES.

The default cache holds the rate-limit counters (django-ratelimit) and short-lived
tokens. Without CACHE_URL it lives in the memory of each process: counters are lost
on restart, are not shared between processes and the store holds 300 entries only.
With CACHE_URL the cache is kept in Redis, which the stack runs anyway for Celery.
"""
from django.core.exceptions import ImproperlyConfigured

REDIS_SCHEMES = ('redis://', 'rediss://', 'unix://')

LOCMEM_CACHE = {
    'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
    'LOCATION': 'unique-snowflake',
}


def cache_settings(cache_url, testing=False):
    """Return the CACHES dict for the given CACHE_URL (empty = in-process cache).

    Test runs always get the in-process cache, so counters never leak between runs
    through a shared Redis.
    """
    url = (cache_url or '').strip()
    if not url or testing:
        return {'default': dict(LOCMEM_CACHE)}
    if not url.startswith(REDIS_SCHEMES):
        # The value may hold a password: name the variable, not its content
        raise ImproperlyConfigured(
            'CACHE_URL must be a Redis URL (redis://, rediss:// or unix://), '
            'for example redis://redis:6379/1. Leave it empty for the in-process cache.'
        )
    return {
        'default': {
            'BACKEND': 'django.core.cache.backends.redis.RedisCache',
            'LOCATION': url,
            'KEY_PREFIX': 'inkscriptio',
        }
    }
