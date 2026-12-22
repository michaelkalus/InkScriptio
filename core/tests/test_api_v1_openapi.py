import json
import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase

from accounts.models import ApiKey
from core.api_v1 import urls as v1_urls
from core.models import SiteSettings

User = get_user_model()

POST_ROUTES = {'api_v1_search', 'api_v1_recordings'}
SPEC_FILE = Path(v1_urls.__file__).with_name('openapi.json')


def _openapi_path(route):
    return '/api/v1/' + re.sub(r'<[^:>]+:(\w+)>', r'{\1}', route)


class ApiV1OpenApiTests(TestCase):
    def setUp(self):
        cache.clear()
        site = SiteSettings.get()
        site.api_enabled = True
        site.save()
        user = User.objects.create_user('jdoe', 'j@example.com', 'x')
        self.key, self.plain = ApiKey.create_key(user, 'k', scopes=['upload'])

    def test_every_v1_route_documented(self):
        spec = json.loads(SPEC_FILE.read_text())
        self.assertTrue(spec['openapi'].startswith('3.1'))
        for pattern in v1_urls.urlpatterns:
            path = _openapi_path(str(pattern.pattern))
            method = 'post' if pattern.name in POST_ROUTES else 'get'
            self.assertIn(path, spec['paths'], pattern.name)
            self.assertIn(method, spec['paths'][path], pattern.name)
        self.assertEqual(
            spec['components']['securitySchemes']['bearerAuth']['scheme'], 'bearer')

    def test_no_undocumented_paths(self):
        spec = json.loads(SPEC_FILE.read_text())
        routes = {_openapi_path(str(p.pattern)) for p in v1_urls.urlpatterns}
        self.assertEqual(set(spec['paths']), routes)

    def test_openapi_requires_key(self):
        self.assertEqual(self.client.get('/api/v1/openapi.json').status_code, 401)

    def test_openapi_served_with_any_scope(self):
        resp = self.client.get(
            '/api/v1/openapi.json', HTTP_AUTHORIZATION=f'Bearer {self.plain}')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), json.loads(SPEC_FILE.read_text()))
