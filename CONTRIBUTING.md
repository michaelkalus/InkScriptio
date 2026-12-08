# Contributing to InkScriptio

Thank you for considering a contribution. Bug reports, documentation fixes,
translations and code are all welcome.

## Before you start

- **Security issues:** do not open a public issue. Follow
  [SECURITY.md](SECURITY.md).
- **Larger changes:** open an issue first and describe what you want to do.
  The [roadmap](ROADMAP.md) shows what is planned and what is out of scope.
- **Never attach real recordings or transcripts** to issues or pull requests.
  Use synthetic or publicly licensed audio.

## Development setup

The full application needs a large machine-learning stack and a GPU. For most
changes (views, templates, models, API, translations) a light environment that
runs the test suite is enough:

```bash
python3.11 -m venv .venv && source .venv/bin/activate
grep -v '\[' requirements.txt > /tmp/constraints.txt
pip install -r requirements-ci.txt -c /tmp/constraints.txt

export DEBUG=True SECRET_KEY=dev-only DB_ENGINE=django.db.backends.sqlite3 DB_NAME=dev.sqlite3
python manage.py migrate
python manage.py test
```

System packages: `libmagic` and `ffmpeg` (`apt install libmagic1 ffmpeg` or
`brew install libmagic ffmpeg`).

Tests that need PyTorch or other ML libraries are skipped automatically in the
light environment. To work on the transcription pipeline itself, use the
Docker image (`docker compose up -d --build`) on a machine with an NVIDIA GPU.

## Guidelines

- Keep pull requests focused: one topic per pull request.
- Add or update tests for behavior you change. Every view that reads or
  changes user data must scope its queries to the signed-in user; extend
  `core/tests/test_user_isolation.py` when you add such a route.
- Wrap user-facing strings for translation (`gettext` / `{% trans %}`) and
  update `locale/*/LC_MESSAGES/django.po`. See [TRANSLATING.md](TRANSLATING.md).
- Code, comments and commit messages are in English.
- Inline `<script>` tags need `nonce="{{ request.csp_nonce }}"`.
- New content fields (transcript or summary text) must be excluded from the
  audit log, like the existing ones in `core/models.py`.
- Do not add a required cloud service or paid dependency. Cloud integrations
  must stay optional and off by default.
- Add a line to `CHANGELOG.md` under "Unreleased".

## Pull request checklist

- [ ] `python manage.py test` passes
- [ ] `python manage.py makemigrations --check --dry-run` reports no changes
- [ ] New strings are translatable; Czech translation added if you can
- [ ] Documentation updated (`README.md`, `user_manual/docs/user/` and `user_manual/docs/admin/`, Czech and English)
- [ ] No secrets, internal host names or real recordings in the change

By submitting a contribution you agree that it is provided under the project's
[MIT License](LICENSE).
