from django.test import TestCase
from unittest.mock import patch, MagicMock
from core.ollama_utils import generate_summary_with_ollama


class OllamaLanguageTest(TestCase):
    @patch('core.ollama_utils.requests.post')
    def test_czech_language_instruction(self, mock_post):
        """Test that Czech language adds Czech instruction to system prompt."""
        mock_response = MagicMock()
        mock_response.json.return_value = {
            'choices': [{'message': {'content': 'Shrnut\u00ed textu.'}}],
            'usage': {'total_tokens': 100}
        }
        mock_response.raise_for_status = MagicMock()
        mock_post.return_value = mock_response

        generate_summary_with_ollama(
            text='Testovac\u00ed text.',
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
        self.assertIn('\u010de\u0161tina', system_content)
        self.assertIn('Transkripce k sumarizaci', user_content)

    @patch('core.ollama_utils.requests.post')
    def test_english_language_instruction(self, mock_post):
        """Test that English language adds English instruction to system prompt."""
        mock_response = MagicMock()
        mock_response.json.return_value = {
            'choices': [{'message': {'content': 'Summary of text.'}}],
            'usage': {'total_tokens': 100}
        }
        mock_response.raise_for_status = MagicMock()
        mock_post.return_value = mock_response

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
        mock_response = MagicMock()
        mock_response.json.return_value = {
            'choices': [{'message': {'content': 'Text.'}}],
            'usage': {'total_tokens': 50}
        }
        mock_response.raise_for_status = MagicMock()
        mock_post.return_value = mock_response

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
