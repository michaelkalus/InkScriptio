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

## Questions?

Open an issue on GitHub if you need help with translations.

## User manual

The end-user manual in `user_manual/docs/` is translated separately from the
interface. Czech is the default language (`page.md`); a translation lives next
to it as `page.<locale>.md` (English: `page.en.md`) and is built by
`mkdocs-static-i18n` into its own sub-directory with a language switcher. A page
without a translation falls back to Czech. To add a language, add it under
`plugins.i18n.languages` in `user_manual/mkdocs.yml` together with its
`nav_translations`, and to `MANUAL_EXTRA_LANGUAGES` in `core/views.py`.

Screenshots are shared; a localised one can be added as `name.<locale>.png`.

```bash
pip install mkdocs==1.6.1 mkdocs-material==9.7.5 mkdocs-static-i18n==1.3.1
cd user_manual && mkdocs build --strict   # output in static/user_manual
```
