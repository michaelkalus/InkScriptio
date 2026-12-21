"""Symmetric encryption of small secrets (webhook URLs and signing secrets).

The Fernet key is derived from settings.SECRET_KEY at call time (HKDF-SHA256),
so no extra setting is needed. A development placeholder key is refused:
anything encrypted under it would be readable by everyone with the source.
"""
import base64

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings

_INFO = b'inkscriptio.webhook.v1'
_PLACEHOLDER_PREFIXES = ('change-me', 'changeme', 'django-insecure')


class SecretUnavailable(Exception):
    """The secret cannot be encrypted or decrypted (bad key, damaged token, placeholder key)."""


def _fernet():
    key = settings.SECRET_KEY
    if isinstance(key, bytes):
        key = key.decode('utf-8', 'replace')
    if not isinstance(key, str):
        raise SecretUnavailable('placeholder key')
    if (not key
            or key == getattr(settings, '_INSECURE_DEV_SECRET_KEY', None)
            or key.lower().startswith(_PLACEHOLDER_PREFIXES)):
        raise SecretUnavailable('placeholder key')
    raw = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=_INFO).derive(
        key.encode('utf-8'))
    return Fernet(base64.urlsafe_b64encode(raw))


def encrypt(plain):
    if not isinstance(plain, str):
        raise SecretUnavailable('not a string')
    return _fernet().encrypt(plain.encode('utf-8')).decode('ascii')


def decrypt(token):
    f = _fernet()
    if not isinstance(token, str):
        raise SecretUnavailable('cannot decrypt')
    try:
        return f.decrypt(token.encode('ascii')).decode('utf-8')
    except (InvalidToken, UnicodeError, ValueError):
        raise SecretUnavailable('cannot decrypt') from None
