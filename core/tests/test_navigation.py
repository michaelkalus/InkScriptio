"""Top navigation: current section, account menu items, admin link only for staff."""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class NavigationTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('navuser', 'nav@example.com', 'pw',
                                             first_name='Jana', last_name='Novak')
        self.client.login(username='navuser', password='pw')

    def test_current_section_is_marked(self):
        response = self.client.get(reverse('core:transcription_list'))
        html = response.content.decode()
        list_url = reverse('core:transcription_list')
        self.assertIn(f'href="{list_url}" aria-current="page"', html)
        dashboard_url = reverse('core:dashboard')
        self.assertNotIn(f'href="{dashboard_url}" aria-current="page"', html)

    def test_account_menu_items_and_initials(self):
        response = self.client.get(reverse('core:dashboard'))
        # summary templates live inside Settings now, no separate menu item
        self.assertNotContains(response, reverse('core:template_list'))
        self.assertContains(response, reverse('core:user_settings'))
        self.assertContains(response, reverse('accounts:logout'))
        self.assertContains(response, 'JN')
        self.assertContains(response, 'aria-controls="mobile-menu"')

    def test_admin_link_only_for_staff(self):
        admin_url = reverse('admin:index')
        self.assertNotContains(self.client.get(reverse('core:dashboard')), f'href="{admin_url}"')
        self.user.is_staff = True
        self.user.save()
        self.assertContains(self.client.get(reverse('core:dashboard')), f'href="{admin_url}"')

    def test_anonymous_pages_have_no_navigation(self):
        self.client.logout()
        response = self.client.get(reverse('accounts:login'))
        self.assertNotContains(response, 'aria-controls="mobile-menu"')
