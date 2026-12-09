"""Translatable labels for model fields that have no explicit verbose_name.

Django derives the label of such a field from its name ("created_at" ->
"created at") as a plain string, so the admin shows it in English whatever
the active language is. Wrapping the derived label in gettext_lazy lets the
catalog in locale/ translate it (msgid = the derived label, lower case).

Field.deconstruct() reads the original _verbose_name, which stays None, so
this creates no migrations.
"""
from django.apps import apps
from django.utils.translation import gettext_lazy


def translate_auto_field_labels(app_labels):
    for app_label in app_labels:
        for model in apps.get_app_config(app_label).get_models():
            for field in model._meta.get_fields():
                # Reverse relations have no verbose_name of their own.
                if getattr(field, '_verbose_name', '') is None:
                    field.verbose_name = gettext_lazy(str(field.verbose_name))
