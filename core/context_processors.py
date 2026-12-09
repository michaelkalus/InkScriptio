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

    Signed-in users only: an anonymous visitor (login page, error pages) gets
    no version at all, so the installation cannot be fingerprinted from outside.
    """
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return {'app_meta': {'version': '', 'links': PROJECT_LINKS}}
    info = get_version()
    return {'app_meta': {
        'version': info['label'],
        'tag': info['tag'],
        'ahead': info['ahead'],
        'is_release': info['is_release'],
        'release_date': info['release_date'],
        'version_full': info['full'],
        'commit': info['commit'],
        'links': PROJECT_LINKS,
    }}
