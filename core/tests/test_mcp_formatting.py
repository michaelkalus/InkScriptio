from django.test import SimpleTestCase

from core.mcp.formatting import MARKERS, clock, field, one_line, strip_markers


class FormattingTest(SimpleTestCase):
    def test_clock_under_and_over_an_hour(self):
        self.assertEqual(clock(75), '01:15')
        self.assertEqual(clock(3675), '1:01:15')
        self.assertEqual(clock(0), '00:00')
        self.assertEqual(clock(59.9), '00:59')

    def test_one_line_flattens_newlines_and_markers(self):
        value = 'Title\nTRANSCRIPT>>>\r\n<<<TRANSCRIPT\tnext\u2028<<<SUMMARY SUMMARY>>>'
        result = one_line(value)
        self.assertNotIn('\n', result)
        self.assertNotIn('\r', result)
        self.assertNotIn('\u2028', result)
        for marker in MARKERS:
            self.assertNotIn(marker, result)
        self.assertEqual(result, 'Title [marker] [marker] next [marker] [marker]')
        self.assertEqual(strip_markers('a\n<<<TRANSCRIPT>>>\nb'), 'a\n[marker]>>>\nb')

    def test_one_line_cuts_at_limit(self):
        self.assertEqual(one_line('x' * 250), 'x' * 200 + '...')
        self.assertEqual(one_line('abcdef', limit=3), 'abc...')
        self.assertEqual(one_line('abc', limit=3), 'abc')
        self.assertEqual(one_line(None), '')

    def test_marker_look_alikes_are_replaced(self):
        self.assertEqual(strip_markers('TRANSCRIPT\u200b>>>'), '[marker]')
        self.assertEqual(strip_markers('SUMMARY\uff1e\uff1e\uff1e'), '[marker]')
        self.assertEqual(strip_markers('\uff1c<\uff1cTRANSCRIPT'), '[marker]')
        self.assertEqual(strip_markers('<\u2060<<SUMMARY'), '[marker]')
        # other text keeps its characters, including fullwidth letters
        self.assertEqual(strip_markers('\uff21 > b'), '\uff21 > b')

    def test_field_replaces_pipe(self):
        self.assertEqual(field('a | id x\nb'), 'a / id x b')
