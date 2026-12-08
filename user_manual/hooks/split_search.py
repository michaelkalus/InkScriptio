"""Give every language of the manual its own search index.

mkdocs-static-i18n builds all languages into one site and merges their search
entries into a single search/search_index.json, so a search in the English
manual would also return Czech pages (and the other way round).

This hook
  * moves the entries of each non-default language into
    <locale>/search/search_index.json (locations made relative to <locale>/),
  * points the pages of that language at their own index by changing the
    "base" value of the Material page config from the site root to the
    language root. Material uses "base" to fetch the index and to resolve
    search result links; assets keep their own explicit paths,
  * removes the <link rel="alternate" hreflang> tags from the page head.
    Material requests a sitemap.xml next to each of them on every page load,
    which is a 404 per page in the browser console and in the server log.
    The language switcher does not use them, and sitemap.xml already lists
    the hreflang alternates for search engines.
"""
import json
import os
import posixpath
import re

from mkdocs import plugins

BASE_RE = re.compile(r'("base":\s*)"[^"]*"')
ALTERNATE_RE = re.compile(r'\s*<link rel="alternate"[^>]*hreflang="[^"]*"[^>]*>')


def _locales(config):
    """Locales built into a sub-directory (every language but the default)."""
    i18n = config.plugins.get("i18n")
    if i18n is None:
        return []
    return [
        lang.locale
        for lang in i18n.config.languages
        if lang.build and not lang.default
    ]


@plugins.event_priority(-200)
def on_post_page(output, page, config):
    output = ALTERNATE_RE.sub("", output)
    dest = page.file.dest_uri
    for locale in _locales(config):
        if dest.startswith(locale + "/"):
            base = posixpath.relpath(locale, posixpath.dirname(dest))
            return BASE_RE.sub(lambda m: m.group(1) + json.dumps(base), output, count=1)
    return output


@plugins.event_priority(-200)
def on_post_build(config):
    # The i18n plugin builds the other languages from inside its own
    # on_post_build and only then writes the merged index: wait for that.
    i18n = config.plugins.get("i18n")
    if i18n is None or getattr(i18n, "building", False):
        return
    index_path = os.path.join(config.site_dir, "search", "search_index.json")
    if not os.path.isfile(index_path):
        return
    with open(index_path, encoding="utf-8") as handle:
        index = json.load(handle)

    remaining = index.get("docs", [])
    for locale in _locales(config):
        prefix = locale + "/"
        own = [doc for doc in remaining if doc["location"].startswith(prefix)]
        remaining = [doc for doc in remaining if not doc["location"].startswith(prefix)]
        for doc in own:
            doc["location"] = doc["location"][len(prefix):]
        target = os.path.join(config.site_dir, locale, "search")
        os.makedirs(target, exist_ok=True)
        with open(os.path.join(target, "search_index.json"), "w", encoding="utf-8") as handle:
            json.dump(dict(index, docs=own), handle, ensure_ascii=False, separators=(",", ":"))

    index["docs"] = remaining
    with open(index_path, "w", encoding="utf-8") as handle:
        json.dump(index, handle, ensure_ascii=False, separators=(",", ":"))
