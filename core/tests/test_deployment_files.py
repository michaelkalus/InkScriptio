"""Deployment files: line endings (Git for Windows) and the model cache in compose."""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase


class LineEndingsTest(SimpleTestCase):
    def test_gitattributes_keeps_lf_on_every_platform(self):
        path = Path(settings.BASE_DIR) / '.gitattributes'
        lines = [line.split() for line in path.read_text(encoding='utf-8').splitlines()]
        self.assertIn(['*', 'text=auto', 'eol=lf'], lines)


class ComposeCacheTest(SimpleTestCase):
    def test_celery_local_keeps_alignment_models_in_the_shared_volume(self):
        text = (Path(settings.BASE_DIR) / 'docker-compose.yml').read_text(encoding='utf-8')
        service = text.split('\n  celery-local:\n')[1].split('\n  celery-summary:\n')[0]
        self.assertIn('HF_HUB_CACHE: ${HF_HUB_CACHE:-/app/models/pyannote}', service)
        self.assertIn('/models/pyannote:/app/models/pyannote', service)
