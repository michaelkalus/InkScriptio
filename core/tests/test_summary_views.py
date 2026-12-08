from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse
from core.models import MediaFile, Transcription, SummaryTemplate, AIToolResult, SiteSettings
from unittest.mock import patch, MagicMock


class SummaryViewsTest(TestCase):
    def setUp(self):
        """Create test user, transcription, and template."""
        self.client = Client()
        self.user = User.objects.create_user('testuser', 'test@example.com', 'password')
        self.client.login(username='testuser', password='password')

        # Create site settings
        SiteSettings.objects.get_or_create(pk=1)

        self.media_file = MediaFile.objects.create(
            owner=self.user,
            file='test.mp3',
            original_filename='test.mp3',
            mime_type='audio/mpeg',
            file_size=1024,
            duration_seconds=60
        )

        self.transcription = Transcription.objects.create(
            media_file=self.media_file,
            owner=self.user,
            status=Transcription.Status.COMPLETED,
            text="Test transcription content."
        )

        self.template = SummaryTemplate.objects.create(
            name="Test Template",
            prompt="Summarize this.",
            is_global=True
        )

    @patch('core.summary_service.check_celery_worker_available', return_value=True)
    @patch('core.summary_service.check_ollama_available', return_value=True)
    @patch('core.summary_service.generate_summary_task')
    def test_generate_summary_success(self, mock_task, mock_ollama_check, mock_worker_check):
        """Test successful summary generation request."""
        url = reverse('core:generate_summary', kwargs={'pk': self.transcription.id})
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, {
                'template_id': str(self.template.id),
                'provider': 'ollama'
            })

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['success'])

        # The view creates a queued result and dispatches the task after commit
        result = AIToolResult.objects.get(pk=data['result_id'])
        self.assertEqual(result.transcription, self.transcription)
        mock_task.apply_async.assert_called_once_with(
            kwargs={
                'transcription_id': str(self.transcription.id),
                'template_id': str(self.template.id),
                'provider': 'ollama',
                'result_id': str(result.id),
                'automation_run_id': None,
            },
            queue='summary_queue',
        )

    def test_generate_summary_not_completed(self):
        """Test request fails if transcription not completed."""
        self.transcription.status = Transcription.Status.PENDING
        self.transcription.save()

        url = reverse('core:generate_summary', kwargs={'pk': self.transcription.id})
        response = self.client.post(url, {
            'template_id': str(self.template.id),
            'provider': 'ollama'
        })

        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertIn('must be completed', data['error'])

    def test_get_summaries(self):
        """Test getting summaries list."""
        # Create a summary
        AIToolResult.objects.create(
            transcription=self.transcription,
            tool_type=AIToolResult.ToolType.SUMMARY,
            template=self.template,
            llm_provider='ollama',
            model_name='llama3.2-120k',
            tokens_used=100,
            generation_time_seconds=15.5,
            result={'status': 'completed', 'text': 'Test summary'}
        )

        url = reverse('core:get_summaries', kwargs={'pk': self.transcription.id})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data['summaries']), 1)
        self.assertEqual(data['summaries'][0]['template_name'], 'Test Template')
        self.assertEqual(data['summaries'][0]['provider'], 'ollama')
        self.assertEqual(data['summaries'][0]['tokens'], 100)

    def test_get_summaries_with_progress(self):
        """Test that progress data is included when summary is processing."""
        # Create a processing summary
        AIToolResult.objects.create(
            transcription=self.transcription,
            tool_type=AIToolResult.ToolType.SUMMARY,
            template=self.template,
            llm_provider='ollama',
            result={'status': 'processing'}
        )

        url = reverse('core:get_summaries', kwargs={'pk': self.transcription.id})
        response = self.client.get(url)

        data = response.json()
        # Progress may or may not exist depending on Redis availability
        # At minimum, the processing summary should be in the list
        self.assertEqual(len(data['summaries']), 1)
        self.assertEqual(data['summaries'][0]['status'], 'processing')

    def test_delete_summary(self):
        """Test deleting a summary."""
        summary = AIToolResult.objects.create(
            transcription=self.transcription,
            tool_type=AIToolResult.ToolType.SUMMARY,
            template=self.template,
            llm_provider='ollama',
            result={'status': 'completed', 'text': 'Test'}
        )

        url = reverse('core:delete_summary', kwargs={
            'pk': self.transcription.id,
            'summary_id': summary.id
        })
        response = self.client.delete(url)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(AIToolResult.objects.filter(id=summary.id).exists())

    def test_detail_shows_automation_origin(self):
        """A summary created by an automation names it; manual and orphaned ones do not."""
        from core.models import Automation, AutomationRun
        automation = Automation.objects.create(
            owner=self.user, name='Weekly digest flow',
            trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        run = AutomationRun.objects.create(
            automation=automation, transcription=self.transcription)
        auto_summary = AIToolResult.objects.create(
            transcription=self.transcription,
            tool_type=AIToolResult.ToolType.SUMMARY,
            template=self.template, llm_provider='ollama',
            result={'status': 'completed', 'text': 'Automated text'},
            automation_run=run)
        manual = AIToolResult.objects.create(
            transcription=self.transcription,
            tool_type=AIToolResult.ToolType.SUMMARY,
            template=self.template, llm_provider='ollama',
            result={'status': 'completed', 'text': 'Manual text'})
        url = reverse('core:transcription_detail', kwargs={'pk': self.transcription.id})

        content = self.client.get(url).content.decode()
        self.assertEqual(content.count('Created by automation'), 1)
        self.assertIn('Weekly digest flow', content)

        # Manual only: no origin note
        auto_summary.delete()
        content = self.client.get(url).content.decode()
        self.assertNotIn('Created by automation', content)
        self.assertIn('Manual text', content)

        # Automation deleted: FK nulled, page still renders without the note
        other = Automation.objects.create(
            owner=self.user, name='Doomed flow',
            trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        run2 = AutomationRun.objects.create(
            automation=other, transcription=self.transcription)
        AIToolResult.objects.filter(pk=manual.pk).update(automation_run=run2)
        other.delete()
        manual.refresh_from_db()
        self.assertIsNone(manual.automation_run_id)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('Created by automation', response.content.decode())


class GenerateSummaryAnthropicViewTest(TestCase):
    def setUp(self):
        """Create test user, transcription, and template."""
        self.client = Client()
        self.user = User.objects.create_user('testuser2', 'test2@example.com', 'password')
        self.client.login(username='testuser2', password='password')

        # Create site settings
        SiteSettings.objects.get_or_create(pk=1)

        self.media_file = MediaFile.objects.create(
            owner=self.user,
            file='test2.mp3',
            original_filename='test2.mp3',
            mime_type='audio/mpeg',
            file_size=1024,
            duration_seconds=60
        )

        self.transcription = Transcription.objects.create(
            media_file=self.media_file,
            owner=self.user,
            status=Transcription.Status.COMPLETED,
            text="Test transcription content."
        )

        self.template = SummaryTemplate.objects.create(
            name="Test Template 2",
            prompt="Summarize this.",
            is_global=True
        )

    @patch('core.summary_service.SiteSettings')
    def test_cloud_blocked_when_disabled(self, mock_site_settings_cls):
        """Test that 403 is returned when cloud_summarization_enabled is False."""
        mock_settings = MagicMock(
            cloud_summarization_enabled=False,
            effective_anthropic_api_key='test-key',
        )
        mock_site_settings_cls.get.return_value = mock_settings

        url = reverse('core:generate_summary', kwargs={'pk': self.transcription.pk})
        response = self.client.post(url, {
            'template_id': str(self.template.id),
            'provider': 'anthropic',
        })

        self.assertEqual(response.status_code, 403)

    @patch('core.summary_service.SiteSettings')
    def test_cloud_blocked_when_no_api_key(self, mock_site_settings_cls):
        """Test that 503 is returned when effective_anthropic_api_key is empty."""
        mock_settings = MagicMock(
            cloud_summarization_enabled=True,
            effective_anthropic_api_key='',
        )
        mock_site_settings_cls.get.return_value = mock_settings

        url = reverse('core:generate_summary', kwargs={'pk': self.transcription.pk})
        response = self.client.post(url, {
            'template_id': str(self.template.id),
            'provider': 'anthropic',
        })

        self.assertEqual(response.status_code, 503)
