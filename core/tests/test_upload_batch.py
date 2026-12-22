"""Queued (multi-file) uploads: JSON answers, rate limit, retry keys, page markup."""
import re
import shutil
import tempfile
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import MediaFile, Tag, Transcription
from core.upload_defaults import resolve_quick_upload_defaults

PARAKEET = Transcription.WhisperModel.PARAKEET
BATCH = {'HTTP_X_UPLOAD_BATCH': '1'}
VALID = {'valid': True, 'mime_type': 'audio/mpeg'}
NOT_MEDIA = {'valid': False, 'error': 'Not media', 'mime_type': 'application/pdf'}
MEDIA_ROOT = tempfile.mkdtemp(prefix='inkscriptio-test-media-')


def tearDownModule():
    shutil.rmtree(MEDIA_ROOT, ignore_errors=True)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class BatchUploadBase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('batch', 'batch@example.com', 'pw')
        profile = self.user.profile
        profile.default_model = PARAKEET
        profile.default_strategy = Transcription.Strategy.LOCAL
        profile.save()
        self.client.login(username='batch', password='pw')
        defaults = resolve_quick_upload_defaults(self.user)
        self.data = {
            'language': defaults['language'],
            'processing_strategy': defaults['strategy'],
            'whisper_model': defaults['model'],
        }
        self.validate = self._patch('core.utils.validate_content_is_media', return_value=VALID)
        self._patch('core.transcription_policy.is_whisper_model_available', return_value=True)
        self.delay = self._patch('core.tasks.transcribe_audio.delay', return_value=mock.Mock(id='task-1'))
        self._patch('core.views.subprocess.run', return_value=mock.Mock(returncode=0, stdout='12.0\n'))

    def _patch(self, target, **kwargs):
        patcher = mock.patch(target, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def audio(self, name='a.mp3'):
        return SimpleUploadedFile(name, b'ID3' + b'\x00' * 64, content_type='audio/mpeg')

    def post_upload(self, extra=None, **headers):
        data = {**self.data, 'file': self.audio(), **(extra or {})}
        return self.client.post(reverse('core:upload'), data, **headers)

    def post_file(self, **headers):
        return self.client.post(reverse('core:file_upload'), {'file': self.audio()}, **headers)


class UploadBatchTest(BatchUploadBase):
    def test_upload_batch_success_returns_json(self):
        r = self.post_upload(**BATCH)
        self.assertEqual(r.status_code, 200)
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual(r.json(), {
            'ok': True, 'id': str(t.id), 'filename': 'a.mp3',
            'detail_url': reverse('core:transcription_detail', kwargs={'pk': t.id}),
        })
        self.assertNotIn('HX-Redirect', r)
        self.assertEqual(list(get_messages(r.wsgi_request)), [])
        self.assertEqual(self.delay.call_count, 1)

    def test_upload_batch_applies_same_tags_to_each_file(self):
        for _ in range(2):
            r = self.post_upload({'tags': 'porada, klient'}, **BATCH)
            self.assertEqual(r.status_code, 200)
        self.assertEqual(Tag.objects.filter(owner=self.user).count(), 2)
        for t in Transcription.objects.filter(owner=self.user):
            self.assertEqual(sorted(t.tags.values_list('name', flat=True)), ['klient', 'porada'])

    def test_upload_batch_wrong_content_is_invalid_file(self):
        self.validate.return_value = NOT_MEDIA
        r = self.post_upload(**BATCH)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json(), {'ok': False, 'code': 'invalid_file', 'error': 'Not media'})
        self.assertFalse(Transcription.objects.exists())

    def test_upload_batch_form_error_is_invalid(self):
        r = self.client.post(reverse('core:upload'), self.data, **BATCH)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['code'], 'invalid')
        self.assertFalse(r.json()['ok'])

    def test_upload_htmx_single_file_unchanged(self):
        r = self.post_upload(HTTP_HX_REQUEST='true')
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual(r['HX-Redirect'], reverse('core:transcription_detail', kwargs={'pk': t.id}))

    def test_upload_same_key_twice_creates_one_transcription(self):
        headers = {**BATCH, 'HTTP_X_UPLOAD_KEY': 'key-1'}
        first = self.post_upload(**headers)
        second = self.post_upload(**headers)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.json(), second.json())
        self.assertEqual(Transcription.objects.count(), 1)
        self.assertEqual(self.delay.call_count, 1)

    def test_upload_key_is_freed_after_an_error(self):
        headers = {**BATCH, 'HTTP_X_UPLOAD_KEY': 'key-2'}
        self.validate.return_value = NOT_MEDIA
        self.assertEqual(self.post_upload(**headers).status_code, 400)
        self.validate.return_value = VALID
        self.assertEqual(self.post_upload(**headers).status_code, 200)
        self.assertEqual(Transcription.objects.count(), 1)

    def test_upload_key_in_progress_answers_409(self):
        cache.add(f'upload-key:{self.user.pk}:key-3', 'pending', 3600)
        r = self.post_upload(**{**BATCH, 'HTTP_X_UPLOAD_KEY': 'key-3'})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()['code'], 'in_progress')
        self.assertFalse(Transcription.objects.exists())

    def test_pending_key_expires_sooner_than_a_stored_answer(self):
        with mock.patch('core.views.cache.add', wraps=cache.add) as add, \
                mock.patch('core.views.cache.set', wraps=cache.set) as store:
            self.post_upload(**{**BATCH, 'HTTP_X_UPLOAD_KEY': 'key-6'})
        self.assertEqual(add.call_args.args[2], 300)
        self.assertEqual(store.call_args.args[2], 3600)

    def test_upload_key_of_another_user_does_not_collide(self):
        cache.add('upload-key:999999:key-4', 'pending', 3600)
        r = self.post_upload(**{**BATCH, 'HTTP_X_UPLOAD_KEY': 'key-4'})
        self.assertEqual(r.status_code, 200)


    def test_dispatch_failure_leaves_no_record_and_can_be_retried(self):
        headers = {**BATCH, 'HTTP_X_UPLOAD_KEY': 'key-7'}
        self.delay.side_effect = RuntimeError('broker down')
        r = self.post_upload(**headers)
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()['code'], 'unavailable')
        self.assertNotIn('broker down', r.json()['error'])
        self.assertFalse(Transcription.objects.exists())
        self.assertFalse(MediaFile.objects.exists())
        self.delay.side_effect = None
        self.assertEqual(self.post_upload(**headers).status_code, 200)
        self.assertEqual(Transcription.objects.count(), 1)

    def test_dispatch_failure_in_the_htmx_path_shows_an_error(self):
        self.delay.side_effect = RuntimeError('broker down')
        r = self.post_upload(HTTP_HX_REQUEST='true')
        self.assertNotIn('HX-Redirect', r)
        self.assertContains(r, 'could not be queued')
        self.assertFalse(Transcription.objects.exists())
        self.assertFalse(MediaFile.objects.exists())

    def test_several_files_in_one_request_are_refused(self):
        data = {**self.data, 'file': [self.audio('a.mp3'), self.audio('b.mp3')]}
        r = self.client.post(reverse('core:upload'), data, HTTP_HX_REQUEST='true')
        self.assertContains(r, 'one file per request')
        self.assertFalse(MediaFile.objects.exists())
        data = {**self.data, 'file': [self.audio('a.mp3'), self.audio('b.mp3')]}
        r = self.client.post(reverse('core:upload'), data, **BATCH)
        self.assertEqual((r.status_code, r.json()['code']), (400, 'invalid'))
        self.assertFalse(MediaFile.objects.exists())

class FileUploadBatchTest(BatchUploadBase):
    def test_file_upload_batch_success_returns_json(self):
        r = self.post_file(**BATCH)
        self.assertEqual(r.status_code, 200)
        media = MediaFile.objects.get(owner=self.user)
        self.assertEqual(r.json(), {'ok': True, 'id': str(media.id), 'filename': 'a.mp3'})
        self.assertNotIn('HX-Redirect', r)
        self.assertEqual(list(get_messages(r.wsgi_request)), [])

    def test_file_upload_batch_wrong_content_is_invalid_file(self):
        self.validate.return_value = NOT_MEDIA
        r = self.post_file(**BATCH)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json(), {'ok': False, 'code': 'invalid_file', 'error': 'Not media'})
        self.assertFalse(MediaFile.objects.exists())

    def test_file_upload_batch_missing_file_is_invalid(self):
        r = self.client.post(reverse('core:file_upload'), {}, **BATCH)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['code'], 'invalid')

    def test_file_upload_htmx_unchanged(self):
        r = self.post_file(HTTP_HX_REQUEST='true')
        self.assertEqual(r['HX-Redirect'], '/files/')

    def test_file_upload_same_key_twice_creates_one_file(self):
        headers = {**BATCH, 'HTTP_X_UPLOAD_KEY': 'key-5'}
        first = self.post_file(**headers)
        second = self.post_file(**headers)
        self.assertEqual(first.json(), second.json())
        self.assertEqual(MediaFile.objects.count(), 1)


    def test_several_files_in_one_request_are_refused(self):
        files = lambda: {'file': [self.audio('a.mp3'), self.audio('b.mp3')]}
        r = self.client.post(reverse('core:file_upload'), files(), HTTP_HX_REQUEST='true')
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, 'one file per request', status_code=400)
        r = self.client.post(reverse('core:file_upload'), files(), **BATCH)
        self.assertEqual((r.status_code, r.json()['code']), (400, 'invalid'))
        self.assertFalse(MediaFile.objects.exists())

class UploadRateLimitTest(BatchUploadBase):
    def test_upload_rate_default_is_30_per_hour(self):
        self.assertEqual(settings.RATELIMIT_UPLOAD_RATE, '30/h')

    def test_rate_limited_batch_requests_get_json_429(self):
        with mock.patch('django_ratelimit.decorators.is_ratelimited', return_value=True):
            for r in (self.post_upload(**BATCH), self.post_file(**BATCH)):
                self.assertEqual(r.status_code, 429)
                self.assertEqual(r['Content-Type'], 'application/json')
                self.assertEqual(r.json()['code'], 'rate_limited')
                self.assertFalse(r.json()['ok'])
        self.assertFalse(MediaFile.objects.exists())

    def test_rate_limited_plain_request_keeps_the_html_page(self):
        with mock.patch('django_ratelimit.decorators.is_ratelimited', return_value=True):
            r = self.post_upload()
        self.assertEqual(r.status_code, 429)
        self.assertTrue(r['Content-Type'].startswith('text/html'))

    def test_extract_audio_keeps_its_own_limit(self):
        import inspect
        from core import views
        source = inspect.getsource(views)
        decorator = re.search(r"@ratelimit\(([^\n]*)\)\n@login_required\n@require_POST\ndef file_extract_audio", source)
        self.assertIsNotNone(decorator)
        self.assertIn("RATELIMIT_EXTRACT_RATE", decorator.group(1))
        self.assertNotIn("RATELIMIT_UPLOAD_RATE", decorator.group(1))
        self.assertEqual(settings.RATELIMIT_EXTRACT_RATE, '10/h')


class UploadQueuePartialTest(TestCase):
    def render(self):
        from django.template.loader import render_to_string
        from django.test import RequestFactory
        request = RequestFactory().get('/')
        request.csp_nonce = 'test-nonce'
        return render_to_string('core/partials/upload_queue.html', request=request)

    def test_queue_partial_renders_limits_and_strings(self):
        html = self.render()
        self.assertIn('id="upload-queue"', html)
        self.assertIn('data-max-files="10"', html)
        self.assertIn('data-i18n-retry="Try again"', html)
        self.assertIn('data-i18n-too-many="You can upload at most {max} files at once."', html)
        self.assertRegex(html, r'<script src="[^"]*js/upload_queue\.[^"]*" nonce="test-nonce" defer>')
        self.assertIn('data-queue-list', html)
        self.assertIn('data-queue-continue', html)

    def test_queue_partial_limits_and_accessibility(self):
        html = self.render()
        self.assertIn('data-max-bytes="524288000"', html)
        self.assertIn('data-i18n-retry-all="Try all again"', html)
        self.assertIn('data-queue-retry-all', html)
        root = re.search(r'<div id="upload-queue"[^>]*>', html).group(0)
        self.assertNotIn('aria-live', root)
        self.assertRegex(html, r'<p data-queue-heading[^>]*tabindex="-1"[^>]*aria-live="polite"')

    @override_settings(UPLOAD_MAX_FILE_MB=0)
    def test_queue_partial_without_a_size_limit(self):
        self.assertIn('data-max-bytes="0"', self.render())

    def test_queue_strings_are_translated_to_czech(self):
        from django.utils import translation
        with translation.override('cs'):
            html = self.render()
        for english in ('Try again', 'Waiting', 'Done', 'Upload failed.', 'The file is too large.',
                        'Hourly upload limit reached. Try again later.', '{count} files selected',
                        'You can upload at most {max} files at once.', 'Continue'):
            self.assertNotIn(english, html)
        self.assertIn('data-i18n-retry="Zkusit znovu"', html)
        self.assertIn('data-i18n-signed-out="Byli jste', html)
        self.assertIn('{max}', html)


class MultiFilePagesTest(BatchUploadBase):
    def test_upload_form_accepts_several_files(self):
        html = self.client.get(reverse('core:upload')).content.decode()
        self.assertRegex(html, r'<input[^>]*id="id_file"[^>]*\bmultiple\b')
        self.assertIn('id="upload-queue"', html)
        self.assertIn(f'data-after-url="{reverse("core:transcription_list")}"', html)
        # The queue (with its retry and continue buttons) must stay outside the locked form
        self.assertLess(html.index('id="upload-queue"'), html.index('id="upload-form"'))

    def test_files_page_accepts_several_files(self):
        html = self.client.get(reverse('core:files_list')).content.decode()
        self.assertRegex(html, r'<input[^>]*type="file"[^>]*name="file"[^>]*\bmultiple\b')
        self.assertIn('id="upload-queue"', html)
        self.assertIn(f'data-after-url="{reverse("core:files_list")}"', html)
        self.assertLess(html.index('id="upload-queue"'), html.index('id="file-upload-form"'))


class MediaValidationMessageTest(TestCase):
    def test_wrong_type_message_is_translated(self):
        from django.utils import translation
        from core.utils import validate_content_is_media
        pdf = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'
        english = validate_content_is_media(pdf)
        self.assertFalse(english['valid'])
        self.assertIn('is not supported', str(english['error']))
        with translation.override('cs'):
            czech = str(validate_content_is_media(pdf)['error'])
        self.assertNotIn('is not supported', czech)
        self.assertIn('application/pdf', czech)
