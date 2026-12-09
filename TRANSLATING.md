# Contributing Translations to InkScriptio

InkScriptio uses Django's built-in internationalization (i18n) framework with standard `.po` files.

## Current Languages

| Code | Language | Status |
|------|----------|--------|
| en   | English  | Complete (source) |
| cs   | Čeština  | Complete |

## Adding a New Language

1. Fork the repository
2. Create a new locale directory:
   ```bash
   mkdir -p locale/<lang_code>/LC_MESSAGES
   ```
3. Copy the English `.po` file as a starting point:
   ```bash
   cp locale/en/LC_MESSAGES/django.po locale/<lang_code>/LC_MESSAGES/django.po
   ```
4. Edit the `.po` file header:
   - Set `Language: <lang_code>`
   - Set appropriate `Plural-Forms` for your language
5. Translate all `msgstr` entries (leave `msgid` unchanged)
6. Add your language to `LANGUAGES` in `inkscriptio/settings.py`:
   ```python
   LANGUAGES = [
       ('en', _('English')),
       ('cs', _('Čeština')),
       ('<lang_code>', _('<Language Name>')),
   ]
   ```
7. Submit a Pull Request

## Editing an Existing Translation

1. Edit `locale/<lang_code>/LC_MESSAGES/django.po`
2. Update the `msgstr` entries you want to change
3. Submit a Pull Request

## Tools

- **[Poedit](https://poedit.net/)** — Free GUI editor for `.po` files (recommended)
- **Text editor** — `.po` files are plain text, any editor works

## Rules

- Do **not** translate `%(variable)s` placeholders — they are replaced at runtime
- Do **not** translate brand names: InkScriptio, Whisper, WhisperX, Ollama, etc.
- Keep formatting consistent with the source string (punctuation, capitalization)
- Test your translation by running the app locally:
  ```bash
  python manage.py compilemessages
  python manage.py runserver
  ```

## File Format

The `.po` file format:
```
msgid "Original English text"
msgstr "Translated text"
```

For plural forms:
```
msgid "%(count)s file"
msgid_plural "%(count)s files"
msgstr[0] "singular form"
msgstr[1] "plural form"
```

## Administration

The administration (`/admin/`) is translated through the same `.po` file. Three
kinds of entries have no visible source string in our code:

- **Field names.** A model field without an explicit `verbose_name` is labelled
  by its name; the msgid is that name in lower case with spaces (`created at`,
  `chunk duration minutes`), see `core/field_labels.py`.
- **django-unfold and django-auditlog.** These packages ship no Czech catalog,
  so their strings ("Filters", "Type to search", "Audit log") are translated in
  our file.
- **Texts of the panels on the Site Settings page** come from
  `SiteSettingsAdmin.change_view` in `core/admin.py`.

`core/tests/test_admin_i18n.py` lists what is still missing for Czech when a new
field or settings group is added.

## Questions?

Open an issue on GitHub if you need help with translations.

## Manual

The manual in `user_manual/docs/` is translated separately from the interface.
It has two parts: `user/` for people who work in the application and `admin/`
for people who install and operate it. Czech is the default language
(`page.md`); a translation lives next to it as `page.<locale>.md` (English:
`page.en.md`) and is built by `mkdocs-static-i18n` into its own sub-directory
with a language switcher. A page without a translation falls back to Czech.
Keep both language versions of a page in sync in the same commit.

To add a language, add it under `plugins.i18n.languages` in
`user_manual/mkdocs.yml` together with its `nav_translations`, and to
`MANUAL_EXTRA_LANGUAGES` in `core/views.py`.

```bash
pip install mkdocs==1.6.1 mkdocs-material==9.7.5 mkdocs-static-i18n==1.3.1
cd user_manual && mkdocs build --strict   # output in static/user_manual
```

### Screenshots and the walkthrough

Screenshots are not taken by hand. `scripts/manual_walkthrough.py` drives a
running instance in a browser from the first sign-in: it captures the empty
pages, uploads a recording, waits for the transcription, flags and edits a
segment, adds a tag, exports, generates a summary and visits every page the
manual shows. Each step is also a check, so the run doubles as an end-to-end
test; it exits with 1 when a step fails.

Screenshots are written to `user_manual/docs/assets/screenshots/` as
`name.png` for Czech and `name.en.png` for English; the manual picks the
localized file on its own. Django admin pages are captured once, in English.

```bash
# throwaway instance: SQLite, Whisper "base" on the CPU, users admin/jana/emma
scripts/walkthrough_instance.sh start /tmp/inkscriptio-walkthrough

python scripts/manual_walkthrough.py --url http://127.0.0.1:8137 --model base \
    --user jana --password Manual-Test-2026 --lang cs --audio czech.mp3 \
    --admin-user admin --admin-password Manual-Test-2026
python scripts/manual_walkthrough.py --url http://127.0.0.1:8137 --model base \
    --user emma --password Manual-Test-2026 --lang en --audio english.mp3

scripts/walkthrough_instance.sh stop /tmp/inkscriptio-walkthrough
```

Run it again after a change to the interface, with users that have no data
yet (the instance script creates a fresh database on every start). When you add
a feature, add a step for it to the walkthrough together with its page in the
manual.
