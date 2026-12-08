"""
Display of processing step messages in the user's language.

Celery tasks store the current step as English text in
Transcription.current_step. A task has no user language, and the same row is
shown to people with different interface languages, so the text is translated
when it is displayed: translate_step() recognises the stored message and
returns it in the active language. An unknown message is returned unchanged.

When you add a new update_step() message, add its pattern here;
core/tests/test_steps.py fails for a message without one.
"""
import re

from django.utils.translation import gettext, gettext_noop as _

_NUM = r'\d+'

# (regular expression for the stored English text, translatable template).
# Named groups are passed to the template as %(name)s parameters.
STEP_PATTERNS = [
    (r'Initializing\.\.\.', _('Initializing...')),
    (r'Extracting audio from video\.\.\.', _('Extracting audio from video...')),
    (r'Transcribing locally\.\.\.', _('Transcribing locally...')),
    (r'Loading Whisper model \((?P<model>.+)\)\.\.\.', _('Loading Whisper model (%(model)s)...')),
    (r'Processing transcription results\.\.\.', _('Processing transcription results...')),
    (r'Processing with (?P<engine>.+)\.\.\.', _('Processing with %(engine)s...')),
    (r'Running speaker diarization\.\.\.', _('Running speaker diarization...')),
    (r'Analyzing speakers \(this may take a few minutes\)\.\.\.',
     _('Analyzing speakers (this may take a few minutes)...')),
    (r'Splitting audio into chunks\.\.\.', _('Splitting audio into chunks...')),
    (r'Merging chunk results\.\.\.', _('Merging chunk results...')),
    (rf'Transcribing chunk (?P<index>{_NUM})/(?P<total>{_NUM}) \(Qwen3\)\.\.\.',
     _('Transcribing chunk %(index)s/%(total)s (Qwen3)...')),
    (rf'Transcribing chunk (?P<index>{_NUM})/(?P<total>{_NUM})\.\.\.',
     _('Transcribing chunk %(index)s/%(total)s...')),
    (rf'Chunk (?P<index>{_NUM}) failed, retry (?P<attempt>{_NUM})/(?P<total>{_NUM}) in (?P<delay>{_NUM})s\.\.\.',
     _('Chunk %(index)s failed, retry %(attempt)s/%(total)s in %(delay)ss...')),
    (rf'Retrying chunk (?P<index>{_NUM})\.\.\.', _('Retrying chunk %(index)s...')),
    (r'Uploading audio to Google Cloud Storage\.\.\.', _('Uploading audio to Google Cloud Storage...')),
    (r'Sending to Google Cloud Chirp 3 for transcription\.\.\.',
     _('Sending to Google Cloud Chirp 3 for transcription...')),
    (rf'Google Cloud: Transcribing with Chirp 3\.\.\. \((?P<minutes>{_NUM}) min\)',
     _('Google Cloud: Transcribing with Chirp 3... (%(minutes)s min)')),
    (r'Google Cloud: Transcribing with Chirp 3\.\.\.', _('Google Cloud: Transcribing with Chirp 3...')),
]

_COMPILED = [(re.compile(pattern), template) for pattern, template in STEP_PATTERNS]


def match_step(message):
    """Return (template, params) for a stored step message, or None."""
    for regex, template in _COMPILED:
        found = regex.fullmatch(message or '')
        if found:
            return template, found.groupdict()
    return None


def translate_step(message):
    """Stored step message in the active language; unknown text unchanged."""
    matched = match_step(message)
    if not matched:
        return message or ''
    template, params = matched
    translated = gettext(template)
    return translated % params if params else translated
