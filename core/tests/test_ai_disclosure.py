"""AI disclosure notice (AI Act art. 50) in exports, file metadata and clipboard data."""
import json
import re
import zipfile
from io import BytesIO
from xml.etree import ElementTree

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from docx import Document

from core import export_utils
from core.models import AIToolResult, MediaFile, SiteSettings, Transcription

SUMMARY_DEFAULT = 'Shrnut\u00ed vytvo\u0159ila AI'
TRANSCRIPTION_DEFAULT = 'P\u0159epis vytvo\u0159ila AI'
TRICKY = 'Made by AI & co <\u0159>'
IPTC = 'http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia'
SEGMENTS = [
    {'start': 0.0, 'end': 3.0, 'speaker': 'SPEAKER_00', 'text': 'Dobry den.'},
    {'start': 3.0, 'end': 6.0, 'speaker': 'SPEAKER_01', 'text': 'Na shledanou.'},
]


def _set(**fields):
    site = SiteSettings.get()
    for key, value in fields.items():
        setattr(site, key, value)
    site.save()


class AiDisclosureBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ai', 'ai@example.com', 'pw')
        media = MediaFile.objects.create(
            owner=self.user, original_filename='meeting.wav', file_size=1000,
            duration_seconds=6)
        self.t = Transcription.objects.create(
            owner=self.user, media_file=media,
            status=Transcription.Status.COMPLETED, language='cs',
            text='Dobry den. Na shledanou.', segments=SEGMENTS)
        self.s = AIToolResult.objects.create(
            transcription=self.t, tool_type='summary', llm_provider='ollama',
            result={'status': 'completed', 'text': 'Kratke shrnuti schuzky.'})


class SettingsTest(TestCase):
    def test_defaults(self):
        site = SiteSettings.get()
        self.assertEqual(site.get_ai_disclosure('summary'), SUMMARY_DEFAULT)
        self.assertEqual(site.get_ai_disclosure('transcription'), '')
        self.assertEqual(site.ai_disclosure_transcription_text, TRANSCRIPTION_DEFAULT)

    def test_blank_text_means_off(self):
        _set(ai_disclosure_summary_text='   ')
        self.assertEqual(SiteSettings.get().get_ai_disclosure('summary'), '')

    def test_newlines_collapsed(self):
        _set(ai_disclosure_summary_text=' Made\r\nby   AI ')
        self.assertEqual(SiteSettings.get().get_ai_disclosure('summary'), 'Made by AI')

    def test_xml_invalid_characters_removed(self):
        _set(ai_disclosure_summary_text='Made\x01 by\x0b AI\ufffe')
        self.assertEqual(SiteSettings.get().get_ai_disclosure('summary'), 'Made by AI')

    def test_unknown_kind(self):
        with self.assertRaises(ValueError):
            SiteSettings.get().get_ai_disclosure('other')


class TextExportTest(AiDisclosureBase):
    def test_summary_txt_has_notice_before_text(self):
        out = export_utils.generate_summary_txt(self.s, self.t)
        self.assertEqual(out.count(SUMMARY_DEFAULT), 1)
        self.assertLess(out.index(SUMMARY_DEFAULT), out.index('Kratke shrnuti'))

    def test_summary_txt_disabled(self):
        _set(ai_disclosure_summary_enabled=False)
        self.assertNotIn(SUMMARY_DEFAULT, export_utils.generate_summary_txt(self.s, self.t))

    def test_transcription_txt_off_by_default_and_on_when_enabled(self):
        before = export_utils.generate_transcription_txt(self.t)
        self.assertNotIn(TRANSCRIPTION_DEFAULT, before)
        _set(ai_disclosure_transcription_enabled=True)
        after = export_utils.generate_transcription_txt(self.t)
        self.assertEqual(after.count(TRANSCRIPTION_DEFAULT), 1)
        self.assertLess(after.index(TRANSCRIPTION_DEFAULT), after.index('Dobry den.'))
        # Nothing else changes.
        self.assertEqual(after.replace(TRANSCRIPTION_DEFAULT + '\n\n', '', 1), before)

    def test_vtt_note_only_when_enabled(self):
        self.assertNotIn('NOTE', export_utils.generate_transcription_vtt(self.t))
        _set(ai_disclosure_transcription_enabled=True,
             ai_disclosure_transcription_text='AI --> text')
        out = export_utils.generate_transcription_vtt(self.t)
        self.assertTrue(out.startswith('WEBVTT\n\nNOTE AI -> text\n\n'))
        # Only real cues carry the arrow.
        self.assertEqual(out.count('-->'), 2)

    def test_vtt_note_long_arrow(self):
        _set(ai_disclosure_transcription_enabled=True,
             ai_disclosure_transcription_text='AI ---> text ----> end')
        out = export_utils.generate_transcription_vtt(self.t)
        self.assertTrue(out.startswith('WEBVTT\n\nNOTE AI -> text -> end\n\n'))
        self.assertEqual(out.count('-->'), 2)

    def test_srt_untouched(self):
        before = export_utils.generate_transcription_srt(self.t)
        _set(ai_disclosure_transcription_enabled=True)
        self.assertEqual(export_utils.generate_transcription_srt(self.t), before)


class PdfExportTest(AiDisclosureBase):
    def _xmp(self, data):
        match = re.search(rb'<\?xpacket begin.*?<\?xpacket end="w"\?>', data, re.S)
        self.assertIsNotNone(match, 'no XMP packet in PDF')
        return match.group(0).decode('utf-8')

    def test_summary_pdf_metadata(self):
        _set(ai_disclosure_summary_text=TRICKY)
        data = export_utils.generate_summary_pdf(self.s, self.t).getvalue()
        self.assertIn(b'/Subject', data)
        self.assertIn(b'/Metadata', data)
        packet = self._xmp(data)
        body = packet[packet.index('<x:xmpmeta'):packet.index('<?xpacket end')]
        root = ElementTree.fromstring(body)
        texts = [el.text for el in root.iter() if el.text]
        self.assertIn(IPTC, texts)
        self.assertIn(TRICKY, texts)

    def test_pdf_with_metadata_stream_declares_pdf_1_4(self):
        data = export_utils.generate_summary_pdf(self.s, self.t).getvalue()
        self.assertTrue(data.startswith(b'%PDF-1.4'))

    def test_long_notice_is_wrapped_inside_the_text_width(self):
        from reportlab.pdfbase.pdfmetrics import stringWidth
        for notice in ('word ' * 40, 'W' * 200):
            lines = export_utils._wrap_to_width(notice.strip(), 'Helvetica', 10, 400)
            self.assertGreater(len(lines), 1)
            self.assertEqual(''.join(lines).replace(' ', ''), notice.replace(' ', ''))
            for line in lines:
                self.assertLessEqual(stringWidth(line, 'Helvetica', 10), 400)
        self.assertEqual(export_utils._wrap_to_width('short', 'Helvetica', 10, 400), ['short'])

    def test_long_notice_pdf_exports_still_build(self):
        _set(ai_disclosure_summary_text='W' * 200, ai_disclosure_transcription_enabled=True,
             ai_disclosure_transcription_text='word ' * 40)
        self.assertTrue(export_utils.generate_summary_pdf(self.s, self.t).getvalue().startswith(b'%PDF'))
        self.assertTrue(export_utils.generate_transcription_pdf(self.t).getvalue().startswith(b'%PDF'))

    def test_summary_pdf_disabled(self):
        _set(ai_disclosure_summary_enabled=False)
        data = export_utils.generate_summary_pdf(self.s, self.t).getvalue()
        self.assertNotIn(b'trainedAlgorithmicMedia', data)
        self.assertNotIn(b'/Metadata', data)

    def test_transcription_pdf_follows_its_own_switch(self):
        data = export_utils.generate_transcription_pdf(self.t).getvalue()
        self.assertNotIn(b'trainedAlgorithmicMedia', data)
        _set(ai_disclosure_transcription_enabled=True)
        data = export_utils.generate_transcription_pdf(self.t).getvalue()
        self.assertIn(b'trainedAlgorithmicMedia', data)


class DocxExportTest(AiDisclosureBase):
    def _custom(self, buffer):
        with zipfile.ZipFile(BytesIO(buffer.getvalue())) as archive:
            names = archive.namelist()
            if 'docProps/custom.xml' not in names:
                return None, archive.read('[Content_Types].xml').decode()
            return (ElementTree.fromstring(archive.read('docProps/custom.xml')),
                    archive.read('[Content_Types].xml').decode())

    def test_summary_docx_metadata(self):
        _set(ai_disclosure_summary_text=TRICKY)
        buffer = export_utils.generate_summary_docx(self.s, self.t)
        doc = Document(BytesIO(buffer.getvalue()))
        self.assertEqual(doc.core_properties.subject, TRICKY)
        self.assertIn(TRICKY, doc.core_properties.comments)
        self.assertIn('AI-generated', doc.core_properties.keywords)
        self.assertIn(TRICKY, [p.text for p in doc.paragraphs[:4]])
        custom, content_types = self._custom(buffer)
        self.assertIsNotNone(custom)
        self.assertIn('custom-properties+xml', content_types)
        props = {el.get('name'): el[0].text for el in custom}
        self.assertEqual(props, {'AIGenerated': TRICKY, 'DigitalSourceType': IPTC})

    def test_summary_docx_disabled(self):
        _set(ai_disclosure_summary_enabled=False)
        buffer = export_utils.generate_summary_docx(self.s, self.t)
        doc = Document(BytesIO(buffer.getvalue()))
        self.assertEqual(doc.core_properties.subject, '')
        self.assertIsNone(self._custom(buffer)[0])

    def test_transcription_docx_when_enabled(self):
        _set(ai_disclosure_transcription_enabled=True)
        buffer = export_utils.generate_transcription_docx(self.t)
        doc = Document(BytesIO(buffer.getvalue()))
        self.assertEqual(doc.core_properties.subject, TRANSCRIPTION_DEFAULT)
        self.assertIsNotNone(self._custom(buffer)[0])


class ClipboardDataTest(AiDisclosureBase):
    def _page(self):
        # Password login: force_login would pick the OIDC backend and trigger a session refresh.
        self.client.login(username='ai', password='pw')
        response = self.client.get(reverse('core:transcription_detail', args=[self.t.pk]))
        self.assertEqual(response.status_code, 200, response.headers.get('Location'))
        return response.content.decode()

    def test_page_carries_notices_for_clipboard(self):
        html = self._page()
        # The notices travel in the page's JSON config read by transcription_detail.js
        match = re.search(r'<script id="detail-config"[^>]*>(.*?)</script>', html, re.S)
        self.assertIsNotNone(match)
        disclosure = json.loads(match.group(1))['aiDisclosure']
        self.assertEqual(disclosure['transcription'], '')
        self.assertTrue(disclosure['summary'].startswith('Shrnut'))

    def test_hostile_notice_is_escaped(self):
        _set(ai_disclosure_summary_text='</script><b>x')
        self.assertNotIn('</script><b>x', self._page())
