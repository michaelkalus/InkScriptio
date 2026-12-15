from django.core.exceptions import SuspiciousOperation
from django.test import SimpleTestCase

from accounts.oidc_claims import (
    SHARED_ISSUER_HOSTS, access_refusal, claim_email, claim_groups,
    email_domain, is_shared_issuer, merge_claims, normalize_domains,
    policy_list, provider_key, validate_id_token,
)

ISS = 'https://idp.example.com/realms/acme'
NOW = 1_800_000_000
OK = {'iss': ISS, 'aud': 'client', 'exp': NOW + 300, 'sub': 's'}


def check(**changes):
    payload = dict(OK)
    for key, value in changes.items():
        if value is KeyError:
            payload.pop(key, None)
        else:
            payload[key] = value
    validate_id_token(payload, ISS, 'client', now=NOW)


class ValidateIdTokenTests(SimpleTestCase):
    def test_accepted(self):
        check()
        check(aud=['client'])
        check(azp='client')
        check(exp=NOW - 30)

    def test_refused(self):
        cases = [
            dict(iss='https://other.example.com'),
            dict(iss=KeyError),
            dict(iss=ISS + '/'),
            dict(sub=KeyError), dict(sub=''), dict(sub=5),
            dict(aud='other'), dict(aud=['other']),
            dict(aud=['client', 'other'], azp='client'),
            dict(aud=[]), dict(aud=KeyError), dict(aud=5),
            dict(azp='other'),
            dict(exp=NOW - 61), dict(exp=KeyError), dict(exp='soon'),
            dict(exp=True), dict(exp=float('inf')), dict(exp=float('nan')),
        ]
        for case in cases:
            with self.subTest(case=case):
                with self.assertRaises(SuspiciousOperation):
                    check(**case)

    def test_fixed_messages(self):
        for case, msg in [(dict(iss='x'), 'iss'), (dict(sub=''), 'sub'),
                          (dict(aud='x'), 'aud'), (dict(azp='x'), 'azp'),
                          (dict(exp=1), 'exp')]:
            with self.assertRaises(SuspiciousOperation) as cm:
                check(**case)
            self.assertEqual(str(cm.exception), msg)

    def test_huge_int_exp_raises_only_suspicious(self):
        try:
            check(exp=int('9' * 400))
        except SuspiciousOperation:
            pass

    def test_non_dict_payload(self):
        for payload in ([], 'text', None, 5):
            with self.subTest(payload=payload):
                with self.assertRaises(SuspiciousOperation):
                    validate_id_token(payload, ISS, 'client', now=NOW)

    def test_empty_issuer_or_client_id_refused(self):
        with self.assertRaises(SuspiciousOperation):
            validate_id_token({'sub': 's', 'aud': [None], 'exp': NOW + 300},
                              None, None, now=NOW)
        with self.assertRaises(SuspiciousOperation):
            validate_id_token({'sub': 's', 'aud': 'client', 'exp': NOW + 300},
                              '', 'client', now=NOW)
        with self.assertRaises(SuspiciousOperation):
            validate_id_token({'iss': ISS, 'sub': 's', 'aud': '',
                               'exp': NOW + 300}, ISS, '', now=NOW)
        with self.assertRaises(SuspiciousOperation):
            validate_id_token({'iss': ISS, 'sub': 's', 'aud': [None],
                               'exp': NOW + 300}, ISS, None, now=NOW)

    def test_now_defaults_to_clock(self):
        validate_id_token(
            {'iss': ISS, 'aud': 'client', 'sub': 's', 'exp': 4_000_000_000},
            ISS, 'client')


class MergeClaimsTests(SimpleTestCase):
    def test_id_token_wins_and_userinfo_fills(self):
        out = merge_claims({'sub': 's', 'email': 'p@x.cz'},
                           {'sub': 's', 'email': 'u@x.cz', 'given_name': 'U'})
        self.assertEqual(out['sub'], 's')
        self.assertEqual(out['email'], 'p@x.cz')
        self.assertEqual(out['given_name'], 'U')

    def test_bad_userinfo(self):
        for info in ({'sub': 'other', 'email': 'u@x.cz'}, {'email': 'u@x.cz'},
                     [], 'text'):
            with self.subTest(info=info):
                with self.assertRaises(SuspiciousOperation) as cm:
                    merge_claims({'sub': 's'}, info)
                self.assertEqual(str(cm.exception), 'userinfo')

    def test_verified_flag_does_not_vouch_for_userinfo_address(self):
        out = merge_claims({'sub': 's', 'email_verified': True},
                           {'sub': 's', 'email': 'u@x.cz'})
        self.assertEqual(out['email'], 'u@x.cz')
        self.assertNotIn('email_verified', out)

    def test_userinfo_flag_does_not_vouch_for_token_address(self):
        out = merge_claims({'sub': 's', 'email': 'p@x.cz'},
                           {'sub': 's', 'email_verified': True})
        self.assertNotIn('email_verified', out)

    def test_pair_from_userinfo(self):
        out = merge_claims({'sub': 's'},
                           {'sub': 's', 'email': 'u@x.cz',
                            'email_verified': True})
        self.assertIs(out['email_verified'], True)

    def test_pair_from_token(self):
        out = merge_claims({'sub': 's', 'email': 'p@x.cz',
                            'email_verified': False},
                           {'sub': 's', 'email_verified': True})
        self.assertIs(out['email_verified'], False)

    def test_input_not_mutated(self):
        token = {'sub': 's'}
        merge_claims(token, {'sub': 's', 'name': 'N'})
        self.assertEqual(token, {'sub': 's'})


class ClaimEmailTests(SimpleTestCase):
    def test_cases(self):
        cases = [
            ({'email': 'a@b@x.cz'}, 'email', ''),
            ({'email': '@x.cz'}, 'email', ''),
            ({'email': 'a@localhost'}, 'email', ''),
            ({'email': 'a@.cz'}, 'email', ''),
            ({'email': 'a@x.'}, 'email', ''),
            ({'email': 'a@x.cz', 'email_verified': 'yes'}, 'email', ''),
            ({'upn': 'a@x.cz', 'email_verified': False}, 'upn', 'a@x.cz'),
            ({'email': ' Anna@Example.COM '}, 'email', 'anna@example.com'),
            ({'upn': 'a@x.cz'}, 'upn', 'a@x.cz'),
            ({'email': 'a@x.cz', 'email_verified': False}, 'email', ''),
            ({'email': 'a@x.cz', 'email_verified': 'false'}, 'email', ''),
            ({'email': 'a@x.cz', 'email_verified': 'true'}, 'email', 'a@x.cz'),
            ({'email': 'a@x.cz', 'email_verified': True}, 'email', 'a@x.cz'),
            ({'email': 'a@x.cz'}, 'email', 'a@x.cz'),
            ({'email': 123}, 'email', ''),
            ({}, 'email', ''),
        ]
        for claims, claim, expected in cases:
            with self.subTest(claims=claims):
                self.assertEqual(claim_email(claims, claim), expected)

    def test_verified_string_trimmed_case_insensitive(self):
        self.assertEqual(claim_email(
            {'email': 'a@x.cz', 'email_verified': ' TRUE '}, 'email'), 'a@x.cz')
        self.assertEqual(claim_email(
            {'email': 'a@x.cz', 'email_verified': ' False '}, 'email'), '')

    def test_require_verified(self):
        self.assertEqual(
            claim_email({'email': 'a@x.cz'}, 'email', require_verified=True), '')
        self.assertEqual(
            claim_email({'email': 'a@x.cz', 'email_verified': True}, 'email',
                        require_verified=True), 'a@x.cz')

    def test_require_verified_refuses_custom_claim(self):
        """email_verified only vouches for the standard email claim."""
        self.assertEqual(
            claim_email({'upn': 'a@x.cz'}, 'upn', require_verified=True), '')
        self.assertEqual(
            claim_email({'upn': 'a@x.cz', 'email_verified': True}, 'upn',
                        require_verified=True), '')
        self.assertEqual(claim_email({'upn': 'a@x.cz'}, 'upn'), 'a@x.cz')


class ClaimGroupsTests(SimpleTestCase):
    def test_cases(self):
        cases = [
            ({'groups': ['a', 'b']}, 'groups', ['a', 'b']),
            ({'groups': 'a'}, 'groups', ['a']),
            ({'groups': ['a', 1, None]}, 'groups', ['a']),
            ({'groups': ('a',)}, 'groups', ['a']),
            ({'realm_access': {'roles': ['r1']}}, 'realm_access.roles', ['r1']),
            ({}, 'groups', []),
            ({'groups': {'x': 1}}, 'groups', []),
            ({'groups': 5}, 'groups', []),
            ({'realm_access': 'x'}, 'realm_access.roles', []),
        ]
        for claims, path, expected in cases:
            with self.subTest(claims=claims):
                self.assertEqual(claim_groups(claims, path), expected)


class SmallHelpersTests(SimpleTestCase):
    def test_normalize_domains(self):
        self.assertEqual(
            normalize_domains([' Example.com', '@ACME.cz', '', 'example.com']),
            ['example.com', 'acme.cz'])

    def test_email_domain(self):
        self.assertEqual(email_domain('a@X.cz'), 'x.cz')
        for bad in ('@x.cz', 'a@b@x.cz', 'x.cz'):
            self.assertEqual(email_domain(bad), '')

    def test_policy_list(self):
        self.assertEqual(policy_list(['a', 'b']), ['a', 'b'])
        self.assertEqual(policy_list([]), [])
        for bad in ('abc', {'a': 1}, ['a', 5], ['a', ['b']], None):
            with self.subTest(bad=bad):
                self.assertIsNone(policy_list(bad))

    def test_policy_list_blank_entry_is_broken(self):
        for bad in ([' '], ['a', ''], ['a', ' ']):
            with self.subTest(bad=bad):
                self.assertIsNone(policy_list(bad))

    def test_provider_key(self):
        self.assertEqual(provider_key(
            'https://login.microsoftonline.com/tid/v2.0'), 'entra')
        self.assertEqual(provider_key('https://accounts.google.com'), 'google')
        self.assertEqual(provider_key(ISS), 'oidc')

    def test_shared_issuer(self):
        self.assertEqual(SHARED_ISSUER_HOSTS, frozenset({'accounts.google.com'}))
        self.assertTrue(is_shared_issuer('https://accounts.google.com'))
        self.assertFalse(is_shared_issuer(ISS))


GOOGLE = 'https://accounts.google.com'


class AccessRefusalTests(SimpleTestCase):
    def call(self, claims=None, issuer=ISS, email='a@example.com', groups=(),
             allowed_groups=(), allowed_domains=()):
        return access_refusal(
            claims or {}, issuer=issuer, email=email, groups=list(groups),
            allowed_groups=(allowed_groups if allowed_groups is None
                            else list(allowed_groups)),
            allowed_domains=(allowed_domains if allowed_domains is None
                             else list(allowed_domains)))

    def test_open(self):
        self.assertIsNone(self.call())

    def test_shared_issuer_needs_domain(self):
        self.assertEqual(
            self.call(issuer=GOOGLE, groups=['g1'], allowed_groups=['g1']),
            'shared_issuer_needs_domain')

    def test_domain(self):
        self.assertEqual(self.call(email='a@other.com',
                                   allowed_domains=['example.com']),
                         'domain_not_allowed')
        self.assertEqual(self.call(email='', allowed_domains=['example.com']),
                         'domain_not_allowed')
        self.assertIsNone(self.call(email='a@example.com',
                                    allowed_domains=['Example.com']))

    def test_hd(self):
        kw = dict(issuer=GOOGLE, allowed_domains=['example.com'])
        self.assertEqual(self.call(**kw), 'hd_not_allowed')
        self.assertIsNone(self.call({'hd': ' Example.COM '}, **kw))
        for hd in ('other.com', 5, ['example.com']):
            with self.subTest(hd=hd):
                self.assertEqual(self.call({'hd': hd}, **kw), 'hd_not_allowed')

    def test_invalid_policy(self):
        self.assertEqual(self.call(allowed_groups=None), 'policy_invalid')
        self.assertEqual(self.call(allowed_domains=None), 'policy_invalid')

    def test_junk_policies_are_invalid(self):
        self.assertEqual(self.call(allowed_domains=['@']), 'policy_invalid')
        self.assertEqual(self.call(allowed_domains=[' ']), 'policy_invalid')
        self.assertEqual(
            self.call(allowed_groups=policy_list([' ']),
                      allowed_domains=policy_list(['@'])),
            'policy_invalid')
        self.assertEqual(
            self.call(allowed_groups=policy_list([' '])), 'policy_invalid')

    def test_groups(self):
        self.assertEqual(self.call(groups=['g2'], allowed_groups=['g1']),
                         'group_not_allowed')
        self.assertEqual(self.call(groups=['G1'], allowed_groups=['g1']),
                         'group_not_allowed')
        self.assertIsNone(self.call(groups=['g1', 'x'], allowed_groups=['g1']))
