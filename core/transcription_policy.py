"""One rule for which transcription method (model + strategy) a user may use.

The web UI, the REST API and other entry points ask this module, so none of
them can use a model or a strategy that the administrator did not allow.

- allowed_methods(): the local and cloud models the user may choose now.
- check_method(): raises MethodNotAllowed when a given choice is not allowed.
- is_local_model_enabled(): the worker's run-time check of the enabled local list.
- resolve_method(): turns an optional choice into a Method. An explicit model
  or strategy is never replaced; only the stored defaults are, and only by an
  allowed local model.

The site argument only overrides the model lists and the site default model;
secure mode and the profile defaults are always read from the stored settings.
Input that is not a string (or None for the language) is refused with
MethodNotAllowed, never with a TypeError.

The policy does not check whether a language is enabled in Site Settings;
callers normalise or validate the language first (web forms validate it, the
API replaces a disabled language by the default).

core/models.py, core/utils.py and core/tasks.py import CLOUD_MODELS inside
functions, because this module imports core.models at load time.
"""
from dataclasses import dataclass

from . import languages as transcription_languages
from .models import SiteSettings, Transcription
from .utils import is_whisper_model_available

LOCAL = Transcription.Strategy.LOCAL
CLOUD = Transcription.Strategy.CLOUD
STRATEGY_ALIASES = {'local': LOCAL, 'cloud': CLOUD}

CLOUD_MODELS = frozenset({'openai-whisper', 'google-stt', 'elevenlabs-stt', 'deepgram-nova3'})
LOCAL_MODELS = frozenset(
    key for key in Transcription.WhisperModel.values if key not in CLOUD_MODELS
)


@dataclass(frozen=True)
class Method:
    model: str
    strategy: str
    replaced_default: bool = False


class MethodNotAllowed(Exception):
    REASONS = (
        'unknown_strategy', 'unknown_model', 'secure_mode', 'model_not_allowed',
        'model_missing', 'language_unsupported', 'none_available',
    )

    def __init__(self, reason):
        if reason not in self.REASONS:
            raise ValueError(f'unknown reason: {reason}')
        super().__init__(reason)
        self.reason = reason


def _strategy(value):
    """Stored strategy value for an alias or a stored value."""
    if not isinstance(value, str):
        raise MethodNotAllowed('unknown_strategy')
    if value in STRATEGY_ALIASES:
        return STRATEGY_ALIASES[value]
    if value in (LOCAL, CLOUD):
        return Transcription.Strategy(value)
    raise MethodNotAllowed('unknown_strategy')


def _check_model_type(model):
    if not isinstance(model, str) or model not in Transcription.WhisperModel.values:
        raise MethodNotAllowed('unknown_model')


def _check_language_type(language):
    if language is not None and not isinstance(language, str):
        raise MethodNotAllowed('language_unsupported')


def _supports(model, language):
    return not language or transcription_languages.model_supports(model, language)


def _enabled_local(site):
    return [key for key, _label in site.get_local_model_choices(include_unbuilt=True) if key in LOCAL_MODELS]


def _enabled_cloud(site):
    return [key for key, _label in site.get_cloud_model_choices() if key in CLOUD_MODELS]


def is_local_model_enabled(model, site=None):
    """False only for a known local model missing from the administrator's enabled list.

    An empty list enables every local model. Availability, language and the
    macOS worker filter are not checked here (the worker re-check uses this).
    """
    if model not in LOCAL_MODELS:
        return True
    site = site or SiteSettings.get()
    return not site.enabled_local_models or model in site.enabled_local_models


def allowed_methods(user, site=None):
    """{'local': [model keys], 'cloud': [model keys]} the user may use now."""
    site = site or SiteSettings.get()
    local = [key for key in _enabled_local(site) if is_whisper_model_available(key)]
    cloud = [] if user.profile.is_transcription_secure else _enabled_cloud(site)
    return {'local': local, 'cloud': cloud}


def check_method(user, model, strategy, language=None, site=None):
    """Raise MethodNotAllowed unless the user may transcribe with this method."""
    site = site or SiteSettings.get()
    strategy = _strategy(strategy)
    # Secure mode first: a cloud request in secure mode is refused whatever the model.
    if strategy == CLOUD and user.profile.is_transcription_secure:
        raise MethodNotAllowed('secure_mode')
    _check_model_type(model)
    _check_language_type(language)
    if strategy == CLOUD:
        if model not in _enabled_cloud(site):
            raise MethodNotAllowed('model_not_allowed')
    else:
        if model not in _enabled_local(site):
            raise MethodNotAllowed('model_not_allowed')
        if not is_whisper_model_available(model):
            raise MethodNotAllowed('model_missing')
    if not _supports(model, language):
        raise MethodNotAllowed('language_unsupported')


def resolve_method(user, model=None, strategy=None, language=None, site=None,
                   language_fallback=False):
    """The method to use; an explicit model or strategy is never replaced.

    With neither model nor strategy the stored defaults are used. Allowed defaults
    whose model lacks the language raise language_unsupported, unless
    language_fallback is True: then they are replaced by an allowed local model
    that supports the language, as disallowed defaults are.
    """
    site = site or SiteSettings.get()
    _check_language_type(language)

    if model is not None and strategy is not None:
        check_method(user, model, strategy, language, site)
        return Method(model, _strategy(strategy))

    if model is not None:
        _check_model_type(model)
        allowed = allowed_methods(user, site)
        if model in allowed['local']:
            strategy = LOCAL
        elif model in allowed['cloud']:
            strategy = CLOUD
        else:
            # Not allowed anywhere: check against its own family for the reason.
            strategy = CLOUD if model in CLOUD_MODELS else LOCAL
        check_method(user, model, strategy, language, site)
        return Method(model, strategy)

    if strategy is not None:
        strategy = _strategy(strategy)
        if strategy == CLOUD and user.profile.is_transcription_secure:
            raise MethodNotAllowed('secure_mode')
        candidates = allowed_methods(user, site)['local' if strategy == LOCAL else 'cloud']
        if not candidates:
            raise MethodNotAllowed('none_available')
        default_model = user.profile.effective_default_model
        if default_model in candidates and _supports(default_model, language):
            model = default_model
        else:
            model = next((key for key in candidates if _supports(key, language)), None)
            if model is None:
                raise MethodNotAllowed('language_unsupported')
        check_method(user, model, strategy, language, site)
        return Method(model, strategy)

    profile = user.profile
    default_model = profile.effective_default_model
    default_strategy = profile.effective_default_strategy
    defaults_allowed = False
    try:
        check_method(user, default_model, default_strategy, None, site)
        defaults_allowed = True
    except MethodNotAllowed:
        pass
    if defaults_allowed:
        if _supports(default_model, language):
            return Method(default_model, _strategy(default_strategy))
        if not language_fallback:
            raise MethodNotAllowed('language_unsupported')

    local = allowed_methods(user, site)['local']
    for candidate in [site.default_model] + local:
        if candidate not in local:
            continue
        if not _supports(candidate, language):
            continue
        return Method(candidate, LOCAL, replaced_default=True)
    raise MethodNotAllowed('language_unsupported' if defaults_allowed else 'none_available')
