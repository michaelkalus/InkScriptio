"""One rule for which transcription method (model + strategy) a user may use.

The web UI, the REST API and other entry points ask this module, so none of
them can use a model or a strategy that the administrator did not allow.

- allowed_methods(): the local and cloud models the user may choose now.
- check_method(): raises MethodNotAllowed when a given choice is not allowed.
- resolve_method(): turns an optional choice into a Method. An explicit model
  or strategy is never replaced; only the stored defaults are, and only by an
  allowed local model.

core/models.py and core/utils.py import CLOUD_MODELS inside functions, because
this module imports core.models at load time.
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
    if value in STRATEGY_ALIASES:
        return STRATEGY_ALIASES[value]
    if value in (LOCAL, CLOUD):
        return Transcription.Strategy(value)
    raise MethodNotAllowed('unknown_strategy')


def _enabled_local(site):
    return [key for key, _label in site.get_local_model_choices() if key in LOCAL_MODELS]


def _enabled_cloud(site):
    return [key for key, _label in site.get_cloud_model_choices() if key in CLOUD_MODELS]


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
    if model not in Transcription.WhisperModel.values:
        raise MethodNotAllowed('unknown_model')
    if strategy == CLOUD:
        if user.profile.is_transcription_secure:
            raise MethodNotAllowed('secure_mode')
        if model not in _enabled_cloud(site):
            raise MethodNotAllowed('model_not_allowed')
    else:
        if model not in _enabled_local(site):
            raise MethodNotAllowed('model_not_allowed')
        if not is_whisper_model_available(model):
            raise MethodNotAllowed('model_missing')
    if language and not transcription_languages.model_supports(model, language):
        raise MethodNotAllowed('language_unsupported')


def resolve_method(user, model=None, strategy=None, language=None, site=None):
    """The method to use; an explicit model or strategy is never replaced."""
    site = site or SiteSettings.get()

    if model is not None and strategy is not None:
        check_method(user, model, strategy, language, site)
        return Method(model, _strategy(strategy))

    if model is not None:
        if model not in Transcription.WhisperModel.values:
            raise MethodNotAllowed('unknown_model')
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
        default_model = user.profile.effective_default_model
        if default_model in candidates:
            model = default_model
        elif candidates:
            model = candidates[0]
        else:
            raise MethodNotAllowed('none_available')
        check_method(user, model, strategy, language, site)
        return Method(model, strategy)

    profile = user.profile
    default_model = profile.effective_default_model
    default_strategy = profile.effective_default_strategy
    try:
        check_method(user, default_model, default_strategy, None, site)
    except MethodNotAllowed:
        pass
    else:
        if language and not transcription_languages.model_supports(default_model, language):
            raise MethodNotAllowed('language_unsupported')
        return Method(default_model, _strategy(default_strategy))

    local = allowed_methods(user, site)['local']
    for candidate in [site.default_model] + local:
        if candidate not in local:
            continue
        if language and not transcription_languages.model_supports(candidate, language):
            continue
        return Method(candidate, LOCAL, replaced_default=True)
    raise MethodNotAllowed('none_available')
