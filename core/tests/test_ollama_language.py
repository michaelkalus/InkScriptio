from django.test import TestCase
from unittest.mock import patch, MagicMock
from core.ollama_utils import generate_summary_with_ollama


def _make_streaming_response(text, total_tokens=100):
    """Create a mock streaming response for Ollama."""
    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()
    lines = []
    for char in text:
        lines.append(f'data: {{"choices":[{{"delta":{{"content":"{char}"}}}}]}}')
    lines.append(f'data: {{"choices":[{{"delta":{{}}}}],"usage":{{"total_tokens":{total_tokens}}}}}')
    lines.append('data: [DONE]')
    mock_response.iter_lines.return_value = iter(lines)
    return mock_response


class OllamaLanguageTest(TestCase):
    @patch('core.ollama_utils.requests.post')
    def test_czech_language_instruction(self, mock_post):
        """Test that Czech language adds Czech instruction to system prompt."""
        mock_post.return_value = _make_streaming_response('Shrnutí textu.', total_tokens=100)

        generate_summary_with_ollama(
            text='Testovací text.',
            template_prompt='Summarize this.',
            model_name='test-model',
            base_url='http://localhost:11434/v1',
            language='cs'
        )

        call_kwargs = mock_post.call_args
        payload = call_kwargs[1]['json']
        system_content = payload['messages'][0]['content']
        user_content = payload['messages'][1]['content']

        self.assertIn('Czech', system_content)
        self.assertIn('čeština', system_content)
        self.assertIn('Transkripce k sumarizaci', user_content)

    @patch('core.ollama_utils.requests.post')
    def test_english_language_instruction(self, mock_post):
        """Test that English language adds English instruction to system prompt."""
        mock_post.return_value = _make_streaming_response('Summary of text.', total_tokens=100)

        generate_summary_with_ollama(
            text='Test text.',
            template_prompt='Summarize this.',
            model_name='test-model',
            base_url='http://localhost:11434/v1',
            language='en'
        )

        call_kwargs = mock_post.call_args
        payload = call_kwargs[1]['json']
        system_content = payload['messages'][0]['content']
        user_content = payload['messages'][1]['content']

        self.assertIn('English', system_content)
        self.assertIn('Transcript to summarize', user_content)

    @patch('core.ollama_utils.requests.post')
    def test_default_language_is_czech(self, mock_post):
        """Test that default language falls back to Czech."""
        mock_post.return_value = _make_streaming_response('Text.', total_tokens=50)

        generate_summary_with_ollama(
            text='Text.',
            template_prompt='Summarize.',
            model_name='model',
            base_url='http://localhost:11434/v1'
        )

        call_kwargs = mock_post.call_args
        payload = call_kwargs[1]['json']
        system_content = payload['messages'][0]['content']

        self.assertIn('Czech', system_content)

    @patch('core.ollama_utils.requests.post')
    def test_streaming_returns_correct_text(self, mock_post):
        """Test that streaming mode correctly assembles the response text."""
        mock_post.return_value = _make_streaming_response('Hello world.', total_tokens=50)

        result = generate_summary_with_ollama(
            text='Test text.',
            template_prompt='Summarize.',
            model_name='model',
            base_url='http://localhost:11434/v1'
        )

        self.assertEqual(result['text'], 'Hello world.')
        self.assertEqual(result['tokens'], 50)
        self.assertEqual(result['model'], 'model')

    @patch('core.ollama_utils.redis_lib')
    @patch('core.ollama_utils.requests.post')
    def test_streaming_updates_redis_progress(self, mock_post, mock_redis_module):
        """Test that streaming mode updates progress in Redis."""
        mock_post.return_value = _make_streaming_response('Hello world.', total_tokens=50)

        mock_redis = MagicMock()
        mock_redis_module.from_url.return_value = mock_redis

        with self.settings(CELERY_BROKER_URL='redis://localhost:6379/0'):
            result = generate_summary_with_ollama(
                text='Test text for summary.',
                template_prompt='Summarize.',
                model_name='model',
                base_url='http://localhost:11434/v1',
                progress_key='summary_progress:test-123'
            )

        self.assertEqual(result['text'], 'Hello world.')
        mock_redis.setex.assert_called()
        mock_redis.delete.assert_called_once_with('summary_progress:test-123')
