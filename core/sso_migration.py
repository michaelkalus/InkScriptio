"""Data step of the SSO identity migration, kept importable for tests.

Takes the model classes as arguments so the migration can pass historical models.
"""

DEFAULT_ORGANIZATION_NAME = 'Organization'


def prepare_existing_accounts(Organization, UserProfile):
    """Create the organization and prepare accounts created through SSO.

    They were matched by email until now, so they get the organization and a
    one-time permission to bind to the identity that signs in with their
    email next. Local accounts are left outside the organization.
    """
    organization = Organization.objects.order_by('created_at', 'pk').first()
    if organization is None:
        organization = Organization.objects.create(name=DEFAULT_ORGANIZATION_NAME)
    UserProfile.objects.filter(is_sso_user=True).update(
        organization=organization, sso_link_allowed=True)
    return organization
