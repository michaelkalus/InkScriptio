"""Human-readable display helpers used by the UI (durations, model and strategy labels)."""
from django.test import SimpleTestCase
from django.utils import translation

from core.models import Transcription
from core.templatetags.transcription_tags import format_duration, model_label, strategy_label


class FormatDurationTest(SimpleTestCase):
    def test_sub_minute_shows_seconds_not_zero_minutes(self):
        self.assertEqual(format_duration(30), "30 s")

    def test_minutes_and_hours_unchanged(self):
        self.assertEqual(format_duration(1800), "30min")
        self.assertEqual(format_duration(3660), "1h 1m")


class LabelFilterTest(SimpleTestCase):
    def test_model_key_becomes_label(self):
        key = Transcription.WhisperModel.PARAKEET
        self.assertEqual(model_label(key), Transcription.WhisperModel(key).label)

    def test_unknown_model_key_falls_back_to_key(self):
        self.assertEqual(model_label("custom-model"), "custom-model")

    def test_strategy_key_becomes_translated_label(self):
        with translation.override("cs"):
            self.assertEqual(strategy_label("local_secure"), "Lok\u00e1ln\u011b na tomto serveru")
        with translation.override("en"):
            self.assertEqual(strategy_label("local_secure"), "Local (on this server)")


class EstimatedTimeDisplayTest(SimpleTestCase):
    def _estimate(self, seconds):
        t = Transcription()
        t.get_estimated_seconds = lambda: seconds
        return str(t.get_estimated_time_display())

    def test_minutes_with_zero_padded_seconds(self):
        self.assertEqual(self._estimate(162), "2 min 42 s")
        self.assertEqual(self._estimate(65), "1 min 05 s")

    def test_under_a_minute(self):
        self.assertEqual(self._estimate(42), "42 s")
