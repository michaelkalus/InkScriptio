"""One rule for the allowed transcription method (core/transcription_policy.py)."""
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase

from core import transcription_policy as policy
from core.models import SiteSettings, Transcription
from core.transcription_policy import Method, MethodNotAllowed

TURBO = 'turbo'
SMALL = 'small'
PARAKEET = 'nvidia-parakeet'
DEEPGRAM = 'deepgram-nova3'
GOOGLE = 'google-stt'
OPENAI = 'openai-whisper'


class TranscriptionPolicyTest(TestCase):
    def setUp(self):
        patcher = mock.patch(
            'core.transcription_policy.is_whisper_model_available', return_value=True)
        self.available = patcher.start()
        self.addCleanup(patcher.stop)

        self.site = SiteSettings.get()
        self.site.enabled_local_models = [TURBO, PARAKEET]
        self.site.enabled_cloud_models = [DEEPGRAM, GOOGLE]
        self.site.default_model = TURBO
        self.site.default_strategy = Transcription.Strategy.LOCAL
        self.site.secure_mode_transcription = False
        self.site.save()

        self.user = User.objects.create_user('policy', 'policy@example.com', 'pw')
        self.set_profile(model=PARAKEET, strategy=Transcription.Strategy.LOCAL)

    def set_profile(self, model=None, strategy=None, secure=None):
        profile = self.user.profile
        if model is not None:
            profile.default_model = model
        if strategy is not None:
            profile.default_strategy = strategy
        if secure is not None:
            profile.secure_mode_transcription_user = secure
        profile.save()

    def save_site(self, **fields):
        for name, value in fields.items():
            setattr(self.site, name, value)
        self.site.save()

    def assert_reason(self, reason, func, *args, **kwargs):
        with self.assertRaises(MethodNotAllowed) as ctx:
            func(*args, **kwargs)
        self.assertEqual(ctx.exception.reason, reason)

    # --- allowed_methods ----------------------------------------------------

    def test_allowed_methods_hides_cloud_in_secure_mode(self):
        self.assertEqual(policy.allowed_methods(self.user),
                         {'local': [TURBO, PARAKEET], 'cloud': [DEEPGRAM, GOOGLE]})
        self.set_profile(secure=True)
        self.assertEqual(policy.allowed_methods(self.user),
                         {'local': [TURBO, PARAKEET], 'cloud': []})

    def test_allowed_methods_drops_missing_local_model(self):
        self.available.side_effect = lambda key: key != TURBO
        self.assertEqual(policy.allowed_methods(self.user)['local'], [PARAKEET])
        self.assert_reason('model_missing', policy.check_method,
                           self.user, TURBO, policy.LOCAL)

    # --- check_method -------------------------------------------------------

    def test_check_rejects_cloud_in_secure_mode(self):
        policy.check_method(self.user, DEEPGRAM, policy.CLOUD)
        self.set_profile(secure=True)
        self.assert_reason('secure_mode', policy.check_method,
                           self.user, DEEPGRAM, policy.CLOUD)

    def test_check_rejects_disabled_model(self):
        self.assert_reason('model_not_allowed', policy.check_method,
                           self.user, SMALL, policy.LOCAL)
        self.assert_reason('model_not_allowed', policy.check_method,
                           self.user, OPENAI, policy.CLOUD)
        self.assert_reason('unknown_model', policy.check_method,
                           self.user, 'no-such-model', policy.LOCAL)

    def test_check_rejects_model_of_other_strategy(self):
        self.assert_reason('model_not_allowed', policy.check_method,
                           self.user, TURBO, policy.CLOUD)
        self.assert_reason('model_not_allowed', policy.check_method,
                           self.user, DEEPGRAM, policy.LOCAL)

    def test_check_rejects_unsupported_language(self):
        policy.check_method(self.user, TURBO, policy.LOCAL, language='ja')
        policy.check_method(self.user, PARAKEET, policy.LOCAL, language='cs')
        self.assert_reason('language_unsupported', policy.check_method,
                           self.user, PARAKEET, policy.LOCAL, language='ja')

    # --- resolve_method -----------------------------------------------------

    def test_resolve_defaults_unchanged_when_allowed(self):
        self.assertEqual(policy.resolve_method(self.user),
                         Method(PARAKEET, policy.LOCAL, replaced_default=False))
        self.assertEqual(policy.resolve_method(self.user, language='cs'),
                         Method(PARAKEET, policy.LOCAL))
        # Allowed defaults are not replaced just because of the language.
        self.assert_reason('language_unsupported', policy.resolve_method,
                           self.user, language='ja')

    def test_resolve_replaces_disabled_default_with_site_default_local(self):
        self.save_site(default_model=PARAKEET)
        self.set_profile(model=SMALL)
        self.assertEqual(policy.resolve_method(self.user),
                         Method(PARAKEET, policy.LOCAL, replaced_default=True))

    def test_resolve_replaces_cloud_default_in_secure_mode_with_local(self):
        self.set_profile(model=DEEPGRAM, strategy=Transcription.Strategy.CLOUD)
        self.assertEqual(policy.resolve_method(self.user), Method(DEEPGRAM, policy.CLOUD))
        self.set_profile(secure=True)
        self.assertEqual(policy.resolve_method(self.user),
                         Method(TURBO, policy.LOCAL, replaced_default=True))

    def test_resolve_never_replaces_explicit_choice(self):
        self.assert_reason('model_not_allowed', policy.resolve_method,
                           self.user, model=SMALL, strategy='local')
        self.assert_reason('model_not_allowed', policy.resolve_method,
                           self.user, model=SMALL)
        self.assert_reason('language_unsupported', policy.resolve_method,
                           self.user, model=PARAKEET, language='ja')
        self.set_profile(secure=True)
        self.assert_reason('secure_mode', policy.resolve_method,
                           self.user, strategy='cloud')
        self.assert_reason('secure_mode', policy.resolve_method,
                           self.user, model=DEEPGRAM)

    def test_resolve_model_only_infers_strategy(self):
        self.assertEqual(policy.resolve_method(self.user, model=DEEPGRAM),
                         Method(DEEPGRAM, policy.CLOUD))
        self.assertEqual(policy.resolve_method(self.user, model=TURBO),
                         Method(TURBO, policy.LOCAL))

    def test_resolve_none_available_raises(self):
        self.save_site(enabled_local_models=[TURBO])
        self.set_profile(model=SMALL)
        self.available.return_value = False
        self.assert_reason('none_available', policy.resolve_method, self.user)

    def test_resolve_aliases_local_and_cloud(self):
        self.assertEqual(policy.resolve_method(self.user, model=TURBO, strategy='local'),
                         Method(TURBO, policy.LOCAL))
        self.assertEqual(policy.resolve_method(self.user, model=TURBO, strategy='local_secure'),
                         Method(TURBO, policy.LOCAL))
        self.assertEqual(policy.resolve_method(self.user, model=GOOGLE, strategy='cloud_fast'),
                         Method(GOOGLE, policy.CLOUD))
        # Strategy only: the default model is not a cloud model, so the first cloud one.
        self.assertEqual(policy.resolve_method(self.user, strategy='cloud'),
                         Method(DEEPGRAM, policy.CLOUD))
        # Strategy only: the default model when it is allowed for that strategy.
        self.assertEqual(policy.resolve_method(self.user, strategy='local'),
                         Method(PARAKEET, policy.LOCAL))
        self.assert_reason('unknown_strategy', policy.resolve_method,
                           self.user, model=TURBO, strategy='fast')
        self.assert_reason('unknown_strategy', policy.check_method,
                           self.user, TURBO, 'fast')

    def test_cloud_key_in_local_list_is_not_a_local_method(self):
        self.save_site(enabled_local_models=[TURBO, GOOGLE])
        self.assertEqual(policy.allowed_methods(self.user)['local'], [TURBO])
        self.assert_reason('model_not_allowed', policy.check_method,
                           self.user, GOOGLE, policy.LOCAL)

    def test_local_key_in_cloud_list_is_not_a_cloud_method(self):
        self.save_site(enabled_cloud_models=[DEEPGRAM, TURBO])
        self.assertEqual(policy.allowed_methods(self.user)['cloud'], [DEEPGRAM])
        self.assert_reason('model_not_allowed', policy.check_method,
                           self.user, TURBO, policy.CLOUD)

    def test_replacement_skips_model_that_lacks_the_language(self):
        self.save_site(default_model=PARAKEET, enabled_local_models=[PARAKEET, TURBO])
        self.set_profile(model=SMALL)
        self.assertEqual(policy.resolve_method(self.user, language='ja'),
                         Method(TURBO, policy.LOCAL, replaced_default=True))

    def test_replacement_never_returns_cloud_even_when_site_default_is_cloud(self):
        # A cloud key typed into the local list must not count either.
        self.save_site(default_model=DEEPGRAM, enabled_local_models=[DEEPGRAM, TURBO])
        self.set_profile(model='')
        self.assertEqual(policy.resolve_method(self.user),
                         Method(TURBO, policy.LOCAL, replaced_default=True))

    # --- strategy only with a language -------------------------------------

    def test_strategy_only_picks_a_model_that_supports_the_language(self):
        self.save_site(enabled_local_models=[PARAKEET, TURBO])
        self.set_profile(model=SMALL)
        self.assertEqual(policy.resolve_method(self.user, strategy='local', language='ja'),
                         Method(TURBO, policy.LOCAL, replaced_default=False))

    def test_strategy_only_skips_default_that_lacks_the_language(self):
        # The default (Parakeet) is allowed for local but has no Japanese.
        self.assertEqual(policy.resolve_method(self.user, strategy='local', language='ja'),
                         Method(TURBO, policy.LOCAL, replaced_default=False))
        self.assertEqual(policy.resolve_method(self.user, strategy='local', language='cs'),
                         Method(PARAKEET, policy.LOCAL))

    def test_strategy_only_raises_when_no_model_supports_the_language(self):
        self.save_site(enabled_local_models=[PARAKEET])
        self.assert_reason('language_unsupported', policy.resolve_method,
                           self.user, strategy='local', language='ja')
        self.save_site(enabled_cloud_models=[GOOGLE])
        self.assert_reason('language_unsupported', policy.resolve_method,
                           self.user, strategy='cloud', language='xx')

    # --- language fallback for the stored defaults -------------------------

    def test_language_fallback_off_keeps_raising(self):
        # Default Parakeet is allowed but has no Japanese.
        self.assert_reason('language_unsupported', policy.resolve_method,
                           self.user, language='ja')
        self.assert_reason('language_unsupported', policy.resolve_method,
                           self.user, language='ja', language_fallback=False)

    def test_language_fallback_picks_a_local_model_that_supports_the_language(self):
        self.assertEqual(
            policy.resolve_method(self.user, language='ja', language_fallback=True),
            Method(TURBO, policy.LOCAL, replaced_default=True))
        # A default that supports the language is kept.
        self.assertEqual(
            policy.resolve_method(self.user, language='cs', language_fallback=True),
            Method(PARAKEET, policy.LOCAL))

    def test_language_fallback_never_returns_cloud(self):
        self.save_site(enabled_local_models=[PARAKEET], enabled_cloud_models=[GOOGLE])
        self.set_profile(model=PARAKEET, strategy=Transcription.Strategy.LOCAL)
        self.assert_reason('language_unsupported', policy.resolve_method,
                           self.user, language='ja', language_fallback=True)

    def test_language_fallback_raises_when_no_local_model_supports_it(self):
        self.save_site(enabled_local_models=[PARAKEET])
        self.assert_reason('language_unsupported', policy.resolve_method,
                           self.user, language='ja', language_fallback=True)

    # --- secure mode comes first for a cloud strategy ---------------------

    def test_secure_mode_is_checked_before_the_model(self):
        self.set_profile(secure=True)
        for model in ('no-such-model', SMALL, TURBO, 1):
            for strategy in ('cloud', policy.CLOUD):
                self.assert_reason('secure_mode', policy.check_method,
                                   self.user, model, strategy)
                self.assert_reason('secure_mode', policy.resolve_method,
                                   self.user, model=model, strategy=strategy)

    # --- non-string input ---------------------------------------------------

    def test_non_string_input_raises_method_not_allowed(self):
        for bad in (['local'], {'local': 1}, 1):
            self.assert_reason('unknown_strategy', policy.check_method,
                               self.user, TURBO, bad)
            self.assert_reason('unknown_strategy', policy.resolve_method,
                               self.user, strategy=bad)
            self.assert_reason('unknown_strategy', policy.resolve_method,
                               self.user, model=TURBO, strategy=bad)
        for bad in ([TURBO], {TURBO: 1}, 1, True):
            self.assert_reason('unknown_model', policy.check_method,
                               self.user, bad, policy.LOCAL)
            self.assert_reason('unknown_model', policy.resolve_method,
                               self.user, model=bad)
            self.assert_reason('unknown_model', policy.resolve_method,
                               self.user, model=bad, strategy='local')
        for bad in (['ja'], {'ja': 1}, 1):
            self.assert_reason('language_unsupported', policy.check_method,
                               self.user, TURBO, policy.LOCAL, language=bad)
            self.assert_reason('language_unsupported', policy.resolve_method,
                               self.user, language=bad)
            self.assert_reason('language_unsupported', policy.resolve_method,
                               self.user, strategy='local', language=bad)
            self.assert_reason('language_unsupported', policy.resolve_method,
                               self.user, model=TURBO, language=bad)

    def test_secure_user_cannot_use_cloud_key_typed_into_local_list(self):
        self.save_site(enabled_local_models=[TURBO, DEEPGRAM])
        self.set_profile(secure=True)
        allowed = policy.allowed_methods(self.user)
        self.assertNotIn(DEEPGRAM, allowed['local'])
        self.assertNotIn(DEEPGRAM, allowed['cloud'])
        self.assert_reason('model_not_allowed', policy.check_method,
                           self.user, DEEPGRAM, 'local')
        self.assert_reason('model_not_allowed', policy.resolve_method,
                           self.user, model=DEEPGRAM, strategy='local')

    def test_superuser_is_exempt_from_secure_mode_as_today(self):
        self.save_site(secure_mode_transcription=True)
        self.assertEqual(policy.allowed_methods(self.user)['cloud'], [])
        admin = User.objects.create_superuser('root', 'root@example.com', 'pw')
        self.assertEqual(policy.allowed_methods(admin)['cloud'], [DEEPGRAM, GOOGLE])
        policy.check_method(admin, DEEPGRAM, policy.CLOUD)
