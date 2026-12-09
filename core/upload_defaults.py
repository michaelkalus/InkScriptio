"""Defaults for uploading straight from the dashboard.

The dashboard drop zone submits the user's default model, strategy and language
as hidden fields. Those defaults can be stale (model disabled by the admin,
secure mode switched on, language not supported by the model), so they are
resolved and validated here; the drop zone is only offered when they would
pass the same checks as the full upload form. The upload view validates the
submitted values again, because the policy can change between page load and
submit.
"""
from django.utils.translation import get_language

from . import languages as transcription_languages
from .models import SiteSettings, Transcription
from .utils import is_whisper_model_available


def resolve_quick_upload_defaults(user, site_settings=None):
    """Return the values the dashboard would submit, and whether they are usable.

    Keys: ok, reason, model, model_label, strategy, is_cloud, language,
    language_label, delete_after, notify.
    Quick upload is offered only for local processing: sending a recording to a
    third party always goes through the full form, where the choice is visible.
    """
    site = site_settings or SiteSettings.get()
    profile = user.profile

    strategy = profile.effective_default_strategy
    model = profile.effective_default_model
    language = transcription_languages.default_code(site, get_language())
    model_labels = dict(Transcription.WhisperModel.choices)

    result = {
        'ok': False,
        'reason': '',
        'model': model,
        'model_label': model_labels.get(model, model),
        'strategy': strategy,
        'is_cloud': strategy == Transcription.Strategy.CLOUD,
        'language': language,
        'language_label': transcription_languages.label(language) if language else '',
        'delete_after': profile.delete_file_after_transcription,
        'notify': profile.email_notifications,
    }

    if result['is_cloud']:
        result['reason'] = 'cloud'
        return result
    allowed = [key for key, _label in site.get_local_model_choices()]
    if model not in allowed:
        result['reason'] = 'model_not_allowed'
        return result
    if not is_whisper_model_available(model):
        result['reason'] = 'model_missing'
        return result
    if not language or not transcription_languages.is_enabled(language, site):
        result['reason'] = 'language_disabled'
        return result
    if not transcription_languages.model_supports(model, language):
        result['reason'] = 'language_unsupported'
        return result

    result['ok'] = True
    return result
