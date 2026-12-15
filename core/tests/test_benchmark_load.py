"""Calculations and safety checks of scripts/benchmark_load.py (no server needed)."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts' / 'benchmark_load.py'
spec = importlib.util.spec_from_file_location('benchmark_load', SCRIPT)
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


def job(status='done', uploaded=0.0, processing=None, finished=None):
    return {'status': status, 'uploaded': uploaded, 'processing': processing,
            'finished': finished}


class CalculationTests(SimpleTestCase):
    def test_percentile_is_nearest_rank(self):
        values = list(range(1, 101))
        self.assertEqual(bench.percentile(values, 50), 50)
        self.assertEqual(bench.percentile(values, 95), 95)
        self.assertEqual(bench.percentile([7], 99), 7)
        self.assertIsNone(bench.percentile([], 50))

    def test_queue_summary(self):
        result = bench.summarize_queue([
            job(uploaded=0, processing=10, finished=110),
            job(uploaded=0, processing=110, finished=200),
            job(status='rejected', uploaded=1),
        ], duration=3600)
        self.assertEqual((result['done'], result['failed']), (2, 1))
        self.assertEqual(result['wait_max_s'], 110)
        self.assertEqual(result['total_max_s'], 200)
        self.assertEqual(result['makespan_s'], 200)
        self.assertEqual(result['audio_hours_per_hour'], 36)

    def test_job_finished_between_polls_has_no_invented_split(self):
        result = bench.summarize_queue([job(finished=3)], duration=None)
        self.assertEqual(result['total_max_s'], 3)
        self.assertIsNone(result['wait_max_s'])
        self.assertIsNone(result['processing_median_s'])
        self.assertIsNone(result['audio_hours_per_hour'])

    def test_web_summary_separates_rate_limit_from_errors(self):
        result = bench.summarize_web([
            ('list', 0.1, 200), ('list', 0.3, 200), ('status', 0.01, 429),
            ('list', 60.0, 0), ('list', 0.2, 500), ('list', 0.2, 302),
        ], seconds=2)
        self.assertEqual(result['all']['requests'], 6)
        self.assertEqual(result['all']['per_second'], 3)
        self.assertEqual(result['all']['rate_limited'], 1)
        self.assertEqual(result['all']['errors'], 3)
        self.assertEqual(result['list']['max_ms'], 300)

    def test_html_error_page_is_not_printed(self):
        self.assertEqual(bench.api_error(500, b'<!DOCTYPE html>'), 'HTTP 500')
        self.assertEqual(bench.api_error(403, b'{"error": "api disabled"}'),
                         'HTTP 403: api disabled')


class SafetyTests(SimpleTestCase):
    def run_main(self, *argv):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), \
                mock.patch.object(bench, 'http_request', side_effect=AssertionError('network')):
            code = bench.main(list(argv))
        return code, stderr.getvalue()

    def test_remote_server_needs_confirmation(self):
        code, message = self.run_main(
            'web', '--url', 'https://transcripts.example.com', '--accounts', 'x')
        self.assertEqual(code, 2)
        self.assertIn('--allow-remote', message)

    def test_more_jobs_than_the_upload_limit_is_refused_before_uploading(self):
        with mock.patch.dict(os.environ, {'INK_API_KEYS': 'one'}):
            code, message = self.run_main(
                'queue', '--url', 'http://localhost:8000', '--audio', str(SCRIPT),
                '--jobs', '21')
        self.assertEqual(code, 2)
        self.assertIn('more keys', message)
