"""
Export utilities for generating transcription and summary documents.

This module provides functions to export transcriptions and AI summaries
in various formats: TXT, PDF, and DOCX.
"""
import os
import re
from io import BytesIO
from typing import TYPE_CHECKING
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.pdfbase import pdfdoc, pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.packuri import PackURI
from docx.opc.part import Part

from django.conf import settings

if TYPE_CHECKING:
    from core.models import Transcription, AIToolResult


# =============================================================================
# Font Registration for PDF (Unicode/Czech support)
# =============================================================================

def _get_pdf_fonts():
    """
    Get font names for PDF generation.

    Tries to register a Unicode font for Czech diacritics support.
    Falls back to Helvetica if no suitable font found.

    Returns:
        tuple: (font_normal, font_bold)
    """
    # Font paths to try (in order of preference)
    font_paths = [
        # Linux (DejaVu Sans - best Unicode support)
        ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
         '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'),
        # macOS
        ('/System/Library/Fonts/Supplemental/Arial Unicode.ttf', None),
        ('/Library/Fonts/Arial Unicode.ttf', None),
        # Windows
        ('C:/Windows/Fonts/arial.ttf', 'C:/Windows/Fonts/arialbd.ttf'),
    ]

    for regular_path, bold_path in font_paths:
        if os.path.exists(regular_path):
            try:
                # Check if already registered
                try:
                    pdfmetrics.getFont('UnicodeFont')
                except KeyError:
                    pdfmetrics.registerFont(TTFont('UnicodeFont', regular_path))

                font_normal = 'UnicodeFont'

                if bold_path and os.path.exists(bold_path):
                    try:
                        pdfmetrics.getFont('UnicodeFontBold')
                    except KeyError:
                        pdfmetrics.registerFont(TTFont('UnicodeFontBold', bold_path))
                    font_bold = 'UnicodeFontBold'
                else:
                    font_bold = 'UnicodeFont'  # Use regular as fallback

                return font_normal, font_bold
            except Exception:
                continue  # Try next font

    # No Unicode font found, use Helvetica (limited character support)
    return 'Helvetica', 'Helvetica-Bold'


# =============================================================================
# Helper Functions
# =============================================================================

def sanitize_filename(name: str) -> str:
    """
    Sanitize a string for use as a filename.

    - Replace spaces with hyphens
    - Remove special characters (keep only alphanumeric, hyphens, underscores, dots)
    - Collapse multiple hyphens into one

    Args:
        name: The original filename or title

    Returns:
        Sanitized filename string
    """
    if not name:
        return "export"

    # Replace spaces with hyphens
    result = name.replace(" ", "-")

    # Remove special characters (keep alphanumeric, hyphens, underscores, dots)
    result = re.sub(r'[^\w\-.]', '', result)

    # Collapse multiple hyphens
    result = re.sub(r'-+', '-', result)

    # Remove leading/trailing hyphens
    result = result.strip('-')

    return result or "export"


def format_timestamp(seconds: float) -> str:
    """
    Convert seconds to [HH:MM:SS] format.

    Args:
        seconds: Time in seconds (float)

    Returns:
        Formatted timestamp string like [00:01:23]
    """
    if seconds is None or seconds < 0:
        return "[00:00:00]"

    total_seconds = int(seconds)
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    secs = total_seconds % 60

    return f"[{hours:02d}:{minutes:02d}:{secs:02d}]"


def format_duration(seconds: float) -> str:
    """
    Format duration for display in document header.

    Returns MM:SS for durations under 1 hour, HH:MM:SS otherwise.

    Args:
        seconds: Duration in seconds

    Returns:
        Formatted duration string
    """
    if seconds is None or seconds < 0:
        return "0:00"

    total_seconds = int(seconds)
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    secs = total_seconds % 60

    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    else:
        return f"{minutes}:{secs:02d}"


def get_renamed_speakers(transcription: 'Transcription') -> list:
    """
    Return list of speakers that are NOT in SPEAKER_XX format.

    These are speakers that have been manually renamed by the user.

    Args:
        transcription: Transcription model instance

    Returns:
        List of dicts with 'name' and 'count' for each renamed speaker
    """
    if not transcription.segments:
        return []

    # Pattern for auto-generated speaker names (SPEAKER_00, SPEAKER_01, etc.)
    auto_pattern = re.compile(r'^SPEAKER_\d+$')

    speaker_counts = {}
    for segment in transcription.segments:
        speaker = segment.get('speaker')
        if speaker and not auto_pattern.match(speaker):
            speaker_counts[speaker] = speaker_counts.get(speaker, 0) + 1

    # Sort by speaker name
    return [
        {'name': name, 'count': count}
        for name, count in sorted(speaker_counts.items())
    ]


def get_document_title(transcription: 'Transcription') -> str:
    """
    Get the title to use in document header.

    Args:
        transcription: Transcription model instance

    Returns:
        Title string (custom title or display_filename)
    """
    if transcription.title:
        return transcription.title
    return transcription.display_filename or "Transcription"


def _get_branding_text(request=None) -> str | None:
    """
    Return branding footer text or None if SITE_URL is not configured.
    Uses request host when available to match the domain the user is on.
    """
    if request:
        scheme = 'https' if request.is_secure() else 'http'
        site_url = f"{scheme}://{request.get_host()}"
    else:
        site_url = getattr(settings, 'SITE_URL', '').rstrip('/')
    if not site_url or site_url == 'http://localhost:8000':
        return None
    return f"Generated by InkScriptio \u2022 {site_url}"


# =============================================================================
# AI disclosure (AI Act art. 50): visible notice + machine-readable metadata
# =============================================================================

# IPTC Digital Source Type for content created by a trained model. Used as the
# machine-readable marker in PDF XMP and DOCX custom properties.
IPTC_AI_SOURCE_TYPE = 'http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia'
AI_KEYWORD = 'AI-generated'

_DOCX_CUSTOM_PROPS_TYPE = 'application/vnd.openxmlformats-officedocument.custom-properties+xml'
_DOCX_CUSTOM_PROPS_REL = (
    'http://schemas.openxmlformats.org/officeDocument/2006/relationships/custom-properties'
)
_DOCX_CUSTOM_PROPS_FMTID = '{D5CDD505-2E9C-101B-9397-08002B2CF9AE}'


def get_ai_disclosure(kind: str) -> str:
    """Notice for 'summary' or 'transcription' from SiteSettings ('' = disabled)."""
    from core.models import SiteSettings
    return SiteSettings.get().get_ai_disclosure(kind)


def _build_xmp_packet(title: str, notice: str) -> bytes:
    """XMP packet with the notice and the IPTC digital source type."""
    return (
        '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">\n'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
        '<rdf:Description rdf:about=""'
        ' xmlns:dc="http://purl.org/dc/elements/1.1/"'
        ' xmlns:pdf="http://ns.adobe.com/pdf/1.3/"'
        ' xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/">\n'
        f'<dc:title><rdf:Alt><rdf:li xml:lang="x-default">{xml_escape(title)}</rdf:li></rdf:Alt></dc:title>\n'
        f'<dc:description><rdf:Alt><rdf:li xml:lang="x-default">{xml_escape(notice)}</rdf:li></rdf:Alt></dc:description>\n'
        f'<pdf:Keywords>{xml_escape(AI_KEYWORD + "; " + notice)}</pdf:Keywords>\n'
        f'<Iptc4xmpExt:DigitalSourceType>{IPTC_AI_SOURCE_TYPE}</Iptc4xmpExt:DigitalSourceType>\n'
        '</rdf:Description>\n'
        '</rdf:RDF>\n'
        '</x:xmpmeta>\n'
        '<?xpacket end="w"?>'
    ).encode('utf-8')


def _apply_pdf_metadata(c, title: str, notice: str) -> None:
    """Set the PDF title; with a notice also Subject, Keywords and an XMP packet."""
    c.setTitle(title)
    if not notice:
        return
    c.setSubject(notice)
    c.setKeywords(f'{AI_KEYWORD}; {notice}')
    packet = _build_xmp_packet(title, notice)
    xmp = pdfdoc.XMP(creator=lambda doc: packet)
    # Metadata streams stay uncompressed so indexers can read them without parsing the PDF.
    xmp.filters = []
    c._doc.Catalog.Metadata = xmp
    # A catalog metadata stream is a PDF 1.4 feature; reportlab declares 1.3 by default.
    c._doc._pdfVersion = max(c._doc._pdfVersion, (1, 4))


def _wrap_to_width(text: str, font: str, size: float, max_width: float) -> list:
    """Split text into lines no wider than max_width; overlong words are broken."""
    def fits(value):
        return pdfmetrics.stringWidth(value, font, size) <= max_width

    lines = []
    current = ''
    for word in text.split():
        candidate = f'{current} {word}' if current else word
        if fits(candidate):
            current = candidate
            continue
        if current:
            lines.append(current)
        current = word
        while not fits(current) and len(current) > 1:
            cut = len(current) - 1
            while cut > 1 and not fits(current[:cut]):
                cut -= 1
            lines.append(current[:cut])
            current = current[cut:]
    if current:
        lines.append(current)
    return lines


def _draw_pdf_notice(c, notice: str, font: str, size: float, page_width: float,
                     max_width: float, y: float, line_height: float) -> float:
    """Draw the notice centered from height y, wrapped to max_width. Returns the next y."""
    c.setFont(font, size)
    for line in _wrap_to_width(notice, font, size, max_width):
        c.drawString((page_width - c.stringWidth(line, font, size)) / 2, y, line)
        y -= line_height
    return y - line_height


def _apply_docx_metadata(doc, title: str, notice: str) -> None:
    """Set DOCX title; with a notice also subject/keywords/comments and custom properties."""
    props = doc.core_properties
    props.title = title[:255]
    if not notice:
        return
    props.subject = notice
    props.keywords = f'{AI_KEYWORD}; {notice}'
    props.comments = notice

    entries = (('AIGenerated', notice), ('DigitalSourceType', IPTC_AI_SOURCE_TYPE))
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"'
        ' xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
        + ''.join(
            f'<property fmtid="{_DOCX_CUSTOM_PROPS_FMTID}" pid="{pid}" name="{name}">'
            f'<vt:lpwstr>{xml_escape(value)}</vt:lpwstr></property>'
            for pid, (name, value) in enumerate(entries, start=2)
        )
        + '</Properties>'
    )
    package = doc.part.package
    part = Part(PackURI('/docProps/custom.xml'), _DOCX_CUSTOM_PROPS_TYPE,
                xml.encode('utf-8'), package)
    package.relate_to(part, _DOCX_CUSTOM_PROPS_REL)


def _add_docx_notice(doc, notice: str) -> None:
    """Centered italic notice paragraph."""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run(notice).italic = True


# =============================================================================
# TXT Generation
# =============================================================================

def generate_transcription_txt(transcription: 'Transcription', request=None) -> str:
    """
    Generate transcription document in plain text format.

    Args:
        transcription: Transcription model instance

    Returns:
        Plain text string with formatted transcription
    """
    lines = []
    title = get_document_title(transcription)

    # Header with title
    separator_thick = "=" * 43
    separator_thin = "-" * 43

    lines.append(separator_thick)
    # Center the title
    title_centered = title.center(43)
    lines.append(title_centered)
    lines.append(separator_thick)
    lines.append("")

    notice = get_ai_disclosure('transcription')
    if notice:
        lines.append(notice)
        lines.append("")

    # Duration
    duration = transcription.display_duration
    if duration:
        lines.append(f"Delka: {format_duration(duration)}")

    # Renamed speakers section (only if any renamed speakers exist)
    renamed_speakers = get_renamed_speakers(transcription)
    if renamed_speakers:
        lines.append("")
        lines.append("Mluvci:")
        for speaker in renamed_speakers:
            lines.append(f"  * {speaker['name']}: {speaker['count']} segmentu")

    lines.append("")
    lines.append(separator_thin)
    lines.append("")

    # Segments
    segments = transcription.segments or []
    for segment in segments:
        timestamp = format_timestamp(segment.get('start', 0))
        speaker = segment.get('speaker')
        text = segment.get('text', '').strip()

        if speaker:
            lines.append(f"{timestamp} {speaker}:")
        else:
            lines.append(f"{timestamp}")
        lines.append(text)
        lines.append("")

    branding = _get_branding_text(request)
    if branding:
        lines.append("")
        lines.append(branding)

    return "\n".join(lines)


# =============================================================================
# Subtitle Generation (SRT / WebVTT)
# =============================================================================

SUBTITLE_MIN_CUE_SECONDS = 2.0


def _format_cue_time(seconds: float, sep: str) -> str:
    """Seconds -> HH:MM:SS<sep>mmm (sep ',' for SRT, '.' for VTT)."""
    millis = max(0, int(round((seconds or 0) * 1000)))
    hours, rem = divmod(millis, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{sep}{ms:03d}"


def _subtitle_cues(transcription: 'Transcription') -> list:
    """(start, end, speaker, text) per segment. Missing end -> start + minimum."""
    cues = []
    for segment in transcription.segments or []:
        start = float(segment.get('start') or 0)
        end = segment.get('end')
        end = float(end) if end is not None and end > start else start + SUBTITLE_MIN_CUE_SECONDS
        cues.append((start, end, segment.get('speaker') or None,
                     (segment.get('text') or '').strip()))
    return cues


def generate_transcription_srt(transcription: 'Transcription') -> str:
    """SRT subtitles; speaker (if any) prefixed as 'SPEAKER_00: text'."""
    blocks = []
    for index, (start, end, speaker, text) in enumerate(_subtitle_cues(transcription), 1):
        line = f"{speaker}: {text}" if speaker else text
        blocks.append(f"{index}\n{_format_cue_time(start, ',')} --> "
                      f"{_format_cue_time(end, ',')}\n{line}\n")
    return "\n".join(blocks)


def _vtt_escape(value: str) -> str:
    return value.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def generate_transcription_vtt(transcription: 'Transcription') -> str:
    """WebVTT subtitles; speaker (if any) as a voice span '<v SPEAKER_00>'."""
    blocks = ["WEBVTT\n"]
    notice = get_ai_disclosure('transcription')
    if notice:
        # "-->" is not allowed inside a NOTE block (also not as part of "--->").
        blocks.append(f"NOTE {re.sub('-{2,}>', '->', notice)}\n")
    for start, end, speaker, text in _subtitle_cues(transcription):
        line = _vtt_escape(text)
        if speaker:
            line = f"<v {_vtt_escape(speaker)}>{line}"
        blocks.append(f"{_format_cue_time(start, '.')} --> "
                      f"{_format_cue_time(end, '.')}\n{line}\n")
    return "\n".join(blocks)


def generate_summary_txt(summary: 'AIToolResult', transcription: 'Transcription', request=None) -> str:
    """
    Generate summary document in plain text format.

    Args:
        summary: AIToolResult model instance with tool_type='summary'
        transcription: Transcription model instance

    Returns:
        Plain text string with formatted summary
    """
    lines = []
    title = get_document_title(transcription)

    # Header
    separator_thick = "=" * 43
    separator_thin = "-" * 43

    lines.append(separator_thick)
    title_centered = title.center(43)
    lines.append(title_centered)
    lines.append("Shrnuti".center(43))
    lines.append(separator_thick)
    lines.append("")

    notice = get_ai_disclosure('summary')
    if notice:
        lines.append(notice)
        lines.append("")

    # Template name
    if summary.template:
        lines.append(f"Sablona: {summary.template.name}")
        lines.append("")

    lines.append(separator_thin)
    lines.append("")

    # Summary text
    result = summary.result or {}
    summary_text = result.get('text', '')
    lines.append(summary_text)

    branding = _get_branding_text(request)
    if branding:
        lines.append("")
        lines.append("")
        lines.append(branding)

    return "\n".join(lines)


# =============================================================================
# PDF Generation
# =============================================================================

def generate_transcription_pdf(transcription: 'Transcription', highlight_flags: bool = False, request=None) -> BytesIO:
    """
    Generate transcription document in PDF format.

    Uses reportlab with built-in Helvetica font for compatibility.

    Args:
        transcription: Transcription model instance

    Returns:
        BytesIO buffer containing the PDF document
    """
    buffer = BytesIO()
    c = pdf_canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    # Margins
    margin_left = 25 * mm
    margin_right = 25 * mm
    margin_top = 25 * mm
    margin_bottom = 25 * mm
    text_width = width - margin_left - margin_right

    # Font settings (use Unicode font if available for Czech diacritics)
    font_normal, font_title = _get_pdf_fonts()
    font_size_title = 14
    font_size_normal = 10
    font_size_small = 9
    line_height = 14

    y_position = height - margin_top

    def new_page():
        nonlocal y_position
        c.showPage()
        y_position = height - margin_top

    def draw_text_wrapped(text: str, x: float, font: str, size: float, max_width: float):
        """Draw text with word wrapping, return new y position."""
        nonlocal y_position

        c.setFont(font, size)
        words = text.split()
        current_line = []

        for word in words:
            test_line = " ".join(current_line + [word])
            test_width = c.stringWidth(test_line, font, size)

            if test_width <= max_width:
                current_line.append(word)
            else:
                # Draw current line
                if current_line:
                    if y_position < margin_bottom + line_height:
                        new_page()
                        c.setFont(font, size)
                    c.drawString(x, y_position, " ".join(current_line))
                    y_position -= line_height
                current_line = [word]

        # Draw remaining text
        if current_line:
            if y_position < margin_bottom + line_height:
                new_page()
                c.setFont(font, size)
            c.drawString(x, y_position, " ".join(current_line))
            y_position -= line_height

    # Title
    title = get_document_title(transcription)
    c.setFont(font_title, font_size_title)

    # Draw horizontal line above title
    c.line(margin_left, y_position, width - margin_right, y_position)
    y_position -= font_size_title + 8

    # Center title
    title_width = c.stringWidth(title, font_title, font_size_title)
    title_x = (width - title_width) / 2
    c.drawString(title_x, y_position, title)
    y_position -= font_size_title + 5

    # Draw horizontal line below title
    c.line(margin_left, y_position, width - margin_right, y_position)
    y_position -= 20

    notice = get_ai_disclosure('transcription')
    _apply_pdf_metadata(c, title, notice)
    if notice:
        y_position = _draw_pdf_notice(
            c, notice, font_normal, font_size_normal, width,
            width - margin_left - margin_right, y_position, line_height)

    # Duration
    duration = transcription.display_duration
    if duration:
        c.setFont(font_normal, font_size_normal)
        c.drawString(margin_left, y_position, f"Delka: {format_duration(duration)}")
        y_position -= line_height

    # Renamed speakers
    renamed_speakers = get_renamed_speakers(transcription)
    if renamed_speakers:
        y_position -= 5
        c.setFont(font_normal, font_size_normal)
        c.drawString(margin_left, y_position, "Mluvci:")
        y_position -= line_height

        for speaker in renamed_speakers:
            c.setFont(font_normal, font_size_small)
            c.drawString(margin_left + 10, y_position, f"* {speaker['name']}: {speaker['count']} segmentu")
            y_position -= line_height

    # Separator line
    y_position -= 10
    c.line(margin_left, y_position, width - margin_right, y_position)
    y_position -= 20

    # Segments
    segments = transcription.segments or []
    for segment in segments:
        is_flagged = highlight_flags and segment.get('flagged', False)
        timestamp = format_timestamp(segment.get('start', 0))
        speaker = segment.get('speaker')
        text = segment.get('text', '').strip()

        # Check for page break
        if y_position < margin_bottom + 3 * line_height:
            new_page()

        # Yellow background for flagged segments
        if is_flagged:
            segment_height = line_height + (line_height * max(1, len(text) // 80 + 1)) + 10
            c.setFillColorRGB(1.0, 1.0, 0.7)
            c.rect(margin_left - 4, y_position - segment_height + line_height,
                   text_width + 8, segment_height, fill=1, stroke=0)
            c.setFillColorRGB(0, 0, 0)

        # Timestamp and speaker
        c.setFont(font_title, font_size_normal)
        if speaker:
            header = f"{'[F] ' if is_flagged else ''}{timestamp} {speaker}:"
        else:
            header = f"{'[F] ' if is_flagged else ''}{timestamp}"
        c.drawString(margin_left, y_position, header)
        y_position -= line_height

        # Segment text with wrapping
        if text:
            draw_text_wrapped(text, margin_left, font_normal, font_size_normal, text_width)

        y_position -= 5  # Extra space between segments

    # Branding footer
    branding = _get_branding_text(request)
    if branding:
        if y_position < margin_bottom + 2 * line_height:
            new_page()
        y_position -= 10
        c.setFont(font_normal, 8)
        c.setFillColorRGB(0.5, 0.5, 0.5)
        c.drawString(margin_left, y_position, branding)

    c.save()
    buffer.seek(0)
    return buffer


def generate_summary_pdf(summary: 'AIToolResult', transcription: 'Transcription', request=None) -> BytesIO:
    """
    Generate summary document in PDF format.

    Uses reportlab with built-in Helvetica font for compatibility.

    Args:
        summary: AIToolResult model instance with tool_type='summary'
        transcription: Transcription model instance

    Returns:
        BytesIO buffer containing the PDF document
    """
    buffer = BytesIO()
    c = pdf_canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    # Margins
    margin_left = 25 * mm
    margin_right = 25 * mm
    margin_top = 25 * mm
    margin_bottom = 25 * mm
    text_width = width - margin_left - margin_right

    # Font settings (use Unicode font if available for Czech diacritics)
    font_normal, font_title = _get_pdf_fonts()
    font_size_title = 14
    font_size_subtitle = 12
    font_size_normal = 10
    line_height = 14

    y_position = height - margin_top

    def new_page():
        nonlocal y_position
        c.showPage()
        y_position = height - margin_top

    def draw_text_wrapped(text: str, x: float, font: str, size: float, max_width: float):
        """Draw text with word wrapping, return new y position."""
        nonlocal y_position

        c.setFont(font, size)

        # Split by paragraphs first
        paragraphs = text.split('\n')

        for para in paragraphs:
            if not para.strip():
                y_position -= line_height
                continue

            words = para.split()
            current_line = []

            for word in words:
                test_line = " ".join(current_line + [word])
                test_width = c.stringWidth(test_line, font, size)

                if test_width <= max_width:
                    current_line.append(word)
                else:
                    if current_line:
                        if y_position < margin_bottom + line_height:
                            new_page()
                            c.setFont(font, size)
                        c.drawString(x, y_position, " ".join(current_line))
                        y_position -= line_height
                    current_line = [word]

            if current_line:
                if y_position < margin_bottom + line_height:
                    new_page()
                    c.setFont(font, size)
                c.drawString(x, y_position, " ".join(current_line))
                y_position -= line_height

    # Title
    title = get_document_title(transcription)
    c.setFont(font_title, font_size_title)

    # Draw horizontal line above title
    c.line(margin_left, y_position, width - margin_right, y_position)
    y_position -= font_size_title + 8

    # Center title
    title_width = c.stringWidth(title, font_title, font_size_title)
    title_x = (width - title_width) / 2
    c.drawString(title_x, y_position, title)
    y_position -= font_size_title + 2

    # Subtitle "Shrnuti"
    c.setFont(font_title, font_size_subtitle)
    subtitle = "Shrnuti"
    subtitle_width = c.stringWidth(subtitle, font_title, font_size_subtitle)
    subtitle_x = (width - subtitle_width) / 2
    c.drawString(subtitle_x, y_position, subtitle)
    y_position -= font_size_subtitle + 5

    # Draw horizontal line
    c.line(margin_left, y_position, width - margin_right, y_position)
    y_position -= 20

    notice = get_ai_disclosure('summary')
    _apply_pdf_metadata(c, f"{title} - Shrnuti", notice)
    if notice:
        y_position = _draw_pdf_notice(
            c, notice, font_normal, font_size_normal, width,
            width - margin_left - margin_right, y_position, line_height)

    # Template name
    if summary.template:
        c.setFont(font_normal, font_size_normal)
        c.drawString(margin_left, y_position, f"Sablona: {summary.template.name}")
        y_position -= line_height * 2

    # Separator line
    c.line(margin_left, y_position, width - margin_right, y_position)
    y_position -= 20

    # Summary text
    result = summary.result or {}
    summary_text = result.get('text', '')

    if summary_text:
        draw_text_wrapped(summary_text, margin_left, font_normal, font_size_normal, text_width)

    # Branding footer
    branding = _get_branding_text(request)
    if branding:
        if y_position < margin_bottom + 2 * line_height:
            new_page()
        y_position -= 10
        c.setFont(font_normal, 8)
        c.setFillColorRGB(0.5, 0.5, 0.5)
        c.drawString(margin_left, y_position, branding)

    c.save()
    buffer.seek(0)
    return buffer


# =============================================================================
# DOCX Generation
# =============================================================================

def generate_transcription_docx(transcription: 'Transcription', highlight_flags: bool = False, request=None) -> BytesIO:
    """
    Generate transcription document in DOCX format.

    Uses python-docx with default template.

    Args:
        transcription: Transcription model instance

    Returns:
        BytesIO buffer containing the DOCX document
    """
    doc = Document()

    # Title
    title = get_document_title(transcription)
    heading = doc.add_heading(title, level=1)
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER

    notice = get_ai_disclosure('transcription')
    _apply_docx_metadata(doc, title, notice)
    if notice:
        _add_docx_notice(doc, notice)

    # Duration
    duration = transcription.display_duration
    if duration:
        p = doc.add_paragraph()
        p.add_run(f"Delka: {format_duration(duration)}")

    # Renamed speakers
    renamed_speakers = get_renamed_speakers(transcription)
    if renamed_speakers:
        doc.add_paragraph()  # Empty line
        p = doc.add_paragraph()
        p.add_run("Mluvci:").bold = True

        for speaker in renamed_speakers:
            p = doc.add_paragraph(style='List Bullet')
            p.add_run(f"{speaker['name']}: {speaker['count']} segmentu")

    # Separator
    doc.add_paragraph("_" * 50)
    doc.add_paragraph()

    # Segments
    segments = transcription.segments or []
    for segment in segments:
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
        is_flagged = highlight_flags and segment.get('flagged', False)
        timestamp = format_timestamp(segment.get('start', 0))
        speaker = segment.get('speaker')
        text = segment.get('text', '').strip()

        # Timestamp and speaker header
        p = doc.add_paragraph()
        if is_flagged:
            pPr = p._p.get_or_add_pPr()
            shd = OxmlElement('w:shd')
            shd.set(qn('w:val'), 'clear')
            shd.set(qn('w:color'), 'auto')
            shd.set(qn('w:fill'), 'FFFF99')
            pPr.append(shd)
        prefix = '[F] ' if is_flagged else ''
        if speaker:
            run = p.add_run(f"{prefix}{timestamp} {speaker}:")
        else:
            run = p.add_run(f"{prefix}{timestamp}")
        run.bold = True

        # Segment text
        if text:
            tp = doc.add_paragraph(text)
            if is_flagged:
                pPr = tp._p.get_or_add_pPr()
                shd = OxmlElement('w:shd')
                shd.set(qn('w:val'), 'clear')
                shd.set(qn('w:color'), 'auto')
                shd.set(qn('w:fill'), 'FFFF99')
                pPr.append(shd)

        # Small spacing handled by default paragraph spacing

    # Branding footer
    branding = _get_branding_text(request)
    if branding:
        doc.add_paragraph()
        p = doc.add_paragraph()
        run = p.add_run(branding)
        run.font.size = Pt(8)
        run.font.color.rgb = RGBColor(128, 128, 128)
        run.italic = True

    buffer = BytesIO()
    doc.save(buffer)
    buffer.seek(0)
    return buffer


def generate_summary_docx(summary: 'AIToolResult', transcription: 'Transcription', request=None) -> BytesIO:
    """
    Generate summary document in DOCX format.

    Uses python-docx with default template.

    Args:
        summary: AIToolResult model instance with tool_type='summary'
        transcription: Transcription model instance

    Returns:
        BytesIO buffer containing the DOCX document
    """
    doc = Document()

    # Title
    title = get_document_title(transcription)
    heading = doc.add_heading(title, level=1)
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # Subtitle
    subtitle = doc.add_heading("Shrnuti", level=2)
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER

    notice = get_ai_disclosure('summary')
    _apply_docx_metadata(doc, f"{title} - Shrnuti", notice)
    if notice:
        _add_docx_notice(doc, notice)

    # Template name
    if summary.template:
        p = doc.add_paragraph()
        p.add_run(f"Sablona: {summary.template.name}")

    # Separator
    doc.add_paragraph("_" * 50)
    doc.add_paragraph()

    # Summary text
    result = summary.result or {}
    summary_text = result.get('text', '')

    if summary_text:
        # Split by paragraphs and add each
        paragraphs = summary_text.split('\n')
        for para in paragraphs:
            if para.strip():
                doc.add_paragraph(para)
            else:
                doc.add_paragraph()  # Empty paragraph for spacing

    # Branding footer
    branding = _get_branding_text(request)
    if branding:
        doc.add_paragraph()
        p = doc.add_paragraph()
        run = p.add_run(branding)
        run.font.size = Pt(8)
        run.font.color.rgb = RGBColor(128, 128, 128)
        run.italic = True

    buffer = BytesIO()
    doc.save(buffer)
    buffer.seek(0)
    return buffer
