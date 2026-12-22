"""Fixtures shared by the sharing tests."""
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase

from accounts.models import Organization
from core.models import AIToolResult, MediaFile, Share, SiteSettings, Tag, Transcription

SECRET = 'Strictly confidential transcript.'
SUMMARY_SECRET = 'Strictly confidential summary.'


class SharingTestCase(TestCase):
    """owner shares one transcription; viewer / editor / stranger are in the same organization."""

    def setUp(self):
        cache.clear()
        self.site = SiteSettings.get()
        self.site.sharing_enabled = True
        self.site.sharing_max_role = 'editor'
        self.site.sharing_recipient_lookup = 'exact'
        self.site.save()
        self.org = Organization.get_default()
        self.owner = self.make_user('owner', 'Olga', 'Owner')
        self.viewer = self.make_user('viewer', 'Viktor', 'Viewer')
        self.editor = self.make_user('editor', 'Eva', 'Editor')
        self.stranger = self.make_user('stranger', 'Standa', 'Stranger')
        self.media = MediaFile.objects.create(
            owner=self.owner, file='uploads/owner.mp3', original_filename='owner.mp3',
            mime_type='audio/mpeg', file_size=1024, duration_seconds=60)
        self.t = Transcription.objects.create(
            owner=self.owner, media_file=self.media, status=Transcription.Status.COMPLETED,
            title='Board meeting', text=SECRET,
            segments=[
                {'start': 0.0, 'end': 1.0, 'text': SECRET, 'speaker': 'SPEAKER_00'},
                {'start': 1.0, 'end': 2.0, 'text': 'Second.', 'speaker': 'SPEAKER_01'},
            ])
        self.summary = AIToolResult.objects.create(
            transcription=self.t, tool_type=AIToolResult.ToolType.SUMMARY,
            result={'status': 'completed', 'text': SUMMARY_SECRET}, llm_provider='ollama')
        self.tag = Tag.objects.create(name='owner-tag', owner=self.owner)
        self.t.tags.add(self.tag)
        self.viewer_share = Share.objects.create(
            transcription=self.t, recipient=self.viewer, role='viewer', created_by=self.owner)
        self.editor_share = Share.objects.create(
            transcription=self.t, recipient=self.editor, role='editor', created_by=self.owner)

    def make_user(self, name, first='', last='', organization='default', **extra):
        user = User.objects.create_user(
            name, f'{name}@example.com', f'pw-{name}-123', first_name=first, last_name=last, **extra)
        if organization == 'default':
            organization = self.org
        user.profile.organization = organization
        user.profile.save(update_fields=['organization'])
        return user

    def login(self, user):
        self.client.logout()
        self.assertTrue(self.client.login(username=user.username, password=f'pw-{user.username}-123'))
