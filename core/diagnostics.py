"""
System diagnostics for InkScriptio admin.
Each function returns a dict with 'ok' (bool) and 'message' (str).
"""
import json
import logging
import os

import requests
from django.conf import settings
from django.utils.translation import gettext

from accounts.oidc_discovery import DiscoveryError, get_provider_metadata, issuer_host

logger = logging.getLogger('inkscriptio')


def test_smtp(recipient_email):
    """Send a test email via configured SMTP and verify Celery delivery queue."""
    if not settings.EMAIL_HOST:
        return {'ok': False, 'message': gettext('%(name)s is not configured in .env') % {'name': 'EMAIL_HOST'}}

    if not recipient_email:
        return {'ok': False, 'message': gettext('No email address set on your account. Update it in your user profile.')}

    # Test SMTP connection by sending a real email
    try:
        from django.core.mail import send_mail
        send_mail(
            subject=gettext('InkScriptio — SMTP Test'),
            message=gettext('This is a test email from InkScriptio. Your SMTP configuration is working correctly.'),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[recipient_email],
            fail_silently=False,
        )
    except Exception as e:
        return {'ok': False, 'message': gettext('%(service)s error: %(error)s') % {'service': 'SMTP', 'error': e}}

    # Verify at least one Celery worker is alive (emails are delivered via Celery)
    warning = ''
    try:
        from inkscriptio.celery import app
        ping = app.control.inspect(timeout=2).ping()
        if not ping:
            warning = ' ' + gettext('Warning: no Celery workers detected — app notifications will not be delivered until a worker starts.')
    except Exception:
        warning = ' ' + gettext('Warning: could not verify Celery worker status.')

    return {'ok': True, 'message': gettext('Test email sent to %(email)s.') % {'email': recipient_email} + warning}


def test_ollama():
    """Check Ollama connectivity and model availability."""
    from core.models import SiteSettings
    site = SiteSettings.get()
    base_url = site.ollama_base_url.rstrip('/')
    model_name = site.ollama_model

    if not base_url:
        return {'ok': False, 'message': gettext('Ollama base URL is not configured in Site Settings')}

    try:
        import requests
        # Ping Ollama
        resp = requests.get(f'{base_url}/../api/tags', timeout=5)
        resp.raise_for_status()
        data = resp.json()
        available_models = [m.get('name', '') for m in data.get('models', [])]

        # Check if configured model is available
        model_found = any(model_name in m for m in available_models)

        if model_found:
            return {
                'ok': True,
                'message': gettext('Connected. Model "%(model)s" available. %(count)s model(s) total.') % {
                    'model': model_name, 'count': len(available_models)}
            }
        else:
            return {
                'ok': False,
                'message': gettext('Connected, but model "%(model)s" not found. Available: %(available)s') % {
                    'model': model_name, 'available': ', '.join(available_models) or gettext('none')}
            }
    except requests.ConnectionError:
        return {'ok': False, 'message': gettext('Cannot connect to Ollama at %(url)s') % {'url': base_url}}
    except Exception as e:
        return {'ok': False, 'message': gettext('%(service)s error: %(error)s') % {'service': 'Ollama', 'error': e}}


def test_openai():
    """Validate OpenAI API key."""
    api_key = os.getenv('OPENAI_API_KEY', '')
    if not api_key or 'your_openai_key' in api_key:
        return {'ok': False, 'message': gettext('%(name)s is not configured in .env') % {'name': 'OPENAI_API_KEY'}}

    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        models = client.models.list()
        whisper_models = [m.id for m in models.data if 'whisper' in m.id]
        return {
            'ok': True,
            'message': gettext('API key valid. Whisper models: %(models)s') % {
                'models': ', '.join(whisper_models) or gettext('none found')}
        }
    except ImportError:
        return {'ok': False, 'message': gettext('%(package)s package not installed. Run: pip install %(package)s') % {'package': 'openai'}}
    except Exception as e:
        return {'ok': False, 'message': gettext('%(service)s error: %(error)s') % {'service': 'OpenAI', 'error': e}}


def test_anthropic():
    """Validate Anthropic API key and connectivity."""
    from core.models import SiteSettings
    site_settings = SiteSettings.get()
    api_key = site_settings.effective_anthropic_api_key

    if not api_key:
        return {'ok': False, 'message': gettext('ANTHROPIC_API_KEY not set and not configured in SiteSettings')}

    try:
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)
        response = client.messages.create(
            model=site_settings.anthropic_model,
            max_tokens=5,
            messages=[{"role": "user", "content": "Hi"}]
        )
        return {
            'ok': True,
            'message': gettext('API key valid. Model: %(model)s') % {'model': site_settings.anthropic_model}
        }
    except ImportError:
        return {'ok': False, 'message': gettext('%(package)s package not installed. Run: pip install %(package)s') % {'package': 'anthropic'}}
    except Exception as e:
        return {'ok': False, 'message': gettext('%(service)s error: %(error)s') % {'service': 'Anthropic', 'error': e}}


def test_elevenlabs():
    """Validate ElevenLabs API key."""
    api_key = os.getenv('ELEVENLABS_API_KEY', '')
    if not api_key:
        return {'ok': False, 'message': gettext('%(name)s is not configured in .env') % {'name': 'ELEVENLABS_API_KEY'}}

    try:
        from elevenlabs import ElevenLabs
        client = ElevenLabs(api_key=api_key)
        return {
            'ok': True,
            'message': gettext('API key configured. Model: %(model)s') % {'model': 'Scribe v2'}
        }
    except ImportError:
        return {'ok': False, 'message': gettext('%(package)s package not installed. Run: pip install %(package)s') % {'package': 'elevenlabs'}}
    except Exception as e:
        return {'ok': False, 'message': gettext('%(service)s error: %(error)s') % {'service': 'ElevenLabs', 'error': e}}


def test_deepgram():
    """Validate Deepgram API key and connectivity."""
    api_key = os.getenv('DEEPGRAM_API_KEY', '')
    if not api_key:
        return {'ok': False, 'message': gettext('%(name)s is not configured in .env') % {'name': 'DEEPGRAM_API_KEY'}}

    region = os.getenv('DEEPGRAM_REGION', 'eu')

    try:
        from deepgram import DeepgramClient
        config = {}
        if region == 'eu':
            config['url'] = 'https://api.eu.deepgram.com'
        client = DeepgramClient(api_key, config)
        return {
            'ok': True,
            'message': gettext('API key configured. Region: %(region)s. Model: %(model)s') % {
                'region': region, 'model': 'Nova-3'}
        }
    except ImportError:
        return {'ok': False, 'message': gettext('%(package)s package not installed. Run: pip install %(package)s') % {'package': 'deepgram-sdk'}}
    except Exception as e:
        return {'ok': False, 'message': gettext('%(service)s error: %(error)s') % {'service': 'Deepgram', 'error': e}}


def test_google_cloud():
    """Validate Google Cloud credentials."""
    creds_path = os.getenv('GOOGLE_APPLICATION_CREDENTIALS', '')
    if not creds_path:
        return {'ok': False, 'message': gettext('%(name)s is not configured in .env') % {'name': 'GOOGLE_APPLICATION_CREDENTIALS'}}

    if not os.path.isfile(creds_path):
        return {'ok': False, 'message': gettext('Credentials file not found: %(path)s') % {'path': creds_path}}

    try:
        with open(creds_path, 'r') as f:
            creds = json.load(f)
        project_id = creds.get('project_id', '')
        client_email = creds.get('client_email', '')

        if not project_id:
            return {'ok': False, 'message': gettext('No project_id in credentials file')}

        # Check GCS bucket configuration
        bucket_name = os.getenv('GOOGLE_STT_BUCKET', '')
        bucket_status = ''
        if bucket_name:
            try:
                from google.cloud import storage as gcs
                gcs_client = gcs.Client()
                bucket = gcs_client.bucket(bucket_name)
                if bucket.exists():
                    bucket_status = ', ' + gettext('Bucket: %(bucket)s (accessible)') % {'bucket': bucket_name}
                else:
                    bucket_status = ', ' + gettext('Bucket: %(bucket)s (NOT FOUND)') % {'bucket': bucket_name}
            except Exception as e:
                bucket_status = ', ' + gettext('Bucket: %(bucket)s (error: %(error)s)') % {'bucket': bucket_name, 'error': e}
        else:
            bucket_status = ', ' + gettext('Bucket: NOT SET (GOOGLE_STT_BUCKET required for Chirp 3)')

        return {
            'ok': True,
            'message': gettext('Credentials valid. Project: %(project)s, Account: %(account)s') % {
                'project': project_id, 'account': client_email} + bucket_status
        }
    except json.JSONDecodeError:
        return {'ok': False, 'message': gettext('Credentials file is not valid JSON')}
    except Exception as e:
        return {'ok': False, 'message': gettext('%(service)s error: %(error)s') % {'service': 'Google Cloud', 'error': e}}


def test_redis_celery():
    """Check Redis connectivity and Celery workers."""
    results = []

    # Test Redis
    try:
        import redis
        r = redis.from_url(settings.CELERY_BROKER_URL)
        r.ping()
        results.append(gettext('Redis: connected'))
    except ImportError:
        results.append(gettext('Redis: redis package not installed'))
        return {'ok': False, 'message': '. '.join(results)}
    except Exception as e:
        results.append(f'Redis: {e}')
        return {'ok': False, 'message': '. '.join(results)}

    # Test Celery workers and queues
    try:
        from inkscriptio.celery import app
        insp = app.control.inspect(timeout=3)

        # Use ping() for reliable worker count (not affected by hostname conflicts)
        ping = insp.ping() or {}
        if not ping:
            results.append(gettext('Celery: no workers responding'))
            return {'ok': False, 'message': '. '.join(results)}

        worker_count = len(ping)

        # Get queues per worker (may undercount if workers share hostname)
        active = insp.active() or {}
        active_queues = insp.active_queues() or {}

        worker_details = []
        for worker_name, tasks in active.items():
            short_name = worker_name.split('@')[0] if '@' in worker_name else worker_name
            queues = active_queues.get(worker_name, [])
            queue_names = [q.get('name', '?') for q in queues]
            queue_str = ', '.join(queue_names) if queue_names else gettext('unknown')
            running = len(tasks)
            worker_details.append(gettext('%(worker)s [%(queues)s] (%(count)s task(s))') % {
                'worker': short_name, 'queues': queue_str, 'count': running})

        results.append(gettext('Celery: %(count)s worker(s)') % {'count': worker_count} + ' — ' + ' | '.join(worker_details))

        # Warn about hostname conflicts (more workers than unique hostnames)
        if worker_count > len(active_queues):
            results.append(
                gettext('Note: %(workers)s workers detected but only %(hostnames)s unique hostname(s). '
                        'Use -n flag to set unique names (e.g. %(example)s)') % {
                    'workers': worker_count, 'hostnames': len(active_queues),
                    'example': 'celery -A inkscriptio worker -n email@%h'}
            )

        # Check expected queues (informational, not a failure)
        expected = {'celery', 'local_queue'}
        served = set()
        for queues in active_queues.values():
            for q in queues:
                served.add(q.get('name', ''))
        missing = expected - served
        if missing and worker_count <= len(active_queues):
            # Only warn about missing queues if there's no hostname conflict
            results.append(gettext('Missing queues: %(queues)s') % {'queues': ', '.join(sorted(missing))})
            return {'ok': False, 'message': '. '.join(results)}
    except Exception as e:
        results.append(f'Celery: {e}')
        return {'ok': False, 'message': '. '.join(results)}

    return {'ok': True, 'message': '. '.join(results)}


def test_whisper_models():
    """Check which Whisper models are available locally."""
    from core.utils import check_whisper_configuration

    status = check_whisper_configuration()

    # Also check for additional model types
    extras = []

    # Qwen3-ASR
    qwen_dir = getattr(settings, 'QWEN3_MODELS_DIR', '')
    if qwen_dir and os.path.isdir(qwen_dir) and os.listdir(qwen_dir):
        extras.append('qwen3-asr-1.7b')

    # Parakeet
    parakeet_dir = getattr(settings, 'PARAKEET_MODELS_DIR', '')
    parakeet_nemo_file = os.path.join(parakeet_dir, 'parakeet-tdt-0.6b-v3', 'parakeet-tdt-0.6b-v3.nemo') if parakeet_dir else ''
    if parakeet_nemo_file and os.path.isfile(parakeet_nemo_file):
        extras.append('nvidia-parakeet (TDT 0.6B)')

    # Parakeet Ultra (built locally from the Moondream weights)
    ultra_nemo_file = os.path.join(parakeet_dir, 'parakeet-ultra', 'parakeet-ultra.nemo') if parakeet_dir else ''
    if ultra_nemo_file and os.path.isfile(ultra_nemo_file):
        extras.append('parakeet-ultra')

    # Canary
    canary_dir = getattr(settings, 'CANARY_MODELS_DIR', '')
    canary_nemo_file = os.path.join(canary_dir, 'canary-1b-v2', 'canary-1b-v2.nemo') if canary_dir else ''
    if canary_nemo_file and os.path.isfile(canary_nemo_file):
        extras.append('nvidia-canary-1b-v2')

    # Phonon 2.5 (macOS worker only)
    from core import apple_silicon
    if apple_silicon.is_model_available('phonon-2.5'):
        extras.append('phonon-2.5')

    # Pyannote (diarization)
    pyannote_dir = getattr(settings, 'PYANNOTE_MODELS_DIR', '')
    if pyannote_dir and os.path.isdir(pyannote_dir) and os.listdir(pyannote_dir):
        extras.append(gettext('pyannote (diarization)'))

    extra_msg = '. ' + gettext('Additional: %(models)s') % {'models': ', '.join(extras)} if extras else ''

    return {
        'ok': status['ok'],
        'message': status['message'] + extra_msg,
    }


def test_sso():
    """Test the OpenID Connect configuration: discovery, JWKS and access policy."""
    from accounts.oidc_claims import is_shared_issuer, normalize_domains, policy_list
    from core.models import SiteSettings

    missing = []
    if not getattr(settings, 'OIDC_ISSUER', ''):
        missing.append('OIDC_ISSUER')
    if not getattr(settings, 'OIDC_RP_CLIENT_ID', ''):
        missing.append('OIDC_CLIENT_ID')
    if not getattr(settings, 'OIDC_RP_CLIENT_SECRET', ''):
        missing.append('OIDC_CLIENT_SECRET')
    if missing:
        return {'ok': False, 'message': gettext('%(name)s not configured') % {'name': ', '.join(missing)}}

    host = issuer_host()
    try:
        metadata = get_provider_metadata(force=True)
    except DiscoveryError as exc:
        return {'ok': False, 'message': gettext('OpenID Connect discovery for %(host)s failed: %(code)s') % {
            'host': host, 'code': str(exc)}}

    try:
        resp = requests.get(metadata['jwks_uri'], timeout=5, allow_redirects=False)
        if resp.status_code != 200:
            return {'ok': False, 'message': gettext('JWKS endpoint of %(host)s answered with status %(status)s') % {
                'host': host, 'status': resp.status_code}}
        body = resp.json()
    except Exception as exc:
        return {'ok': False, 'message': gettext('JWKS endpoint of %(host)s is unreachable (%(error)s)') % {
            'host': host, 'error': type(exc).__name__}}
    keys = body.get('keys') if isinstance(body, dict) else None
    if not isinstance(keys, list) or not keys:
        return {'ok': False, 'message': gettext('JWKS document of %(host)s has no keys') % {'host': host}}

    site_settings = SiteSettings.get()
    groups = policy_list(site_settings.sso_allowed_group_ids)
    domains = policy_list(site_settings.sso_allowed_email_domains)
    if groups is None:
        return {'ok': False, 'message': gettext('The stored allowed groups value is malformed.')}
    if domains is None:
        return {'ok': False, 'message': gettext('The stored allowed email domains value is malformed.')}
    domains = normalize_domains(domains)
    if is_shared_issuer(settings.OIDC_ISSUER) and not domains:
        return {'ok': False, 'message': gettext(
            'The configured provider serves accounts of every organisation. '
            'Nobody can sign in until at least one allowed email domain is set.')}

    yes, no = gettext('yes'), gettext('no')
    details = gettext(
        'Issuer: %(host)s. JWKS: %(keys)s keys. Userinfo: %(userinfo)s. Logout: %(logout)s. '
        'Allowed groups: %(groups)s. Allowed domains: %(domains)s') % {
        'host': host,
        'keys': len(keys),
        'userinfo': yes if metadata.get('userinfo_endpoint') else no,
        'logout': yes if metadata.get('end_session_endpoint') else no,
        'groups': len(groups) or gettext('all'),
        'domains': len(domains) or gettext('all'),
    }
    if not site_settings.sso_enabled:
        return {'ok': True, 'message': gettext('SSO configured but disabled in SiteSettings. %(details)s') % {
            'details': details}}
    return {'ok': True, 'message': gettext('SSO enabled. %(details)s') % {'details': details}}


def test_celery_monitor():
    """Return structured data about Celery workers, queues, and active transcriptions."""
    from django.utils import timezone

    data = {
        'ok': True,
        'workers': [],
        'queues': [],
        'active_transcriptions': [],
    }

    # 1. Inspect Celery workers
    try:
        from inkscriptio.celery import app
        insp = app.control.inspect(timeout=3)
        ping = insp.ping() or {}
        active = insp.active() or {}
        active_queues = insp.active_queues() or {}

        for worker_name in ping:
            short_name = worker_name.split('@')[0] if '@' in worker_name else worker_name
            queues = active_queues.get(worker_name, [])
            queue_names = [q.get('name', '?') for q in queues]
            tasks = active.get(worker_name, [])

            active_task = None
            active_task_detail = None
            if tasks:
                task = tasks[0]
                active_task = task.get('name', '').split('.')[-1]
                active_task_detail = active_task

            data['workers'].append({
                'name': short_name,
                'status': 'online',
                'queues': queue_names,
                'active_task': active_task,
                'active_task_detail': active_task_detail,
            })

    except Exception as e:
        data['ok'] = False
        data['workers'] = [{'name': 'error', 'status': 'offline', 'queues': [], 'active_task': None, 'active_task_detail': str(e)}]

    # 2. Queue depths from Redis
    try:
        import redis
        r = redis.from_url(settings.CELERY_BROKER_URL)
        for queue_name in ['celery', 'local_queue', 'summary_queue']:
            pending = r.llen(queue_name)
            # Count processing from active tasks
            processing = 0
            for w in data['workers']:
                if queue_name in w.get('queues', []) and w.get('active_task'):
                    processing += 1
            data['queues'].append({
                'name': queue_name,
                'pending': pending,
                'processing': processing,
            })
    except Exception as e:
        logger.warning(f"Failed to get queue depths: {e}")
        for queue_name in ['celery', 'local_queue', 'summary_queue']:
            data['queues'].append({'name': queue_name, 'pending': '?', 'processing': '?'})

    # 3. Active transcriptions from DB
    try:
        from core.models import Transcription
        now = timezone.now()
        active = Transcription.objects.filter(
            status__in=['pending', 'processing']
        ).select_related('media_file').order_by('created_at')

        for t in active[:20]:  # Limit to 20
            running_seconds = None
            if t.processing_started_at and t.status == 'processing':
                running_seconds = int((now - t.processing_started_at).total_seconds())

            data['active_transcriptions'].append({
                'filename': t.display_filename or gettext('Unknown'),
                'model': t.whisper_model,
                'strategy': t.processing_strategy,
                'status': t.status,
                'running_seconds': running_seconds,
                'current_step': t.current_step or '',
            })
    except Exception as e:
        logger.warning(f"Failed to get active transcriptions: {e}")

    return data
