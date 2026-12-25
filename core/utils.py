"""
Utility functions for the core app.
"""
import os
import re
import logging
import subprocess
import tempfile
import mimetypes
from urllib.parse import urlparse, unquote
from django.conf import settings
from django.core.files.base import ContentFile

import requests
from .net_guard import guarded_session

logger = logging.getLogger(__name__)
security_logger = logging.getLogger('django.security')


def log_security_event(event_type: str, message: str, request=None, level='WARNING', extra=None):
    """
    Log a security-related event.

    Args:
        event_type: Type of event (e.g., 'LOGIN_FAILED', 'UPLOAD_BLOCKED', 'RATE_LIMITED')
        message: Human-readable message
        request: Django request object (optional, for IP/user info)
        level: Log level ('INFO', 'WARNING', 'ERROR')
        extra: Additional context dict
    """
    log_data = {
        'event_type': event_type,
        'message': message,
    }

    if request:
        log_data['ip'] = get_client_ip(request)
        log_data['user'] = str(request.user) if request.user.is_authenticated else 'anonymous'
        log_data['path'] = request.path
        log_data['method'] = request.method

    if extra:
        log_data.update(extra)

    log_message = f"[{event_type}] {message} | {log_data}"

    if level == 'INFO':
        security_logger.info(log_message)
    elif level == 'WARNING':
        security_logger.warning(log_message)
    elif level == 'ERROR':
        security_logger.error(log_message)
    else:
        security_logger.warning(log_message)


def get_client_ip(request) -> str:
    """Get client IP address from request, handling proxies.

    Uses the RIGHTMOST X-Forwarded-For entry: the reverse proxy appends the
    real client IP last, while leftmost entries are client-controlled and
    spoofable (NPM and default nginx use $proxy_add_x_forwarded_for).
    """
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        ip = x_forwarded_for.split(',')[-1].strip()
    else:
        ip = request.META.get('REMOTE_ADDR', 'unknown')
    return ip


# SharePoint/OneDrive hosts (matched against the URL host, never the whole URL)
SHAREPOINT_HOST_SUFFIXES = ('sharepoint.com', 'onedrive.live.com', '1drv.ms')


def is_sharepoint_url(url: str) -> bool:
    """Check if URL is a SharePoint or OneDrive sharing link."""
    try:
        host = (urlparse(url).hostname or '').lower()
    except ValueError:
        return False
    return any(host == suffix or host.endswith('.' + suffix) for suffix in SHAREPOINT_HOST_SUFFIXES)


def extract_filename_from_url(url: str, response: requests.Response = None) -> str:
    """
    Extract filename from URL or Content-Disposition header.
    """
    # Try Content-Disposition header first
    if response and 'Content-Disposition' in response.headers:
        cd = response.headers['Content-Disposition']
        # Try to extract filename from header
        matches = re.findall(r'filename[*]?=["\']?([^"\';]+)', cd)
        if matches:
            filename = unquote(matches[-1])
            return filename.strip()

    # Fall back to URL path
    parsed = urlparse(url)
    path = unquote(parsed.path)
    filename = os.path.basename(path)

    if filename:
        return filename

    return 'downloaded_file'


def get_mime_type_from_response(response: requests.Response, filename: str) -> str:
    """Get MIME type from response headers or guess from filename."""
    content_type = response.headers.get('Content-Type', '')

    # Clean up content type (remove charset etc.)
    if ';' in content_type:
        content_type = content_type.split(';')[0].strip()

    # If we got a valid audio/video type, use it
    if content_type and (content_type.startswith('audio/') or content_type.startswith('video/')):
        return content_type

    # Guess from filename
    guessed, _ = mimetypes.guess_type(filename)
    if guessed:
        return guessed

    return content_type or 'application/octet-stream'


def get_allowed_mime_types() -> list:
    """Get list of allowed audio/video MIME types from settings."""
    from django.conf import settings
    return settings.ALLOWED_AUDIO_TYPES + settings.ALLOWED_VIDEO_TYPES


def is_allowed_mime_type(mime_type: str) -> bool:
    """Check if MIME type is an allowed audio/video type."""
    if not mime_type:
        return False
    # Clean up mime type (remove charset, etc.)
    mime_type = mime_type.split(';')[0].strip().lower()
    allowed = get_allowed_mime_types()
    return mime_type in allowed or mime_type.startswith('audio/') or mime_type.startswith('video/')


def validate_content_is_media(content: bytes) -> dict:
    """
    Validate that content is actually an audio/video file using magic bytes.

    Returns dict with:
    - valid: bool
    - mime_type: str (detected)
    - error: str (if invalid)
    """
    import magic
    from django.utils.translation import gettext

    if len(content) < 12:
        return {
            'valid': False,
            'mime_type': None,
            'error': gettext('File too small to detect type.'),
        }

    mime = magic.Magic(mime=True)
    detected_mime = mime.from_buffer(content[:4096])

    if is_allowed_mime_type(detected_mime):
        return {
            'valid': True,
            'mime_type': detected_mime,
            'error': None,
        }

    return {
        'valid': False,
        'mime_type': detected_mime,
        'error': gettext('File type "%(mime_type)s" is not supported. Only audio/video files are allowed.') % {
            'mime_type': detected_mime,
        },
    }


def download_file_from_url_streaming(
    url: str,
    media_file=None,
    timeout: int = 120,
    max_size_mb: int = 500,
    microsoft_token: str = None,
) -> dict:
    """
    Stream-download a URL directly to a temp file on disk, updating
    media_file.download_bytes / download_total_bytes periodically.

    Unlike download_file_from_url, this function does NOT accumulate the full
    file in memory — critical for large videos. Progress is throttled so DB
    writes happen no more than once per 500KB OR once per second.

    For SharePoint/OneDrive URLs, delegates to the existing non-streaming
    download_file_from_url (memory-bound, no progress tracking). SharePoint
    streaming is a future improvement.

    Returns dict with:
    - success: bool
    - error: str (if failed)
    - filename: str
    - file_path: str (absolute path to temp file; caller must consume and delete)
    - mime_type: str
    - file_size: int
    """
    import time

    # SharePoint falls back to the in-memory path for now
    if is_sharepoint_url(url):
        legacy = download_file_from_url(
            url,
            timeout=timeout,
            max_size_mb=max_size_mb,
            microsoft_token=microsoft_token,
        )
        if not legacy.get('success'):
            return legacy
        # Write the in-memory content to a temp file so caller gets the same shape
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix='.download')
        try:
            tmp.write(legacy['content'])
        finally:
            tmp.close()
        if media_file is not None:
            media_file.download_bytes = legacy['file_size']
            media_file.download_total_bytes = legacy['file_size']
            media_file.save(update_fields=['download_bytes', 'download_total_bytes'])
        return {
            'success': True,
            'filename': legacy['filename'],
            'file_path': tmp.name,
            'mime_type': legacy['mime_type'],
            'file_size': legacy['file_size'],
        }

    # Reset progress state (defensive against retries)
    if media_file is not None:
        media_file.download_bytes = 0
        media_file.download_total_bytes = 0
        media_file.save(update_fields=['download_bytes', 'download_total_bytes'])

    try:
        # HEAD check for size and content type (best-effort — some servers don't support HEAD)
        try:
            head = guarded_session().head(url, timeout=10, allow_redirects=True)
            content_length = head.headers.get('Content-Length')
            if content_length:
                size_mb = int(content_length) / (1024 * 1024)
                if size_mb > max_size_mb:
                    return {
                        'success': False,
                        'error': f'File too large: {size_mb:.1f} MB (max {max_size_mb} MB)',
                    }
            head_ctype = head.headers.get('Content-Type', '').lower()
            if 'text/html' in head_ctype:
                return {
                    'success': False,
                    'error': (
                        'URL returns HTML instead of a media file. '
                        'This might be a login page. Please use a direct download URL.'
                    ),
                }
        except requests.RequestException:
            # HEAD failed — continue with GET
            pass

        response = guarded_session().get(url, timeout=timeout, allow_redirects=True, stream=True)
        response.raise_for_status()

        ctype = response.headers.get('Content-Type', '').lower()
        if 'text/html' in ctype:
            return {
                'success': False,
                'error': 'URL returns HTML instead of a media file. Please use a direct download URL.',
            }

        # Content-Length may be missing (chunked transfer) — 0 = unknown
        total = int(response.headers.get('Content-Length', 0) or 0)
        if media_file is not None and total:
            media_file.download_total_bytes = total
            media_file.save(update_fields=['download_total_bytes'])

        max_bytes = max_size_mb * 1024 * 1024
        CHUNK_SIZE = 64 * 1024
        BYTES_THRESHOLD = 500 * 1024
        TIME_THRESHOLD = 1.0

        downloaded = 0
        last_bytes_update = 0
        last_time_update = time.monotonic()
        content_validated = False
        head_buffer = b''

        tmp = tempfile.NamedTemporaryFile(delete=False, suffix='.download')
        tmp_path = tmp.name
        try:
            for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                if not chunk:
                    continue
                tmp.write(chunk)
                downloaded += len(chunk)

                # Validate media type after first ~8KB (same rule as download_file_from_url)
                if not content_validated:
                    head_buffer += chunk
                    if len(head_buffer) >= 8192:
                        validation = validate_content_is_media(head_buffer)
                        if not validation['valid']:
                            tmp.close()
                            try:
                                os.unlink(tmp_path)
                            except OSError:
                                pass
                            return {
                                'success': False,
                                'error': validation['error'],
                            }
                        content_validated = True
                        detected_mime = validation['mime_type']

                if downloaded > max_bytes:
                    tmp.close()
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass
                    return {
                        'success': False,
                        'error': f'File exceeds maximum size of {max_size_mb} MB',
                    }

                # Throttled progress update: every 500KB OR every 1s
                if media_file is not None:
                    now = time.monotonic()
                    if (downloaded - last_bytes_update >= BYTES_THRESHOLD
                            or now - last_time_update >= TIME_THRESHOLD):
                        media_file.download_bytes = downloaded
                        media_file.save(update_fields=['download_bytes'])
                        last_bytes_update = downloaded
                        last_time_update = now
        finally:
            tmp.close()

        # Small file (<8KB) — validate now
        if not content_validated:
            with open(tmp_path, 'rb') as f:
                head_buffer = f.read(8192)
            validation = validate_content_is_media(head_buffer)
            if not validation['valid']:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                return {'success': False, 'error': validation['error']}
            detected_mime = validation['mime_type']

        # Final progress update so the UI sees 100% / final byte count
        if media_file is not None:
            media_file.download_bytes = downloaded
            if not media_file.download_total_bytes:
                media_file.download_total_bytes = downloaded
            media_file.save(update_fields=['download_bytes', 'download_total_bytes'])

        filename = extract_filename_from_url(url, response)
        mime_type = detected_mime or get_mime_type_from_response(response, filename)

        return {
            'success': True,
            'filename': filename,
            'file_path': tmp_path,
            'mime_type': mime_type,
            'file_size': downloaded,
        }

    except requests.exceptions.Timeout:
        return {'success': False, 'error': 'Download timed out. The server might be slow or unreachable.'}
    except requests.exceptions.RequestException as e:
        return {'success': False, 'error': f'Download failed: {str(e)}'}
    except Exception as e:
        logger.exception(f"Unexpected error streaming from URL: {url}")
        return {'success': False, 'error': f'Unexpected error: {str(e)}'}


def download_file_from_url(
    url: str,
    timeout: int = 60,
    max_size_mb: int = 500,
    microsoft_token: str = None
) -> dict:
    """
    Download a file from URL with security validation.

    Security measures:
    - Validates Content-Type header before download
    - Validates actual content (magic bytes) after first chunk
    - Only allows audio/video files
    - Size limit enforced

    Returns dict with:
    - success: bool
    - error: str (if failed)
    - filename: str
    - content: bytes
    - mime_type: str
    - file_size: int
    - needs_auth: bool (for SharePoint org links)
    - is_sharepoint: bool

    For SharePoint/OneDrive URLs, uses Microsoft Graph API.
    """
    # Check for SharePoint/OneDrive - use Graph API
    if is_sharepoint_url(url):
        from .sharepoint import download_sharepoint_file, is_azure_ad_configured

        result = download_sharepoint_file(url, access_token=microsoft_token, max_size_mb=max_size_mb)
        result['is_sharepoint'] = True

        # Validate downloaded content is actually media
        if result.get('success') and result.get('content'):
            validation = validate_content_is_media(result['content'])
            if not validation['valid']:
                return {
                    'success': False,
                    'error': validation['error'],
                    'is_sharepoint': True,
                    'needs_auth': False,
                }
            # Use detected MIME type (more accurate than header)
            result['mime_type'] = validation['mime_type']

        # If needs auth but Azure AD is not configured, provide instructions
        if result.get('needs_auth') and not is_azure_ad_configured():
            result['error'] = (
                'This SharePoint link requires authentication, but Microsoft integration '
                'is not configured. Please download the file manually and upload it.'
            )

        return result

    try:
        # First, make a HEAD request to check size and type
        head_response = guarded_session().head(url, timeout=10, allow_redirects=True)

        content_length = head_response.headers.get('Content-Length')
        if content_length:
            size_mb = int(content_length) / (1024 * 1024)
            if size_mb > max_size_mb:
                return {
                    'success': False,
                    'error': f'File too large: {size_mb:.1f} MB (max {max_size_mb} MB)',
                }

        content_type = head_response.headers.get('Content-Type', '')

        # Check if it's HTML (probably an error page or login)
        if 'text/html' in content_type.lower():
            return {
                'success': False,
                'error': (
                    'URL returns HTML instead of a media file. '
                    'This might be a login page or sharing link that requires authentication. '
                    'Please use a direct download URL.'
                ),
            }

        # Early check: Content-Type should indicate audio/video
        if content_type and not is_allowed_mime_type(content_type):
            # Allow if we can't determine type (will validate content later)
            if not content_type.startswith('application/octet-stream'):
                return {
                    'success': False,
                    'error': f'URL does not point to an audio/video file (Content-Type: {content_type}). Only audio/video files are supported.',
                }

        # Download the file with streaming
        response = guarded_session().get(url, timeout=timeout, allow_redirects=True, stream=True)
        response.raise_for_status()

        # Check actual content type from response
        actual_content_type = response.headers.get('Content-Type', '')
        if 'text/html' in actual_content_type.lower():
            return {
                'success': False,
                'error': (
                    'URL returns HTML instead of a media file. '
                    'Please use a direct download URL to the audio/video file.'
                ),
            }

        # Read content with size limit and early validation
        max_bytes = max_size_mb * 1024 * 1024
        content = b''
        content_validated = False

        for chunk in response.iter_content(chunk_size=8192):
            content += chunk

            # After first 8KB, validate that this is actually a media file
            if not content_validated and len(content) >= 8192:
                validation = validate_content_is_media(content)
                if not validation['valid']:
                    return {
                        'success': False,
                        'error': validation['error'],
                    }
                content_validated = True

            if len(content) > max_bytes:
                return {
                    'success': False,
                    'error': f'File exceeds maximum size of {max_size_mb} MB',
                }

        # Final validation if file was smaller than 8KB
        if not content_validated:
            validation = validate_content_is_media(content)
            if not validation['valid']:
                return {
                    'success': False,
                    'error': validation['error'],
                }

        filename = extract_filename_from_url(url, response)

        # Use magic-detected MIME type (more reliable)
        final_validation = validate_content_is_media(content)
        mime_type = final_validation.get('mime_type') or get_mime_type_from_response(response, filename)

        return {
            'success': True,
            'filename': filename,
            'content': content,
            'mime_type': mime_type,
            'file_size': len(content),
        }

    except requests.exceptions.Timeout:
        return {
            'success': False,
            'error': 'Download timed out. The server might be slow or unreachable.',
        }
    except requests.exceptions.RequestException as e:
        return {
            'success': False,
            'error': f'Download failed: {str(e)}',
        }
    except Exception as e:
        logger.exception(f"Unexpected error downloading from URL: {url}")
        return {
            'success': False,
            'error': f'Unexpected error: {str(e)}',
        }


def get_whisper_config():
    """Get Whisper configuration from settings."""
    return {
        'models_dir': getattr(settings, 'WHISPER_MODELS_DIR', None),
        'local_files_only': getattr(settings, 'WHISPER_LOCAL_FILES_ONLY', False),
        'default_model': getattr(settings, 'WHISPER_DEFAULT_MODEL', 'base'),
    }


# Sizes listed by the diagnostics.
KNOWN_WHISPER_SIZES = ('tiny', 'base', 'small', 'medium', 'large-v3', 'turbo')

# faster-whisper downloads most sizes from Systran/faster-whisper-<size>;
# these come from another repository (faster_whisper.utils._MODELS).
WHISPER_CACHE_DIRS = {
    'turbo': 'models--mobiuslabsgmbh--faster-whisper-large-v3-turbo',
}


def _hub_cache_has_model(repo_dir: str) -> bool:
    """True when the Hugging Face cache folder holds the weights an offline load opens.

    Offline, the loader follows refs/main to one snapshot. An interrupted
    download leaves the folder without the ref or without model.bin.
    """
    try:
        with open(os.path.join(repo_dir, "refs", "main"), encoding="utf-8") as fh:
            revision = fh.read().strip()
    except (OSError, UnicodeDecodeError):
        return False
    return bool(revision) and os.path.isfile(os.path.join(repo_dir, "snapshots", revision, "model.bin"))


def is_whisper_model_available(model_size: str) -> bool:
    """
    Check if a Whisper model is available locally.

    Returns True if:
    - local_files_only is False (models will be downloaded on demand)
    - local_files_only is True and the model exists in models_dir
    - it is a cloud-based model or placeholder
    """
    # Cloud models are always "available" for the dispatcher
    from core.transcription_policy import CLOUD_MODELS
    if model_size in CLOUD_MODELS:
        return True

    # macOS worker: only Apple Silicon (MLX) models, from the MLX model cache
    from core import apple_silicon
    if apple_silicon.is_macos_platform():
        return apple_silicon.is_model_available(model_size)
    # Phonon runs only on a macOS worker
    if model_size == 'phonon-2.5':
        return False

    # NeMo placeholders: availability is resolved when the model loads
    if model_size in ['nvidia-parakeet', 'nvidia-canary-1b-v2']:
        return True
    # Parakeet Ultra has no NeMo checkpoint on the hub: available once built
    # by scripts/download_parakeet_ultra_models.py
    if model_size == 'parakeet-ultra':
        return parakeet_ultra_ready()

    config = get_whisper_config()

    # Qwen3-ASR: check its own model directory
    if model_size == 'qwen3-asr-1.7b':
        if not config['local_files_only']:
            return True
        qwen3_dir = getattr(settings, 'QWEN3_MODELS_DIR', None)
        if qwen3_dir:
            local_path = os.path.join(qwen3_dir, "Qwen3-ASR-1.7B")
            return os.path.isdir(local_path)
        return False

    # If not in offline mode, models will be downloaded as needed
    if not config['local_files_only']:
        return True

    models_dir = config['models_dir']
    if not models_dir:
        return False

    # WhisperX loads the plain faster-whisper files (whisperx-large-v3 -> large-v3)
    from core.streaming.live_models import loaded_model_name
    model_size = loaded_model_name(model_size)

    # Check if model directory exists
    # faster-whisper stores models in subdirectories named like "models--Systran--faster-whisper-base"
    model_patterns = [
        WHISPER_CACHE_DIRS.get(model_size, f"models--Systran--faster-whisper-{model_size}"),
        f"faster-whisper-{model_size}",
        model_size,
    ]

    for pattern in model_patterns:
        model_path = os.path.join(models_dir, pattern)
        if os.path.isdir(model_path):
            # Check if it contains the model files
            model_bin = os.path.join(model_path, "model.bin")
            if os.path.exists(model_bin) or _hub_cache_has_model(model_path):
                return True

    return False


def get_available_models() -> list:
    """Get list of locally available Whisper models."""
    config = get_whisper_config()

    if not config['local_files_only']:
        # All models available via download
        return list(KNOWN_WHISPER_SIZES)

    models_dir = config['models_dir']
    if not models_dir or not os.path.isdir(models_dir):
        return []

    available = []

    for model in KNOWN_WHISPER_SIZES:
        if is_whisper_model_available(model):
            available.append(model)

    return available


def check_whisper_configuration() -> dict:
    """
    Check Whisper configuration and return status.

    Returns dict with:
    - ok: bool - whether configuration is valid
    - message: str - status message
    - available_models: list - list of available models
    """
    from django.utils.translation import gettext

    config = get_whisper_config()

    # If not in offline mode, everything is OK
    if not config['local_files_only']:
        return {
            'ok': True,
            'message': gettext('Online mode - models will be downloaded as needed'),
            'available_models': list(KNOWN_WHISPER_SIZES),
            'offline_mode': False,
        }

    # Offline mode - check models directory
    models_dir = config['models_dir']

    if not models_dir:
        return {
            'ok': False,
            'message': gettext('WHISPER_LOCAL_FILES_ONLY=True but WHISPER_MODELS_DIR is not set'),
            'available_models': [],
            'offline_mode': True,
        }

    if not os.path.isdir(models_dir):
        return {
            'ok': False,
            'message': gettext('WHISPER_LOCAL_FILES_ONLY=True but models directory does not exist: %(path)s') % {'path': models_dir},
            'available_models': [],
            'offline_mode': True,
        }

    available = get_available_models()

    if not available:
        return {
            'ok': False,
            'message': gettext('WHISPER_LOCAL_FILES_ONLY=True but no models found in: %(path)s. Run: python scripts/download_models.py') % {'path': models_dir},
            'available_models': [],
            'offline_mode': True,
        }

    return {
        'ok': True,
        'message': gettext('Offline mode - %(count)s model(s) available: %(models)s') % {
            'count': len(available), 'models': ', '.join(available)},
        'available_models': available,
        'offline_mode': True,
    }


def log_whisper_status():
    """Log Whisper configuration status at startup."""
    status = check_whisper_configuration()

    if status['ok']:
        logger.info(f"[InkScriptio] Whisper: {status['message']}")
    else:
        logger.error(f"[InkScriptio] Whisper configuration error: {status['message']}")

    return status


# =============================================================================
# Audio Splitting and Merging Utilities
# =============================================================================

def get_audio_duration(file_path: str) -> float:
    """Get audio duration in seconds using ffprobe."""
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", file_path
    ]
    try:
        result = subprocess.run(cmd, check=True, capture_output=True, text=True)
        return float(result.stdout.strip())
    except (subprocess.CalledProcessError, ValueError) as e:
        logger.warning(f"[InkScriptio] ffprobe error getting duration: {e}")
        return 0.0


def split_audio(audio_path: str, chunk_minutes: int, overlap_seconds: int, output_dir: str) -> list:
    """
    Split audio file into chunks using FFmpeg.

    Args:
        audio_path: Path to input audio file
        chunk_minutes: Duration of each chunk in minutes
        overlap_seconds: Overlap between chunks in seconds
        output_dir: Directory to store chunk files

    Returns:
        List of tuples: [(chunk_path, start_seconds, end_seconds), ...]
    """
    # Get total duration using ffprobe
    duration = get_audio_duration(audio_path)
    if duration <= 0:
        raise ValueError("Could not determine audio duration")

    chunk_duration = chunk_minutes * 60
    chunks = []
    start = 0
    chunk_index = 0

    while start < duration:
        end = min(start + chunk_duration + overlap_seconds, duration)
        chunk_path = os.path.join(output_dir, f"chunk_{chunk_index:03d}.wav")

        # Extract chunk using FFmpeg
        cmd = [
            "ffmpeg", "-i", audio_path,
            "-ss", str(start),
            "-t", str(end - start),
            "-ar", "16000", "-ac", "1",
            "-c:a", "pcm_s16le",
            chunk_path, "-y"
        ]
        subprocess.run(cmd, check=True, capture_output=True)

        chunks.append((chunk_path, start, end))
        if end >= duration:
            # This chunk already reaches the end. A further chunk would only
            # repeat audio from the overlap, or be empty when the length is an
            # exact multiple of the chunk duration (NeMo fails on empty audio).
            break
        start += chunk_duration  # Next chunk starts where this one ends (minus overlap already included)
        chunk_index += 1

    return chunks


def map_speakers_to_diarization(segments: list, diarization_df, chunk_start_seconds: float) -> list:
    """
    Map transcription segments to global speaker IDs from diarization.

    Args:
        segments: List of segment dicts with 'start', 'end', 'text'
        diarization_df: DataFrame with 'start', 'end', 'speaker' columns (or None)
        chunk_start_seconds: Offset of this chunk in the original audio

    Returns:
        Segments with 'speaker' field mapped to global IDs
    """
    if diarization_df is None or len(diarization_df) == 0:
        # No diarization - just adjust timestamps
        return [
            {
                'start': round(chunk_start_seconds + seg['start'], 2),
                'end': round(chunk_start_seconds + seg['end'], 2),
                'text': seg['text'],
                'speaker': seg.get('speaker')
            }
            for seg in segments
        ]

    result = []
    for seg in segments:
        # Convert chunk-local timestamps to global timestamps
        global_start = chunk_start_seconds + seg['start']
        global_end = chunk_start_seconds + seg['end']
        seg_midpoint = (global_start + global_end) / 2

        # Find overlapping diarization segment
        speaker = None
        for _, diar_row in diarization_df.iterrows():
            if diar_row['start'] <= seg_midpoint <= diar_row['end']:
                speaker = diar_row['speaker']
                break

        result.append({
            'start': round(global_start, 2),
            'end': round(global_end, 2),
            'text': seg['text'],
            'speaker': speaker
        })

    return result


def chunk_result_entry(chunk_index: int, chunk_start: float, segments: list, chunk_end: float = None) -> dict:
    """One stored chunk result: the segments plus the chunk's place in the audio."""
    return {'index': chunk_index, 'start': chunk_start, 'end': chunk_end, 'segments': segments}


def is_indexed_chunk_result(item) -> bool:
    """True for a stored chunk result that carries a usable chunk index."""
    if not isinstance(item, dict):
        return False
    index = item.get('index')
    return isinstance(index, int) and not isinstance(index, bool) and index >= 0


def ordered_chunk_segments(chunk_results: list) -> list:
    """Segment lists of the stored chunk results, in the order they are merged.

    Results are stored with chunk_result_entry() and merged by chunk index,
    so a chunk recovered by a later retry (stored last) is merged at its
    place; of two entries with the same index the later one wins.

    Results stored before the entry format existed are bare segment lists in
    processing order. They carry no chunk index, so any list that contains
    one is merged in its stored order (the behaviour before entries existed).
    The single-chunk retry is not offered for such transcriptions
    (Transcription.supports_chunk_retry), so the two formats do not mix.
    """
    results = list(chunk_results or [])
    if not results or not all(is_indexed_chunk_result(item) for item in results):
        return [(item.get('segments') or []) if isinstance(item, dict) else (item or []) for item in results]

    latest = {}
    for item in results:
        latest[item['index']] = item
    return [latest[index].get('segments') or [] for index in sorted(latest)]


def extract_audio_range(audio_path: str, start: float, end: float, output_path: str) -> str:
    """Cut one range of the audio into a 16 kHz mono WAV (same format as split_audio chunks)."""
    cmd = [
        "ffmpeg", "-i", audio_path,
        "-ss", str(start),
        "-t", str(end - start),
        "-ar", "16000", "-ac", "1",
        "-c:a", "pcm_s16le",
        output_path, "-y"
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return output_path


def merge_chunk_results(chunk_results: list, overlap_seconds: int) -> tuple:
    """
    Merge chunk results, de-duplicating overlapping segments.

    Consecutive chunks share `overlap_seconds` of audio, so the same sentence
    can appear at the end of one chunk and at the start of the next. A
    sentence that starts inside the overlap and continues past it is complete
    only in the later chunk; that copy is kept and the cut-off copy from the
    earlier chunk is removed. Text is never dropped just because it starts
    inside the overlap.

    Args:
        chunk_results: Stored chunk results (chunk_result_entry dicts, or
            bare segment lists from older data)
        overlap_seconds: Overlap duration used when splitting

    Returns:
        Tuple of (full_text, merged_segments)
    """
    if not chunk_results:
        return "", []

    tolerance = 0.5  # seconds
    all_segments = []

    for chunk_segments in ordered_chunk_segments(chunk_results):
        if not chunk_segments:
            continue
        if not all_segments:
            all_segments.extend(chunk_segments)
            continue

        prev_end = all_segments[-1]['end']

        # Segments that end inside the previous chunk are already covered.
        fresh = [seg for seg in chunk_segments if seg['end'] > prev_end + tolerance]
        if not fresh:
            continue

        # Remove the cut-off copies of the first new segment.
        first_start = fresh[0]['start']
        while all_segments and all_segments[-1]['start'] >= first_start - tolerance:
            all_segments.pop()

        all_segments.extend(fresh)

    # Sort by start time
    all_segments.sort(key=lambda x: x['start'])

    # Build full text
    full_text = " ".join(seg['text'] for seg in all_segments)

    return full_text, all_segments


def check_celery_worker_available(queue: str, timeout: float = 1.0) -> bool:
    """
    Check if at least one Celery worker is listening on the given queue.

    Uses app.control.inspect with a short timeout — returns False if no workers
    respond or if inspection fails for any reason.
    """
    try:
        from inkscriptio.celery import app as celery_app
        inspector = celery_app.control.inspect(timeout=timeout)
        active_queues = inspector.active_queues()
        if not active_queues:
            return False
        for worker_queues in active_queues.values():
            if any(q['name'] == queue for q in worker_queues):
                return True
        return False
    except Exception:
        return False


def normalize_tag_name(name):
    """Normalize one tag name: no NUL characters, stripped, lowercased, max 50 chars."""
    return (name or '').replace('\x00', '').strip().lower()[:50]


MAX_FLAG_SECONDS = 7 * 24 * 3600  # far longer than any recording


def flag_segments(segments, times):
    """Flag, in place, the sentence spoken at each recording time (seconds).

    In a gap between sentences the closest one is flagged. The times come from the
    browser: anything that is not a plausible number is ignored.
    """
    if not segments or not isinstance(times, list):
        return

    def distance(segment, moment):
        start = segment.get('start') or 0
        end = max(segment.get('end') or start, start)
        return max(start - moment, moment - end, 0)

    for moment in times:
        if isinstance(moment, bool) or not isinstance(moment, (int, float)) or not 0 <= moment <= MAX_FLAG_SECONDS:
            continue
        min(segments, key=lambda segment: distance(segment, moment))['flagged'] = True


def attach_tags_from_string(transcription, owner, raw):
    """Attach comma separated tags (lowercased, max 50 chars) to a transcription, creating them per owner.

    Returns the tags this call created (a caller that rolls back can remove them).
    """
    from .models import Tag
    names = []
    for name in (raw or '')[:500].split(','):
        name = normalize_tag_name(name)
        if name and name not in names:
            names.append(name)
    created_tags = []
    for name in names[:20]:
        tag, created = Tag.objects.get_or_create(name=name, owner=owner)
        transcription.tags.add(tag)
        if created:
            created_tags.append(tag)
    return created_tags


_ULTRA_CHECK_CACHE = {}


def parakeet_ultra_path():
    """Where scripts/download_parakeet_ultra_models.py puts the built checkpoint."""
    parakeet_dir = getattr(settings, 'PARAKEET_MODELS_DIR', None)
    if not parakeet_dir:
        return None
    return os.path.join(parakeet_dir, 'parakeet-ultra', 'parakeet-ultra.nemo')


def parakeet_ultra_ready() -> bool:
    """True when the Parakeet Ultra checkpoint exists and is a whole .nemo archive.

    The archive check reads only tar headers and is cached per file identity,
    size and change times, so model lists can call this on every request.
    """
    path = parakeet_ultra_path()
    if not path:
        return False
    try:
        st = os.stat(path)
    except OSError:
        return False
    global _ULTRA_CHECK_CACHE
    key = (path, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    verdict = _ULTRA_CHECK_CACHE.get(key)
    if verdict is None:
        from core.parakeet_convert import is_complete_nemo
        verdict = is_complete_nemo(path)
        _ULTRA_CHECK_CACHE = {key: verdict}  # replaced, never mutated: safe for concurrent readers
    return verdict
