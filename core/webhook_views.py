"""Settings -> Automations -> Webhook endpoints: list, create, test signal, delete.

The full URL of an endpoint (path and query are a credential) is never shown,
logged or audited after it was typed in: pages, audit rows and logs carry the
name and the host only. The signing secret is rendered once, in the response
to the create POST (Cache-Control: no-store), and stored nowhere else in clear.
"""
import json
import logging
import time

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, OuterRef, Subquery
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.cache import add_never_cache_headers
from django.utils.translation import gettext as _, ngettext
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods, require_POST
from django_ratelimit.decorators import ratelimit

from accounts.api_auth import SIGN_IN_REASON, outward_blocked
from accounts.models import AuditEvent
from .automation_views import _lock_owner_automations
from .automations import hosts, secretbox, webhooks
from .automations.actions import SendWebhookAction
from .models import Automation, SiteSettings, WebhookDelivery, WebhookEndpoint
from .settings_nav import settings_context

logger = logging.getLogger(__name__)


class SecretNotShown(RuntimeError):
    """The response with a new endpoint's one-time secret could not be rendered.

    Raised with a fixed message and no chained exception, outside the frames
    that held the secret, so an error report carries neither secret nor URL.
    """


def _name_carries_url(name, url):
    """True for a name that looks like a web address or repeats the typed one."""
    return '://' in name or (bool(url) and name == url)


def _url_error_message(code):
    """Fixed, translated text per hosts.WebhookUrlError code (never the URL itself)."""
    messages_by_code = {
        'scheme': _('The address must start with https://.'),
        'host': _('The address has no valid host name.'),
        'userinfo': _('The address must not contain a user name or password.'),
        'port': _('The address must not name a port other than 443.'),
        'fragment': _('The address must not contain a fragment (a part after #).'),
        'not_allowed': _('This host is not on the list your administrator allows.'),
        'too_long': _('The address is too long (at most %(count)d characters).') % {
            'count': hosts.MAX_URL_LENGTH},
    }
    return messages_by_code.get(code, _('The address is not valid.'))


def _ping_outcome_message(result):
    """Fixed, translated text for a test signal result (no response content exists)."""
    if result.status is not None:
        if 200 <= result.status <= 299:
            return _('Test signal delivered (HTTP %(status)d).') % {'status': result.status}
        return _('Test signal not delivered: the receiver answered HTTP %(status)d.') % {
            'status': result.status}
    by_code = {
        'timeout': _('Test signal not delivered: the receiver did not answer in time.'),
        'dns': _('Test signal not delivered: the host name could not be resolved.'),
        'refused': _('Test signal not delivered: the connection was refused.'),
        'tls': _('Test signal not delivered: the secure connection failed.'),
        'private_address': _('Test signal not delivered: the host resolves to an internal address.'),
    }
    return by_code.get(result.code, _('Test signal not delivered: the request failed.'))


def site_unavailable_reason(site):
    """'' when the organization allows webhooks, else a translated reason."""
    if not site.automations_enabled:
        return _('Automations are disabled by your administrator')
    return SendWebhookAction()._site_reason(site)


def _endpoint_rows(user):
    latest = WebhookDelivery.objects.filter(endpoint=OuterRef('pk')).order_by('-created_at')
    endpoints = (
        WebhookEndpoint.objects.filter(owner=user)
        .annotate(
            latest_at=Subquery(latest.values('created_at')[:1]),
            latest_status=Subquery(latest.values('status')[:1]),
            latest_code=Subquery(latest.values('last_status')[:1]),
        )
        .order_by('name', 'created_at')
    )
    used_by = dict(
        Automation.objects.filter(owner=user, steps__webhook_endpoint__isnull=False)
        .values('steps__webhook_endpoint')
        .annotate(count=Count('pk', distinct=True))
        .values_list('steps__webhook_endpoint', 'count'))
    status_labels = dict(WebhookDelivery.Status.choices)
    rows = []
    for endpoint in endpoints:
        rows.append({
            'endpoint': endpoint,
            'latest_at': endpoint.latest_at,
            'latest_status': endpoint.latest_status,
            'latest_status_label': status_labels.get(endpoint.latest_status, ''),
            'latest_code': endpoint.latest_code or '',
            'used_by': used_by.get(endpoint.pk, 0),
        })
    return rows


# extra and context may carry the one-time secret, response its rendered page.
@sensitive_variables('extra', 'context', 'response')
def _render(request, site, status=200, **extra):
    rows = _endpoint_rows(request.user)
    unavailable = site_unavailable_reason(site)
    context = {
        'site': site,
        'endpoint_rows': rows,
        'unavailable_reason': unavailable,
        'allowed_hosts': list(site.automation_webhook_allowed_hosts or []),
        'max_endpoints': WebhookEndpoint.MAX_PER_USER,
        'can_create': not unavailable and len(rows) < WebhookEndpoint.MAX_PER_USER,
        'form_name': '',
        'errors': {},
        'new_secret': '',
        'new_endpoint': None,
        'test_result': None,
    }
    context.update(extra)
    context.update(settings_context(request, 'webhooks'))
    response = render(request, 'core/settings/webhook_endpoints.html', context, status=status)
    # Every answer of these views may carry a one-time secret or a test outcome.
    add_never_cache_headers(response)
    return response


@sensitive_variables('url')
def _url_error(url, site):
    """'' when the URL passes the rules and the site's allowed list, else a message."""
    try:
        hosts.check_webhook_url(url, site.automation_webhook_allowed_hosts)
    except hosts.WebhookUrlError as exc:
        return _url_error_message(exc.code)
    return ''


@sensitive_variables('url', 'secret')
def _create(request, site):
    user = request.user
    reason = site_unavailable_reason(site)
    if reason:
        return _render(request, site, status=403, errors={'general': reason})

    name = (request.POST.get('name') or '').replace('\x00', '').strip()
    url = (request.POST.get('url') or '').strip()
    errors = {}
    if not name:
        errors['name'] = _('Please enter a name.')
    elif len(name) > 100:
        errors['name'] = _('The name can have at most 100 characters.')
    elif _name_carries_url(name, url):
        # Names are shown and audited; the URL path and query are a secret.
        errors['name'] = _('The name must not be a web address or contain one.')
        name = ''
    if not url:
        errors['url'] = _('Enter the webhook address.')
    else:
        url_error = _url_error(url, site)
        if url_error:
            errors['url'] = url_error
    if errors:
        return _render(request, site, errors=errors, form_name=name[:100])

    try:
        with transaction.atomic():
            _lock_owner_automations(user)
            # The settings may have changed while this request waited for the lock.
            site = SiteSettings.get()
            reason = site_unavailable_reason(site)
            if reason:
                return _render(request, site, status=403, errors={'general': reason})
            url_error = _url_error(url, site)
            if url_error:
                return _render(request, site, form_name=name, errors={'url': url_error})
            if WebhookEndpoint.objects.filter(owner=user).count() >= WebhookEndpoint.MAX_PER_USER:
                return _render(request, site, form_name=name, errors={
                    'general': _('You can have at most %(count)d webhook endpoints.') % {
                        'count': WebhookEndpoint.MAX_PER_USER}})
            endpoint, secret = WebhookEndpoint.create_for(user, name, url)
            AuditEvent.log(
                AuditEvent.EventType.WEBHOOK_ENDPOINT_CREATED, request=request,
                details={'endpoint_id': str(endpoint.id), 'name': endpoint.name,
                         'destination': endpoint.host})
    except secretbox.SecretUnavailable:
        logger.error('Webhook endpoint for user %s not stored: server key unusable', user.pk)
        return _render(request, site, form_name=name, errors={'general': _(
            'The server cannot store webhook endpoints: its secret key is not set up. '
            'Ask your administrator.')})
    logger.info('Webhook endpoint %s created for user %s (host %s)',
                endpoint.id, user.pk, endpoint.host)
    return _secret_response(request, site, endpoint, secret)


@sensitive_variables('secret')
def _secret_response(request, site, endpoint, secret):
    """The page that shows the new secret once. If it cannot be rendered, the
    endpoint is removed again (nobody ever saw its secret) and a fixed error is
    raised from here, so no template engine frame holding the secret ends up in
    the error report."""
    failure = ''
    try:
        return _render(request, site, new_secret=secret, new_endpoint=endpoint)
    except Exception as exc:  # noqa: BLE001 - replaced by a fixed error below
        failure = type(exc).__name__
    secret = None
    _discard_unshown(request, endpoint, failure)
    raise SecretNotShown('The page with the new webhook secret could not be rendered.') from None


def _discard_unshown(request, endpoint, failure):
    """Delete an endpoint whose secret could not be shown; ids and class names only."""
    user = request.user
    endpoint_id = str(endpoint.id)
    try:
        with transaction.atomic():
            _lock_owner_automations(user)
            WebhookEndpoint.objects.filter(pk=endpoint.pk, owner=user).delete()
            AuditEvent.log(
                AuditEvent.EventType.WEBHOOK_ENDPOINT_DELETED, request=request,
                details={'endpoint_id': endpoint_id, 'reason': 'secret_not_shown'})
    except Exception as exc:  # noqa: BLE001
        logger.error('Webhook endpoint %s of user %s: secret not shown (%s), not removed (%s)',
                     endpoint_id, user.pk, failure, type(exc).__name__)
        return
    logger.error('Webhook endpoint %s of user %s removed: its secret could not be shown (%s)',
                 endpoint_id, user.pk, failure)


@sensitive_post_parameters('url')
@login_required
@require_http_methods(['GET', 'POST'])
@ratelimit(key='user', rate='30/m', method='POST', block=True)
def webhook_endpoints(request):
    site = SiteSettings.get()
    if request.method == 'POST':
        return _create(request, site)
    return _render(request, site)


@sensitive_variables('url', 'secret', 'target', 'headers')
def _ping(user, endpoint, site):
    """Send a test signal with the same checks as a real step.

    Returns (success, audit_status, message). Never raises, never logs the URL.
    """
    reason = site_unavailable_reason(site)
    if not reason and outward_blocked(user, site):
        reason = str(SIGN_IN_REASON)
    if reason:
        return False, 'refused', reason
    try:
        url = endpoint.get_url()
        secret = endpoint.get_secret()
    except secretbox.SecretUnavailable:
        return False, 'refused', _('The endpoint must be created again.')
    try:
        target = hosts.check_webhook_url(url, site.automation_webhook_allowed_hosts)
    except hosts.WebhookUrlError:
        return False, 'refused', _('The webhook address is not allowed.')
    payload = webhooks.build_ping()
    body = json.dumps(payload, separators=(',', ':')).encode('utf-8')
    headers = {
        'Content-Type': 'application/json',
        'User-Agent': webhooks.USER_AGENT,
        'X-Inkscriptio-Event': webhooks.EVENT_PING,
        'X-Inkscriptio-Delivery': payload['delivery_id'],
        'X-Inkscriptio-Signature': webhooks.signature_header(secret, body, time.time()),
    }
    try:
        result = webhooks.post(target, body, headers, site.automation_webhook_allow_private)
    except Exception as exc:  # post never raises; keep the page safe anyway
        logger.error('Webhook test for endpoint %s raised (%s)', endpoint.id, type(exc).__name__)
        result = webhooks.PostResult(None, 'error', False)
    success = result.status is not None and 200 <= result.status <= 299
    return success, str(result.code)[:20], _ping_outcome_message(result)


@login_required
@require_POST
@ratelimit(key='user', rate='5/m', method='POST', block=True)
def webhook_endpoint_test(request, pk):
    endpoint = get_object_or_404(WebhookEndpoint, pk=pk, owner=request.user)
    site = SiteSettings.get()
    success, status, message = _ping(request.user, endpoint, site)
    AuditEvent.log(
        AuditEvent.EventType.WEBHOOK_ENDPOINT_TESTED, request=request,
        details={'endpoint_id': str(endpoint.id), 'destination': endpoint.host,
                 'success': success, 'status': status})
    logger.info('Webhook test for endpoint %s of user %s -> %s',
                endpoint.id, request.user.pk, status)
    return _render(request, site, test_result={
        'endpoint': endpoint, 'success': success, 'message': message})


@login_required
@require_POST
@ratelimit(key='user', rate='30/m', method='POST', block=True)
def webhook_endpoint_delete(request, pk):
    with transaction.atomic():
        _lock_owner_automations(request.user)
        endpoint = get_object_or_404(WebhookEndpoint, pk=pk, owner=request.user)
        name, host, endpoint_id = endpoint.name, endpoint.host, str(endpoint.id)
        disabled = Automation.objects.filter(
            owner=request.user, enabled=True,
            steps__webhook_endpoint=endpoint).distinct().count()
        endpoint.delete()   # post_delete disables the automations that used it
        AuditEvent.log(
            AuditEvent.EventType.WEBHOOK_ENDPOINT_DELETED, request=request,
            details={'endpoint_id': endpoint_id, 'name': name, 'destination': host,
                     'disabled_automations': disabled})
    text = _('Webhook endpoint "%(name)s" deleted.') % {'name': name}
    if disabled:
        text += ' ' + ngettext(
            '%(count)d automation using it was disabled.',
            '%(count)d automations using it were disabled.', disabled) % {'count': disabled}
    messages.success(request, text)
    return redirect('core:webhook_endpoints')
