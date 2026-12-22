"""
Transcription languages: the master list, which model supports which language,
and helpers for the list an administrator enabled in Site Settings.

The master list is the set of languages of the Whisper models (the widest of
the local models). Other models support a subset; see MODEL_LANGUAGES.
"""
from django.utils.translation import gettext_lazy as _

# code -> English name. Codes are the ones Whisper uses (ISO 639-1 with a few
# exceptions such as "yue", "haw" and the historical "jw" for Javanese).
LANGUAGE_NAMES_EN = {
    'af': 'Afrikaans', 'am': 'Amharic', 'ar': 'Arabic', 'as': 'Assamese',
    'az': 'Azerbaijani', 'ba': 'Bashkir', 'be': 'Belarusian', 'bg': 'Bulgarian',
    'bn': 'Bengali', 'bo': 'Tibetan', 'br': 'Breton', 'bs': 'Bosnian',
    'ca': 'Catalan', 'cs': 'Czech', 'cy': 'Welsh', 'da': 'Danish',
    'de': 'German', 'el': 'Greek', 'en': 'English', 'es': 'Spanish',
    'et': 'Estonian', 'eu': 'Basque', 'fa': 'Persian', 'fi': 'Finnish',
    'fo': 'Faroese', 'fr': 'French', 'gl': 'Galician', 'gu': 'Gujarati',
    'ha': 'Hausa', 'haw': 'Hawaiian', 'he': 'Hebrew', 'hi': 'Hindi',
    'hr': 'Croatian', 'ht': 'Haitian Creole', 'hu': 'Hungarian', 'hy': 'Armenian',
    'id': 'Indonesian', 'is': 'Icelandic', 'it': 'Italian', 'ja': 'Japanese',
    'jw': 'Javanese', 'ka': 'Georgian', 'kk': 'Kazakh', 'km': 'Khmer',
    'kn': 'Kannada', 'ko': 'Korean', 'la': 'Latin', 'lb': 'Luxembourgish',
    'ln': 'Lingala', 'lo': 'Lao', 'lt': 'Lithuanian', 'lv': 'Latvian',
    'mg': 'Malagasy', 'mi': 'Maori', 'mk': 'Macedonian', 'ml': 'Malayalam',
    'mn': 'Mongolian', 'mr': 'Marathi', 'ms': 'Malay', 'mt': 'Maltese',
    'my': 'Burmese', 'ne': 'Nepali', 'nl': 'Dutch', 'nn': 'Norwegian Nynorsk',
    'no': 'Norwegian', 'oc': 'Occitan', 'pa': 'Punjabi', 'pl': 'Polish',
    'ps': 'Pashto', 'pt': 'Portuguese', 'ro': 'Romanian', 'ru': 'Russian',
    'sa': 'Sanskrit', 'sd': 'Sindhi', 'si': 'Sinhala', 'sk': 'Slovak',
    'sl': 'Slovenian', 'sn': 'Shona', 'so': 'Somali', 'sq': 'Albanian',
    'sr': 'Serbian', 'su': 'Sundanese', 'sv': 'Swedish', 'sw': 'Swahili',
    'ta': 'Tamil', 'te': 'Telugu', 'tg': 'Tajik', 'th': 'Thai',
    'tk': 'Turkmen', 'tl': 'Filipino (Tagalog)', 'tr': 'Turkish', 'tt': 'Tatar',
    'uk': 'Ukrainian', 'ur': 'Urdu', 'uz': 'Uzbek', 'vi': 'Vietnamese',
    'yi': 'Yiddish', 'yo': 'Yoruba', 'yue': 'Cantonese', 'zh': 'Chinese',
}

# Translatable display names. The explicit calls keep the names visible to
# makemessages.
LANGUAGE_LABELS = {
    'af': _('Afrikaans'), 'am': _('Amharic'), 'ar': _('Arabic'), 'as': _('Assamese'),
    'az': _('Azerbaijani'), 'ba': _('Bashkir'), 'be': _('Belarusian'), 'bg': _('Bulgarian'),
    'bn': _('Bengali'), 'bo': _('Tibetan'), 'br': _('Breton'), 'bs': _('Bosnian'),
    'ca': _('Catalan'), 'cs': _('Czech'), 'cy': _('Welsh'), 'da': _('Danish'),
    'de': _('German'), 'el': _('Greek'), 'en': _('English'), 'es': _('Spanish'),
    'et': _('Estonian'), 'eu': _('Basque'), 'fa': _('Persian'), 'fi': _('Finnish'),
    'fo': _('Faroese'), 'fr': _('French'), 'gl': _('Galician'), 'gu': _('Gujarati'),
    'ha': _('Hausa'), 'haw': _('Hawaiian'), 'he': _('Hebrew'), 'hi': _('Hindi'),
    'hr': _('Croatian'), 'ht': _('Haitian Creole'), 'hu': _('Hungarian'), 'hy': _('Armenian'),
    'id': _('Indonesian'), 'is': _('Icelandic'), 'it': _('Italian'), 'ja': _('Japanese'),
    'jw': _('Javanese'), 'ka': _('Georgian'), 'kk': _('Kazakh'), 'km': _('Khmer'),
    'kn': _('Kannada'), 'ko': _('Korean'), 'la': _('Latin'), 'lb': _('Luxembourgish'),
    'ln': _('Lingala'), 'lo': _('Lao'), 'lt': _('Lithuanian'), 'lv': _('Latvian'),
    'mg': _('Malagasy'), 'mi': _('Maori'), 'mk': _('Macedonian'), 'ml': _('Malayalam'),
    'mn': _('Mongolian'), 'mr': _('Marathi'), 'ms': _('Malay'), 'mt': _('Maltese'),
    'my': _('Burmese'), 'ne': _('Nepali'), 'nl': _('Dutch'), 'nn': _('Norwegian Nynorsk'),
    'no': _('Norwegian'), 'oc': _('Occitan'), 'pa': _('Punjabi'), 'pl': _('Polish'),
    'ps': _('Pashto'), 'pt': _('Portuguese'), 'ro': _('Romanian'), 'ru': _('Russian'),
    'sa': _('Sanskrit'), 'sd': _('Sindhi'), 'si': _('Sinhala'), 'sk': _('Slovak'),
    'sl': _('Slovenian'), 'sn': _('Shona'), 'so': _('Somali'), 'sq': _('Albanian'),
    'sr': _('Serbian'), 'su': _('Sundanese'), 'sv': _('Swedish'), 'sw': _('Swahili'),
    'ta': _('Tamil'), 'te': _('Telugu'), 'tg': _('Tajik'), 'th': _('Thai'),
    'tk': _('Turkmen'), 'tl': _('Filipino (Tagalog)'), 'tr': _('Turkish'), 'tt': _('Tatar'),
    'uk': _('Ukrainian'), 'ur': _('Urdu'), 'uz': _('Uzbek'), 'vi': _('Vietnamese'),
    'yi': _('Yiddish'), 'yo': _('Yoruba'), 'yue': _('Cantonese'), 'zh': _('Chinese'),
}

ALL_CODES = tuple(sorted(LANGUAGE_NAMES_EN, key=lambda c: LANGUAGE_NAMES_EN[c]))

# Choices for model fields and the admin: every known language, by English name.
LANGUAGE_CHOICES = [(code, LANGUAGE_LABELS[code]) for code in ALL_CODES]

# Languages offered to users until an administrator changes the list.
DEFAULT_ENABLED = ['cs', 'en']
FALLBACK_LANGUAGE = 'cs'

# --- Which model supports which language ------------------------------------

# NVIDIA Parakeet TDT 0.6B v3 and Canary 1B v2: 25 European languages.
NEMO_LANGUAGES = frozenset({
    'bg', 'hr', 'cs', 'da', 'nl', 'en', 'et', 'fi', 'fr', 'de', 'el', 'hu', 'it',
    'lv', 'lt', 'mt', 'pl', 'pt', 'ro', 'sk', 'sl', 'es', 'sv', 'ru', 'uk',
})

# Qwen3-ASR: code -> the language name its API expects.
QWEN_LANGUAGE_NAMES = {
    'zh': 'Chinese', 'en': 'English', 'yue': 'Cantonese', 'ar': 'Arabic',
    'de': 'German', 'fr': 'French', 'es': 'Spanish', 'pt': 'Portuguese',
    'id': 'Indonesian', 'it': 'Italian', 'ko': 'Korean', 'ru': 'Russian',
    'th': 'Thai', 'vi': 'Vietnamese', 'ja': 'Japanese', 'tr': 'Turkish',
    'hi': 'Hindi', 'ms': 'Malay', 'nl': 'Dutch', 'sv': 'Swedish',
    'da': 'Danish', 'fi': 'Finnish', 'pl': 'Polish', 'cs': 'Czech',
    'tl': 'Filipino', 'fa': 'Persian', 'el': 'Greek', 'ro': 'Romanian',
    'hu': 'Hungarian', 'mk': 'Macedonian',
}

# Google Cloud Speech-to-Text needs a locale, not a bare language code.
GOOGLE_LOCALES = {
    'ar': 'ar-EG', 'bg': 'bg-BG', 'bn': 'bn-BD', 'ca': 'ca-ES', 'cs': 'cs-CZ',
    'da': 'da-DK', 'de': 'de-DE', 'el': 'el-GR', 'en': 'en-US', 'es': 'es-ES',
    'et': 'et-EE', 'fa': 'fa-IR', 'fi': 'fi-FI', 'fr': 'fr-FR', 'he': 'iw-IL',
    'hi': 'hi-IN', 'hr': 'hr-HR', 'hu': 'hu-HU', 'id': 'id-ID', 'it': 'it-IT',
    'ja': 'ja-JP', 'ko': 'ko-KR', 'lt': 'lt-LT', 'lv': 'lv-LV', 'ms': 'ms-MY',
    'nl': 'nl-NL', 'no': 'no-NO', 'pl': 'pl-PL', 'pt': 'pt-PT', 'ro': 'ro-RO',
    'ru': 'ru-RU', 'sk': 'sk-SK', 'sl': 'sl-SI', 'sr': 'sr-RS', 'sv': 'sv-SE',
    'sw': 'sw-KE', 'ta': 'ta-IN', 'te': 'te-IN', 'th': 'th-TH', 'tl': 'fil-PH',
    'tr': 'tr-TR', 'uk': 'uk-UA', 'ur': 'ur-PK', 'vi': 'vi-VN',
    'yue': 'yue-Hant-HK', 'zh': 'cmn-Hans-CN',
    'af': 'af-ZA', 'sq': 'sq-AL', 'am': 'am-ET', 'hy': 'hy-AM', 'as': 'as-IN',
    'az': 'az-AZ', 'eu': 'eu-ES', 'gl': 'gl-ES', 'ka': 'ka-GE', 'gu': 'gu-IN',
    'ha': 'ha-NG', 'is': 'is-IS', 'jw': 'jv-ID', 'kn': 'kn-IN', 'kk': 'kk-KZ',
    'km': 'km-KH', 'lo': 'lo-LA', 'lb': 'lb-LU', 'mk': 'mk-MK', 'ml': 'ml-IN',
    'mt': 'mt-MT', 'mi': 'mi-NZ', 'mr': 'mr-IN', 'mn': 'mn-MN', 'my': 'my-MM',
    'ne': 'ne-NP', 'pa': 'pa-Guru-IN', 'uz': 'uz-UZ', 'cy': 'cy-GB', 'yo': 'yo-NG',
}

# Languages for which WhisperX ships a word-alignment model (version in
# requirements.txt). Other languages are transcribed with segment-level
# timestamps; the task falls back automatically, this set is informational.
WHISPERX_ALIGNMENT_LANGUAGES = frozenset({
    'de', 'en', 'es', 'fr', 'it',
    'ar', 'ca', 'cs', 'da', 'el', 'eu', 'fa', 'fi', 'gl', 'he', 'hi', 'hr', 'hu',
    'ja', 'ka', 'ko', 'lv', 'ml', 'nl', 'nn', 'no', 'pl', 'pt', 'ro', 'ru', 'sk',
    'sl', 'sv', 'te', 'tl', 'tr', 'uk', 'ur', 'vi', 'zh',
})

# Model key -> set of supported language codes. A model that is not listed
# takes any language of the master list (the Whisper family) or passes the
# code on to a provider whose list we do not track (see the documentation).
MODEL_LANGUAGES = {
    'nvidia-parakeet': NEMO_LANGUAGES,
    'nvidia-canary-1b-v2': NEMO_LANGUAGES,
    'parakeet-ultra': NEMO_LANGUAGES,
    'phonon-2.5': NEMO_LANGUAGES,
    'qwen3-asr-1.7b': frozenset(QWEN_LANGUAGE_NAMES),
    'google-stt': frozenset(GOOGLE_LOCALES),
}


def is_known(code):
    return code in LANGUAGE_NAMES_EN


def english_name(code):
    """English name of a language code; the code itself when unknown."""
    return LANGUAGE_NAMES_EN.get(code, code)


def label(code):
    """Translatable display name of a language code."""
    return LANGUAGE_LABELS.get(code, code)


def model_supports(model_key, code):
    """True when the model can transcribe the language (or we do not track it)."""
    supported = MODEL_LANGUAGES.get(model_key)
    return supported is None or code in supported


def google_locale(code):
    """Locale for Google Cloud Speech-to-Text; None when we have no mapping."""
    return GOOGLE_LOCALES.get(code)


def qwen_language(code):
    """Language name for Qwen3-ASR; None lets the model detect the language."""
    return QWEN_LANGUAGE_NAMES.get(code)


def enabled_codes(site_settings=None):
    """Language codes offered to users, in the order of the master list.

    An empty list in Site Settings means every known language.
    """
    if site_settings is None:
        from core.models import SiteSettings
        site_settings = SiteSettings.get()
    configured = getattr(site_settings, 'enabled_transcription_languages', None)
    if not configured:
        return list(ALL_CODES)
    wanted = {c for c in configured if is_known(c)}
    return [c for c in ALL_CODES if c in wanted] or list(DEFAULT_ENABLED)


def enabled_choices(site_settings=None):
    """(code, label) pairs offered to users, sorted by the translated name."""
    pairs = [(c, str(label(c))) for c in enabled_codes(site_settings)]
    return sorted(pairs, key=lambda p: p[1].casefold())


def is_enabled(code, site_settings=None):
    return code in enabled_codes(site_settings)


def default_code(site_settings=None, preferred=None):
    """Language preselected in forms: the preferred one (for example the
    interface language) when it is offered, else Czech, else the first one."""
    codes = enabled_codes(site_settings)
    for candidate in (preferred, FALLBACK_LANGUAGE):
        if candidate and candidate in codes:
            return candidate
    return codes[0]
