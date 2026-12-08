"""Template context shared by every page."""
from .version import get_version

PROJECT_REPO = 'https://github.com/michaelkalus/InkScriptio'
PROJECT_LINKS = {
    'repo': PROJECT_REPO,
    'releases': PROJECT_REPO + '/releases',
    'issues': PROJECT_REPO + '/issues',
    'license': PROJECT_REPO + '/blob/main/LICENSE',
}


def app_meta(request):
    """Deployed version and project links for the footer and the About page.

    Everyone sees the short label (the footer is on the login page too); the
    raw version string and the commit are for signed-in users only.
    """
    info = get_version()
    user = getattr(request, 'user', None)
    authed = bool(user is not None and user.is_authenticated)
    return {'app_meta': {
        'version': info['label'],
        'tag': info['tag'],
        'ahead': info['ahead'],
        'is_release': info['is_release'],
        'release_date': info['release_date'],
        'version_full': info['full'] if authed else '',
        'commit': info['commit'] if authed else '',
        'links': PROJECT_LINKS,
    }}
