from django.test import TestCase
from django.contrib.auth.models import User
from core.models import MediaFile, Transcription, SummaryTemplate, AIToolResult
from core.tasks import generate_summary_task
from unittest.mock import patch, MagicMock


class SummaryTaskTest(TestCase):
    def setUp(self):
        """Create test user, media file, transcription, and template."""
        self.user = User.objects.create_user('testuser', 'test@example.com', 'password')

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
            text="This is a test transcription with some content to summarize."
        )

        self.template = SummaryTemplate.objects.create(
            name="Test Template",
            prompt="Summarize this text briefly.",
            is_global=True
        )

    @patch('core.ollama_utils.generate_summary_with_ollama')
    @patch('core.models.SiteSettings.get')
    def test_generate_summary_task_success(self, mock_settings, mock_ollama):
        """Test successful summary generation."""
        # Mock SiteSettings
        mock_settings.return_value = MagicMock(
            ollama_base_url='http://localhost:11434/v1',
            ollama_model='llama3.2-120k'
        )

        # Mock Ollama response
        mock_ollama.return_value = {
            'text': 'This is a brief summary.',
            'model': 'llama3.2-120k',
            'tokens': 50,
            'generation_time': 10.5
        }

        # Run task
        result = generate_summary_task(
            transcription_id=str(self.transcription.id),
            template_id=str(self.template.id),
            provider='ollama'
        )

        # Assertions
        self.assertTrue(result['success'])
        self.assertIn('result_id', result)
        self.assertEqual(result['tokens'], 50)

        # Check AIToolResult was created
        ai_result = AIToolResult.objects.get(id=result['result_id'])
        self.assertEqual(ai_result.tool_type, AIToolResult.ToolType.SUMMARY)
        self.assertEqual(ai_result.llm_provider, 'ollama')
        self.assertEqual(ai_result.model_name, 'llama3.2-120k')
        self.assertEqual(ai_result.tokens_used, 50)
        self.assertEqual(ai_result.result['status'], 'completed')
        self.assertIn('This is a brief summary', ai_result.result['text'])

    def test_generate_summary_task_not_completed(self):
        """Test task fails if transcription is not completed."""
        # Set transcription to pending
        self.transcription.status = Transcription.Status.PENDING
        self.transcription.save()

        # Run task and expect exception
        with self.assertRaises(ValueError) as context:
            generate_summary_task(
                transcription_id=str(self.transcription.id),
                template_id=str(self.template.id),
                provider='ollama'
            )

        self.assertIn('must be completed', str(context.exception))
