"""CSP allows script nonces and 'unsafe-eval' but not 'unsafe-inline':
inline event handler attributes (onclick=, onsubmit=, ...) are silently blocked."""
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

# whole tags, across line breaks (multi-line tags are the norm in our templates)
INLINE_HANDLER = re.compile(r'<[a-zA-Z][^>]*?\son[a-z]+\s*=', re.IGNORECASE | re.DOTALL)


class NoInlineEventHandlersTest(SimpleTestCase):
    def test_templates_have_no_inline_on_attributes(self):
        offenders = []
        for path in Path(settings.BASE_DIR, 'templates').rglob('*.html'):
            text = path.read_text(encoding='utf-8')
            for match in INLINE_HANDLER.finditer(text):
                line = text.count('\n', 0, match.start()) + 1
                offenders.append(f'{path.relative_to(settings.BASE_DIR)}:{line}')
        self.assertEqual(offenders, [], 'Inline event handlers are blocked by CSP')


class TemplateCreateToggleTest(TestCase):
    def test_create_form_uses_alpine_toggle(self):
        User.objects.create_user('tpl', password='pw')
        self.client.login(username='tpl', password='pw')
        response = self.client.get(reverse('core:template_list'))
        html = response.content.decode()
        self.assertIn('x-data="{ creating: false }"', html)
        self.assertIn('x-show="creating"', html)
        self.assertNotIn('onclick', html)
        self.assertNotIn('onsubmit', html)
        self.assertIn('js/confirm_links.', html)
