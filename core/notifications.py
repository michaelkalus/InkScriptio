"""
Email notification system for InkScriptio.
Sends notifications via Celery task for non-blocking delivery.
"""
import logging
import smtplib

from celery import shared_task
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.utils import timezone, translation
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.utils.translation import gettext as _

logger = logging.getLogger('inkscriptio')


def _check_email_configured():
    """Return True if SMTP is configured (not using console backend for real sends)."""
    return bool(settings.EMAIL_HOST)


def is_real_email_backend():
    """False for backends that never deliver (console, dummy, file)."""
    backend = getattr(settings, 'EMAIL_BACKEND', '') or ''
    return backend not in (
        'django.core.mail.backends.console.EmailBackend',
        'django.core.mail.backends.dummy.EmailBackend',
        'django.core.mail.backends.filebased.EmailBackend',
    )


def _build_absolute_url(path):
    """Build absolute URL from relative path using SITE_URL."""
    site_url = getattr(settings, 'SITE_URL', 'http://localhost:8000').rstrip('/')
    return f"{site_url}{path}"


EMAIL_LOGO = 'inkscriptio_logo_navbar.png'


def _logo_url():
    """Absolute URL of the logo shown above the email card, or '' (wordmark fallback)."""
    try:
        return _build_absolute_url(static(EMAIL_LOGO))
    except ValueError:
        # Manifest storage without collectstatic: the template falls back to the wordmark.
        return ''


def get_user_language(user):
    """Get user's preferred language, falling back to default."""
    try:
        lang = user.profile.language
        if lang:
            return lang
    except Exception:
        pass
    return settings.LANGUAGE_CODE


def _send_email(subject, template_name, context, recipient_email):
    """
    Render and send HTML + plain text email.
    Raises exception on failure (handled by Celery retry).
    """
    _send_email_counted(subject, template_name, context, recipient_email)
    return True


def _send_email_counted(subject, template_name, context, recipient_email):
    """Same as _send_email but returns the number of messages the backend sent."""
    context['site_url'] = _build_absolute_url('')
    context['settings_url'] = _build_absolute_url('/settings/')
    context.setdefault('logo_url', _logo_url())

    text_content = render_to_string(f'emails/{template_name}.txt', context)
    html_content = render_to_string(f'emails/{template_name}.html', context)

    msg = EmailMultiAlternatives(
        subject=subject,
        body=text_content,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[recipient_email],
    )
    msg.attach_alternative(html_content, 'text/html')
    return msg.send()


def send_automation_summary_email(user, transcription, ai_result, automation_name,
                                  transcript_incomplete=False):
    """Email a finished AI summary to the user's own address (synchronous).

    transcript_incomplete adds a warning that the summary was made from a
    transcript with failed parts.

    Raises on SMTP failure and when the backend reports 0 sent messages.
    """
    from django.urls import reverse
    from core.models import SiteSettings

    ctx = {
        'username': user.username,
        'filename': transcription.display_filename,
        'template_name': ai_result.template.name if ai_result.template_id else '',
        'automation_name': automation_name,
        'transcript_incomplete': bool(transcript_incomplete),
        'summary_text': (ai_result.result or {}).get('text', ''),
        'ai_disclosure': SiteSettings.get().get_ai_disclosure('summary'),
        'detail_url': _build_absolute_url(f'/transcriptions/{transcription.id}/'),
    }
    with translation.override(get_user_language(user)):
        ctx['automations_url'] = _build_absolute_url(reverse('core:automation_list'))
        filename = ' '.join(str(ctx['filename']).split())  # no CR/LF in the subject
        sent = _send_email_counted(
            subject=_('Summary ready: %(filename)s') % {'filename': filename},
            template_name='automation_summary',
            context=ctx,
            recipient_email=user.email,
        )
    if not sent:
        raise RuntimeError('Email backend reported no message sent')


def send_automation_notification_email(user, transcription, transcript_incomplete=False):
    """Email a content-free notice that an automation finished (synchronous).

    The mail carries no file name, automation name, template name or text:
    only a link to the transcription, a link to the automations and an
    optional incomplete-transcript warning. Raises on SMTP failure and when
    the backend reports 0 sent messages.
    """
    from django.urls import reverse

    ctx = {
        'username': user.username,
        'transcript_incomplete': bool(transcript_incomplete),
        'detail_url': _build_absolute_url(f'/transcriptions/{transcription.id}/'),
    }
    with translation.override(get_user_language(user)):
        ctx['automations_url'] = _build_absolute_url(reverse('core:automation_list'))
        sent = _send_email_counted(
            subject=_('Automation finished'),
            template_name='automation_notification',
            context=ctx,
            recipient_email=user.email,
        )
    if not sent:
        raise RuntimeError('Email backend reported no message sent')


def send_automation_skip_notice_email(user):
    """Email a content-free notice that outgoing automation steps are skipped.

    Synchronous. Carries no file, automation or template name and no text,
    only a link to the login page. Raises on SMTP failure and when the
    backend reports 0 sent messages.
    """
    from django.urls import reverse

    with translation.override(get_user_language(user)):
        ctx = {
            'username': user.username,
            'login_url': _build_absolute_url(reverse('accounts:login')),
        }
        sent = _send_email_counted(
            subject=_('Automation steps are being skipped'),
            template_name='automation_skip_notice',
            context=ctx,
            recipient_email=user.email,
        )
    if not sent:
        raise RuntimeError('Email backend reported no message sent')


@shared_task(
    bind=True,
    autoretry_for=(smtplib.SMTPException, ConnectionError, OSError),
    max_retries=3,
    retry_backoff=60,
    ignore_result=True,
)
def send_notification_email(self, notification_type, user_id, context=None):
    """
    Celery task to send notification emails.

    Args:
        notification_type: 'welcome', 'transcription_completed', 'transcription_failed'
        user_id: ID of the recipient User
        context: Additional template context (dict)
    """
    from accounts.models import AuditEvent
    from core.models import SiteSettings

    def _log_skipped(reason, user=None):
        """Log skipped email to both logger and AuditEvent."""
        logger.warning(f"Email skipped: {notification_type} for user {user_id} — {reason}")
        if user:
            AuditEvent.objects.create(
                user=user,
                event_type=AuditEvent.EventType.EMAIL_SENT,
                details={
                    'type': notification_type,
                    'recipient': user.email or '',
                    'success': False,
                    'skipped': True,
                    'reason': reason,
                }
            )

    if not _check_email_configured():
        _log_skipped('EMAIL_HOST is not configured')
        return

    site_settings = SiteSettings.get()
    if not site_settings.email_notifications_enabled:
        _log_skipped('email notifications disabled globally')
        return

    try:
        user = User.objects.select_related('profile').get(pk=user_id)
    except User.DoesNotExist:
        logger.warning(f"Email skipped: {notification_type} — user {user_id} not found")
        return

    if not user.email:
        _log_skipped('user has no email address', user)
        return

    # An account linked to SSO gets no password reset link (it cannot use a password)
    if notification_type == 'password_reset':
        from accounts.backends import has_sso_identity
        if has_sso_identity(user):
            _log_skipped('account signs in through SSO', user)
            return

    # Note: user.profile.email_notifications is ONLY used as default checkbox value on upload form
    # The actual decision to send email is controlled by transcription.notify_on_completion
    # (i.e., what the user explicitly checked when uploading)

    ctx = context or {}
    ctx['username'] = user.username

    # Render and send email in the user's preferred language
    lang = get_user_language(user)

    try:
        with translation.override(lang):
            if notification_type == 'welcome':
                _send_welcome_email(user, ctx)
            elif notification_type == 'password_reset':
                _send_password_reset_email(user, ctx)
            elif notification_type == 'transcription_completed':
                _send_transcription_completed_email(user, ctx)
            elif notification_type == 'transcription_failed':
                _send_transcription_failed_email(user, ctx)
            elif notification_type == 'transcription_shared':
                # The share may have ended, or the recipient opted out, since it was queued
                from core.sharing import should_notify
                if not should_notify(ctx.get('share_id')):
                    logger.info('Email skipped: share notification no longer wanted')
                    return
                _send_transcription_shared_email(user, ctx)
            else:
                logger.warning(f"Email skipped: unknown notification type '{notification_type}'")
                return

        AuditEvent.objects.create(
            user=user,
            event_type=AuditEvent.EventType.EMAIL_SENT,
            details={
                'type': notification_type,
                'recipient': user.email,
                'success': True,
            }
        )
        logger.info(f"Email sent: {notification_type} to {user.email}")

    except Exception as e:
        AuditEvent.objects.create(
            user=user,
            event_type=AuditEvent.EventType.EMAIL_SENT,
            details={
                'type': notification_type,
                'recipient': user.email,
                'success': False,
                'error': str(e),
            }
        )
        logger.error(f"Email failed: {notification_type} to {user.email} — {e}")
        raise  # Let Celery retry


def _send_welcome_email(user, ctx):
    """Send welcome email with password-reset link or SSO login link."""
    from accounts.backends import has_sso_identity
    if not user.has_usable_password() or has_sso_identity(user):
        ctx['login_url'] = _build_absolute_url('/accounts/login/')
        ctx['is_sso'] = True
    else:
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        timeout_seconds = getattr(settings, 'PASSWORD_RESET_TIMEOUT', 259200)
        ctx['token_expiry_days'] = timeout_seconds // 86400
        ctx['password_reset_url'] = _build_absolute_url(
            f'/accounts/reset/{uid}/{token}/'
        )
        ctx['is_sso'] = False

    _send_email(
        subject=_('Welcome to InkScriptio'),
        template_name='welcome',
        context=ctx,
        recipient_email=user.email,
    )


def _send_password_reset_email(user, ctx):
    """Send password reset email with token link."""
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    timeout_seconds = getattr(settings, 'PASSWORD_RESET_TIMEOUT', 259200)
    ctx['token_expiry_days'] = timeout_seconds // 86400
    ctx['password_reset_url'] = _build_absolute_url(
        f'/accounts/reset/{uid}/{token}/'
    )

    _send_email(
        subject=_('InkScriptio — Password Reset'),
        template_name='password_reset',
        context=ctx,
        recipient_email=user.email,
    )


def _expiry_from_iso(value):
    """ISO datetime from the task context -> {'date', 'days_left'} or None."""
    from datetime import datetime
    from django.utils import timezone

    if not value:
        return None
    try:
        expires = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if timezone.is_naive(expires):
        expires = timezone.make_aware(expires)
    return {
        'date': timezone.localtime(expires),
        'days_left': max((expires - timezone.now()).days, 0),
    }


def _send_transcription_completed_email(user, ctx):
    """Send transcription completed notification."""
    transcription_id = ctx.get('transcription_id')
    if transcription_id:
        ctx['detail_url'] = _build_absolute_url(f'/transcriptions/{transcription_id}/')
    ctx['transcriptions_url'] = _build_absolute_url('/transcriptions/')

    for key in ('media_expires', 'transcription_expires'):
        ctx[key] = _expiry_from_iso(ctx.get(key))

    filename = ctx.get('filename', _('Your file'))
    _send_email(
        subject=_('Transcription Complete: %(filename)s') % {'filename': filename},
        template_name='transcription_completed',
        context=ctx,
        recipient_email=user.email,
    )


def _send_transcription_shared_email(user, ctx):
    """Tell a user that a colleague shares a transcription with them.

    Only the name of the person sharing and a link: no title, no text.
    """
    ctx['detail_url'] = _build_absolute_url(f"/transcriptions/{ctx.get('transcription_id')}/")
    _send_email(
        subject=_('%(name)s shares a transcription with you') % {'name': ctx.get('sharer_name', '')},
        template_name='transcription_shared',
        context=ctx,
        recipient_email=user.email,
    )


def _send_transcription_failed_email(user, ctx):
    """Send transcription failed notification."""
    transcription_id = ctx.get('transcription_id')
    if transcription_id:
        ctx['detail_url'] = _build_absolute_url(f'/transcriptions/{transcription_id}/')

    filename = ctx.get('filename', _('Your file'))
    _send_email(
        subject=_('Transcription Failed: %(filename)s') % {'filename': filename},
        template_name='transcription_failed',
        context=ctx,
        recipient_email=user.email,
    )


@shared_task(
    bind=True,
    autoretry_for=(smtplib.SMTPException, ConnectionError, OSError),
    max_retries=3,
    retry_backoff=60,
    ignore_result=True,
)
def notify_admins_sso_registration(self, new_user_id):
    """
    Celery task to notify all superusers when a new user registers via SSO.

    Args:
        new_user_id: ID of the newly created User
    """
    from accounts.models import AuditEvent
    from core.models import SiteSettings

    if not _check_email_configured():
        logger.warning("SSO admin notification skipped: EMAIL_HOST not configured")
        return

    site_settings = SiteSettings.get()
    if not site_settings.email_notifications_enabled:
        logger.warning("SSO admin notification skipped: email notifications disabled globally")
        return
    if not site_settings.sso_admin_notification_enabled:
        logger.warning("SSO admin notification skipped: sso_admin_notification_enabled is False")
        return

    try:
        new_user = User.objects.get(pk=new_user_id)
    except User.DoesNotExist:
        logger.warning(f"SSO admin notification skipped: user {new_user_id} not found")
        return

    admins = User.objects.filter(is_superuser=True, email__gt='')
    if not admins.exists():
        logger.info("SSO admin notification skipped: no superusers with email found")
        return

    full_name = new_user.get_full_name() or new_user.username
    ctx = {
        'new_user_full_name': full_name,
        'new_user_email': new_user.email,
        'registered_at': new_user.date_joined.strftime('%Y-%m-%d %H:%M UTC'),
        'admin_user_url': _build_absolute_url(f'/admin/auth/user/{new_user.pk}/change/'),
    }

    for admin in admins:
        try:
            _send_sso_admin_notification(admin, ctx)
            AuditEvent.objects.create(
                user=admin,
                event_type=AuditEvent.EventType.EMAIL_SENT,
                details={
                    'type': 'sso_admin_notification',
                    'recipient': admin.email,
                    'new_user_email': new_user.email,
                    'success': True,
                }
            )
            logger.info(f"SSO admin notification sent to {admin.email} about new user {new_user.email}")
        except Exception as e:
            AuditEvent.objects.create(
                user=admin,
                event_type=AuditEvent.EventType.EMAIL_SENT,
                details={
                    'type': 'sso_admin_notification',
                    'recipient': admin.email,
                    'new_user_email': new_user.email,
                    'success': False,
                    'error': str(e),
                }
            )
            logger.error(f"SSO admin notification failed for {admin.email}: {e}")
            raise  # Trigger Celery retry


def _send_sso_admin_notification(admin, ctx):
    """Send SSO registration notification to a single admin."""
    full_name = ctx['new_user_full_name']
    _send_email(
        subject=f'New SSO user registered — {full_name}',
        template_name='sso_admin_notification',
        context=ctx,
        recipient_email=admin.email,
    )
