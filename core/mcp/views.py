"""POST /mcp: the stateless MCP endpoint (API key auth, no session, no CORS).

Never log the body, the Authorization header or tool arguments.
"""
import base64
import binascii
import json
from urllib.parse import urlsplit

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django_ratelimit.core import is_ratelimited

from accounts.api_auth import api_key_required
from core.mcp import protocol, tools  # noqa: F401  (tools register at import)

MAX_BODY_BYTES = 65536
DEFAULT_PORTS = {'http': 80, 'https': 443}
BASE64_PREFIX = '=?base64?'
BASE64_SUFFIX = '?='


def _normalized_origin(value):
    """`scheme://host[:port]` in lower case without the default port, or None."""
    try:
        parts = urlsplit(value.strip())
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in DEFAULT_PORTS or not parts.hostname:
        return None
    host = parts.hostname.lower()
    if port is None or port == DEFAULT_PORTS[scheme]:
        return f'{scheme}://{host}'
    return f'{scheme}://{host}:{port}'


def _origin_allowed(origin):
    # Streamable HTTP, Security: validate Origin against DNS rebinding; exact match only.
    if origin is None:
        return True
    candidate = _normalized_origin(origin)
    if candidate is None:
        return False
    allowed = {_normalized_origin(value) for value in [settings.SITE_URL, *settings.CSRF_TRUSTED_ORIGINS]}
    return candidate in allowed


def _too_large(request):
    try:
        if int(request.META.get('CONTENT_LENGTH') or 0) > MAX_BODY_BYTES:
            return True
    except ValueError:
        pass
    return len(request.body) > MAX_BODY_BYTES


def _decode_header(value):
    # 2026-07-28 Streamable HTTP, Value Encoding: =?base64?...?= is decoded before comparing.
    if value.startswith(BASE64_PREFIX) and value.endswith(BASE64_SUFFIX):
        try:
            return base64.b64decode(value[len(BASE64_PREFIX):-len(BASE64_SUFFIX)], validate=True).decode('utf-8')
        except (binascii.Error, UnicodeDecodeError):
            return None
    return value


def _header_mismatch(request, message, header_version):
    """2026-07-28 Streamable HTTP, Server Validation: Mcp-Method / Mcp-Name against the body.

    A present header must match in every revision; in 2026-07-28 a request
    (not a notification) must also carry them.
    """
    if not isinstance(message, dict) or not isinstance(message.get('method'), str):
        return None
    method = message['method']
    params = message.get('params') if isinstance(message.get('params'), dict) else {}
    required = header_version == protocol.MODERN_VERSION and 'id' in message
    header_method = request.headers.get('Mcp-Method')
    if header_method is None:
        if required:
            return 'Mcp-Method header is missing'
    elif header_method != method:
        return 'Mcp-Method header does not match the body'
    body_name = params.get('name') if method in ('tools/call', 'prompts/get') else params.get('uri')
    header_name = request.headers.get('Mcp-Name')
    if header_name is None:
        if required and method in ('tools/call', 'resources/read', 'prompts/get'):
            return 'Mcp-Name header is missing'
    elif _decode_header(header_name) != body_name:
        return 'Mcp-Name header does not match the body'
    return None


def _rate_limited():
    response = JsonResponse({'error': 'rate limited'}, status=429)
    response['Retry-After'] = '60'
    return response


def _dispatch(request):
    if is_ratelimited(request, group=protocol.REQUESTS_RATE_GROUP, key='user',
                      rate=protocol.REQUESTS_RATE, increment=True):
        return _rate_limited()
    try:
        message = json.loads(request.body)
    except (ValueError, UnicodeDecodeError, RecursionError):
        # RecursionError: deeply nested arrays fit in 64 kB.
        return JsonResponse(protocol.error(None, protocol.PARSE_ERROR, 'Parse error'), status=400)
    header_version = request.headers.get('MCP-Protocol-Version')
    mismatch = _header_mismatch(request, message, header_version)
    if mismatch:
        body = protocol.error(protocol.readable_id(message), protocol.HEADER_MISMATCH,
                              f'Header mismatch: {mismatch}')
        return JsonResponse(body, status=400)
    status, body = protocol.handle(request, message, header_version)
    if body is None:
        return HttpResponse(status=status)
    response = JsonResponse(body, status=status, safe=False)
    if status == 429:
        response['Retry-After'] = '60'
    return response


_authenticated = api_key_required(_dispatch)


@csrf_exempt
def endpoint(request):
    request.get_host()  # 400 for a host outside ALLOWED_HOSTS, whatever the middleware order
    if request.method != 'POST':
        response = JsonResponse({'error': 'method not allowed'}, status=405)
        response['Allow'] = 'POST'
        return response
    if _too_large(request):
        return JsonResponse({'error': 'request too large'}, status=413)
    from core.models import SiteSettings
    site = SiteSettings.get()
    if not site.api_enabled:
        return JsonResponse({'error': 'api disabled'}, status=403)
    if not site.mcp_enabled:
        return JsonResponse({'error': 'mcp disabled'}, status=403)
    if not _origin_allowed(request.headers.get('Origin')):
        return JsonResponse({'error': 'origin not allowed'}, status=403)
    response = _authenticated(request)
    if response.status_code == 401:
        response['WWW-Authenticate'] = 'Bearer'
    return response
