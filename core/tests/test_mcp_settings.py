from django.test import TestCase

from core.admin import SiteSettingsAdmin
from core.models import SiteSettings


class McpSettingsTests(TestCase):
    def test_mcp_enabled_defaults_to_false(self):
        self.assertIs(SiteSettings.get().mcp_enabled, False)

    def test_admin_api_fieldset_lists_mcp_enabled(self):
        fieldsets = dict(
            (str(name), opts) for name, opts in SiteSettingsAdmin.fieldsets
        )
        self.assertIn('mcp_enabled', fieldsets['API']['fields'])
