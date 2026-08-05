from django.contrib.auth.models import User
from django.test import TestCase

from auditlog.models import LogEntry
from core.models import SiteSettings, Transcription


class NotesModelTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('nuser', 'n@example.com', 'pw')

    def test_is_ephemeral_defaults_false(self):
        t = Transcription.objects.create(owner=self.user)
        self.assertFalse(t.is_ephemeral)

    def test_note_retention_hours_default(self):
        self.assertEqual(SiteSettings.get().note_retention_hours, 24)

    def test_auditlog_excludes_transcript_content(self):
        t = Transcription.objects.create(owner=self.user)
        t.complete(text='secret transcript', segments=[{'text': 'secret transcript'}])
        entries = LogEntry.objects.get_for_object(t)
        for e in entries:
            self.assertNotIn('text', e.changes_dict)
            self.assertNotIn('segments', e.changes_dict)
