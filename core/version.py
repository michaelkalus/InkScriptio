"""Deployed application version.

Resolution order:

1. ``APP_VERSION`` environment variable, baked into the Docker image by the
   build argument of the same name (the image has no ``.git``).
2. ``VERSION`` file substituted by ``git archive`` (export-subst), which is how
   a downloaded release archive knows its version.
3. ``git describe`` when running from a clone.
4. The latest release heading in ``CHANGELOG.md``; entries under "Unreleased"
   mark the code as newer than that release.
"""
import datetime
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

from django.conf import settings

PLACEHOLDER_PREFIX = '$Format'
_MAX_LEN = 64
_SAFE = re.compile(r'^[0-9A-Za-z][0-9A-Za-z._+-]*$')
_DESCRIBE = re.compile(r'^(?P<tag>.+)-(?P<ahead>\d+)-g(?P<commit>[0-9a-f]{4,40})$')
_HEX = re.compile(r'^[0-9a-f]{7,40}$')
_RELEASE_HEADING = re.compile(
    r'^## \[(?P<version>\d[^\]]*)\](?: - (?P<date>\d{4}-\d{2}-\d{2}))?', re.M)
_UNRELEASED = re.compile(r'^## \[Unreleased\][^\n]*\n(?P<body>.*?)(?=^## \[|\Z)', re.M | re.S)


def _read(base_dir, name):
    try:
        return (Path(base_dir) / name).read_text(encoding='utf-8').strip()
    except OSError:
        return ''


def _clean(value):
    value = (value or '').strip()
    if not value or len(value) > _MAX_LEN or not _SAFE.match(value):
        return ''
    return value


def latest_release(base_dir):
    """Latest release in CHANGELOG.md, or None.

    Returns ``{'version', 'tag', 'date', 'unreleased'}``; ``unreleased`` is
    True when the "Unreleased" section lists at least one change.
    """
    text = _read(base_dir, 'CHANGELOG.md')
    match = _RELEASE_HEADING.search(text)
    if not match:
        return None
    number = match.group('version').strip()
    if not _clean(number):
        return None
    date = None
    if match.group('date'):
        try:
            date = datetime.date.fromisoformat(match.group('date'))
        except ValueError:
            date = None
    unreleased = _UNRELEASED.search(text)
    has_changes = bool(unreleased and re.search(r'^\s*[-*] \S', unreleased.group('body'), re.M))
    return {'version': number, 'tag': 'v' + number, 'date': date, 'unreleased': has_changes}


def _raw_version(base_dir):
    """Version string from the build, the archive or git, with its source."""
    value = _clean(os.environ.get('APP_VERSION'))
    if value:
        return value, 'build'
    text = _read(base_dir, 'VERSION')
    if not text.startswith(PLACEHOLDER_PREFIX):
        value = _clean(text)
        if value:
            return value, 'archive'
    try:
        proc = subprocess.run(
            ['git', 'describe', '--tags', '--always'],
            cwd=base_dir, capture_output=True, text=True, timeout=2, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return '', ''
    if proc.returncode == 0:
        value = _clean(proc.stdout)
        if value:
            return value, 'git'
    return '', ''


@lru_cache(maxsize=8)
def get_version(base_dir=None):
    """Describe the deployed version.

    Keys: ``full`` (raw string, e.g. ``v0.6.0-3-gabc1234``), ``tag`` (the
    release it is based on), ``ahead`` (commits after the tag; None when
    unknown), ``commit`` (short sha or ''), ``label`` (short text for the
    footer: ``v0.6.0``, ``v0.6.0+3``, ``v0.6.0+dev`` or ``dev``),
    ``is_release`` (exactly a released version), ``release_date`` (date of
    that release when the changelog knows it) and ``source``.
    """
    base_dir = Path(base_dir or settings.BASE_DIR)
    raw, source = _raw_version(base_dir)
    release = latest_release(base_dir)

    tag, ahead, commit = '', None, ''
    described = _DESCRIBE.match(raw)
    if described:
        tag = described.group('tag')
        ahead = int(described.group('ahead'))
        commit = described.group('commit')[:7]
    elif _HEX.match(raw):
        # A clone without tags (for example a shallow one) only knows the commit.
        commit = raw[:7]
    elif raw:
        tag, ahead = raw, 0

    from_changelog = not tag and release is not None
    if from_changelog:
        tag = release['tag']
        if not raw:
            source = 'changelog'

    if not tag:
        label, is_release = 'dev', False
    elif from_changelog:
        is_release = not release['unreleased']
        label = tag if is_release else tag + '+dev'
    elif ahead:
        label, is_release = '%s+%d' % (tag, ahead), False
    else:
        label, is_release = tag, True

    release_date = None
    if release and tag in (release['tag'], release['version']):
        release_date = release['date']

    return {
        'full': raw or label,
        'tag': tag,
        'ahead': ahead,
        'commit': commit,
        'label': label,
        'is_release': is_release,
        'release_date': release_date,
        'source': source,
    }
