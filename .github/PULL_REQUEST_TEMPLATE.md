## What does this change?

<!-- A short description and the issue it relates to, if any. -->

## How was it tested?

<!-- Commands you ran, platforms, models. -->

## Checklist

- [ ] `python manage.py test` passes
- [ ] No new migrations are missing (`makemigrations --check --dry-run`)
- [ ] New views that touch user data are owner-scoped and covered in `core/tests/test_user_isolation.py`
- [ ] New strings are translatable
- [ ] Documentation and `CHANGELOG.md` updated
- [ ] No secrets, internal host names or real recordings
