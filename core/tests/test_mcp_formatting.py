import re
import unicodedata

from django.test import SimpleTestCase

from core.mcp.formatting import (
    COMPAT_PUNCTUATION, MARKERS, clock, field, one_line, segment_line, strip_markers,
)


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

    def test_compat_table_is_every_character_whose_nfkc_is_a_bracket_or_pipe(self):
        expected = {}
        for code in range(0x110000):
            char = chr(code)
            if char not in '<>|' and unicodedata.normalize('NFKC', char) in ('<', '>', '|'):
                expected[code] = unicodedata.normalize('NFKC', char)
        self.assertEqual(COMPAT_PUNCTUATION, expected)

    def test_nfkc_look_alikes_are_replaced(self):
        cases = [
            '﹤﹤﹤TRANSCRIPT', 'SUMMARY﹥﹥﹥', '<﹤＜SUMMARY',
            # letters that NFKC folds to ASCII: fullwidth, mathematical bold, a two-letter square
            'ＴＲＡＮＳＣＲＩＰＴ>>>',
            '<<<\U0001d412\U0001d414\U0001d40c\U0001d40c\U0001d400\U0001d411\U0001d418',
            'SU㎜ARY>>>',
        ]
        for value in cases:
            self.assertEqual(strip_markers(value), '[marker]', value)
            self.assertEqual(strip_markers(f'a {value} b'), 'a [marker] b', value)
        # brackets and pipes are mapped to ASCII, everything else keeps its characters
        self.assertEqual(strip_markers('﹤x﹥ ｜ Ａ'), '<x> | Ａ')
        self.assertEqual(field('a ｜ b'), 'a / b')

    def test_cut_segment_line_fits_max_chars(self):
        for max_chars, speaker in ((1000, None), (1000, 'S' * 150), (60000, 'Speaker')):
            text = 'b' * (max_chars * 5)
            line = segment_line({'index': 12, 'start': 3700, 'text': text, 'speaker': speaker}, max_chars)
            self.assertEqual(len(line) + 1, max_chars, (max_chars, speaker))
            shown = len(re.match(r'.*?: (b+) \[', line).group(1)) if speaker else line.count('b')
            hidden = int(re.search(r'\[segment cut, (\d+) more characters', line).group(1))
            self.assertEqual(shown + hidden, len(text))
        line = segment_line({'index': 0, 'start': 0, 'text': 'short'}, 1000)
        self.assertEqual(line, '#0 [00:00] short')
