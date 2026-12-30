"""A clone made with Git for Windows must keep LF, or the containers do not start."""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase


class LineEndingsTest(SimpleTestCase):
    def test_gitattributes_keeps_lf_on_every_platform(self):
        path = Path(settings.BASE_DIR) / '.gitattributes'
        lines = [line.split() for line in path.read_text(encoding='utf-8').splitlines()]
        self.assertIn(['*', 'text=auto', 'eol=lf'], lines)
