"""
SharePoint/OneDrive integration using Microsoft Graph API.

Security model:
- Uses Shares API to resolve sharing links
- "Anyone" links: No authentication required
- "Organization" links: Requires delegated user authentication
- NO application-level file access (Files.Read.All) - by design
"""
import base64
import logging
import re
import time
from typing import Optional
from urllib.parse import urlparse, parse_qs

import requests
from .net_guard import guarded_session
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

# SharePoint/OneDrive hosts (matched against the URL host, never the whole URL)
SHAREPOINT_HOST_SUFFIXES = ('sharepoint.com', 'onedrive.live.com', '1drv.ms')


def is_sharepoint_url(url: str) -> bool:
    """Check if URL is a SharePoint or OneDrive sharing link."""
    try:
        host = (urlparse(url).hostname or '').lower()
    except ValueError:
        return False
    return any(host == suffix or host.endswith('.' + suffix) for suffix in SHAREPOINT_HOST_SUFFIXES)


def encode_sharing_url(sharing_url: str) -> str:
    """
    Encode a sharing URL for use with Microsoft Graph Shares API.

    The encoding is: "u!" + base64url(sharing_url) without padding
    """
    encoded = base64.urlsafe_b64encode(sharing_url.encode()).decode()
    return "u!" + encoded.rstrip("=")


def get_graph_headers(access_token: Optional[str] = None) -> dict:
    """Get headers for Microsoft Graph API requests."""
    headers = {
        "Accept": "application/json",
    }
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    return headers


def try_direct_sharepoint_download(sharing_url: str, max_size_mb: int = 500) -> dict:
    """
    Try to download from SharePoint sharing link directly without authentication.
    Works for "Anyone" (anonymous) sharing links.

    This method:
    1. Requests the sharing page
    2. Extracts the downloadUrl from the HTML/JavaScript
    3. Downloads the file directly

    Args:
        sharing_url: The sharing URL
        max_size_mb: Maximum file size in MB

    Returns:
        dict with success, content, filename, mime_type, file_size, or error
    """
    try:
        session = guarded_session()
        session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })

        # Request the sharing page
        response = session.get(sharing_url, allow_redirects=True, timeout=30)

        if not response.ok:
            return {
                "success": False,
                "needs_auth": response.status_code in [401, 403],
                "error": f"Failed to access sharing link: HTTP {response.status_code}",
            }

        # Check if this is HTML (sharing page) or direct file
        content_type = response.headers.get("Content-Type", "")
        if "text/html" not in content_type.lower():
            # Direct file download (unlikely but handle it)
            return {
                "success": True,
                "content": response.content,
                "filename": "downloaded_file",
                "mime_type": content_type.split(";")[0].strip(),
                "file_size": len(response.content),
                "needs_auth": False,
            }

        # Extract downloadUrl from HTML
        # SharePoint embeds it in JavaScript/JSON data
        download_url_match = re.search(r'"downloadUrl":"([^"]+)"', response.text)

        if not download_url_match:
            # No download URL found - might need authentication
            # Check for sign-in indicators
            if "sign in" in response.text.lower() or "login" in response.text.lower():
                return {
                    "success": False,
                    "needs_auth": True,
                    "error": "This link requires authentication.",
                }
            return {
                "success": False,
                "needs_auth": False,
                "error": "Could not find download URL in SharePoint response.",
            }

        # Decode the URL (handle unicode escapes)
        download_url = download_url_match.group(1)
        download_url = download_url.replace("\\u0026", "&")
        download_url = download_url.replace("\\/", "/")

        # Extract filename from the page if possible
        filename_match = re.search(r'"name":"([^"]+)"', response.text)
        filename = filename_match.group(1) if filename_match else "downloaded_file"

        # Download the file with retry on transient connection errors
        max_bytes = max_size_mb * 1024 * 1024
        max_retries = 3
        last_error = None

        for attempt in range(max_retries):
            if attempt > 0:
                time.sleep(2 ** attempt)  # 2s, 4s backoff
                logger.info(f"Retrying SharePoint download (attempt {attempt + 1}/{max_retries})")

            try:
                dl_response = session.get(download_url, stream=True, timeout=120)

                if not dl_response.ok:
                    return {
                        "success": False,
                        "needs_auth": dl_response.status_code in [401, 403],
                        "error": f"Download failed: HTTP {dl_response.status_code}",
                    }

                # Get actual filename from Content-Disposition if available
                cd = dl_response.headers.get("Content-Disposition", "")
                cd_filename_match = re.search(r'filename[*]?=["\']?(?:utf-8\'\')?([^"\';]+)', cd)
                if cd_filename_match:
                    from urllib.parse import unquote
                    filename = unquote(cd_filename_match.group(1))

                # Read content with size limit
                content = b""
                for chunk in dl_response.iter_content(chunk_size=8192):
                    content += chunk
                    if len(content) > max_bytes:
                        return {
                            "success": False,
                            "needs_auth": False,
                            "error": f"File exceeds maximum size of {max_size_mb} MB",
                        }

                mime_type = dl_response.headers.get("Content-Type", "application/octet-stream")
                if ";" in mime_type:
                    mime_type = mime_type.split(";")[0].strip()

                return {
                    "success": True,
                    "content": content,
                    "filename": filename,
                    "mime_type": mime_type,
                    "file_size": len(content),
                    "needs_auth": False,
                }

            except (requests.exceptions.ChunkedEncodingError, requests.exceptions.ConnectionError) as e:
                last_error = e
                logger.warning(f"SharePoint download interrupted (attempt {attempt + 1}/{max_retries}): {e}")
                continue

        logger.error(f"SharePoint download failed after {max_retries} attempts: {last_error}")
        return {
            "success": False,
            "needs_auth": False,
            "error": f"Download failed after {max_retries} attempts: connection repeatedly interrupted",
        }

    except requests.exceptions.Timeout:
        return {
            "success": False,
            "needs_auth": False,
            "error": "Connection timed out.",
        }
    except requests.exceptions.RequestException as e:
        logger.warning(f"Error in direct SharePoint download: {e}")
        return {
            "success": False,
            "needs_auth": False,
            "error": f"Connection error: {str(e)}",
        }


def resolve_sharing_link(sharing_url: str, access_token: Optional[str] = None) -> dict:
    """
    Resolve a SharePoint/OneDrive sharing link using Microsoft Graph Shares API.

    Args:
        sharing_url: The sharing URL to resolve
        access_token: Optional OAuth2 access token for "organization" links

    Returns:
        dict with:
        - success: bool
        - download_url: str (direct download URL if successful)
        - filename: str
        - file_size: int
        - error: str (if failed)
        - needs_auth: bool (True if org link requires authentication)
    """
    encoded = encode_sharing_url(sharing_url)
    graph_url = f"https://graph.microsoft.com/v1.0/shares/{encoded}/driveItem"

    headers = get_graph_headers(access_token)

    try:
        response = requests.get(graph_url, headers=headers, timeout=30)

        if response.status_code == 401:
            # Unauthorized - likely an "organization" link that needs auth
            return {
                "success": False,
                "needs_auth": True,
                "error": "This link requires authentication. Please sign in with your Microsoft account.",
            }

        if response.status_code == 403:
            return {
                "success": False,
                "needs_auth": True,
                "error": "Access denied. You may not have permission to access this file.",
            }

        if response.status_code == 404:
            return {
                "success": False,
                "needs_auth": False,
                "error": "File not found. The sharing link may be invalid or expired.",
            }

        if not response.ok:
            logger.error(f"Graph API error: {response.status_code} - {response.text}")
            return {
                "success": False,
                "needs_auth": False,
                "error": f"Microsoft Graph API error: {response.status_code}",
            }

        data = response.json()

        # Get direct download URL (temporary, usually valid for a short time)
        download_url = data.get("@microsoft.graph.downloadUrl")
        if not download_url:
            # Try to get it via content endpoint
            download_url = f"https://graph.microsoft.com/v1.0/shares/{encoded}/driveItem/content"

        return {
            "success": True,
            "download_url": download_url,
            "filename": data.get("name", "downloaded_file"),
            "file_size": data.get("size", 0),
            "mime_type": data.get("file", {}).get("mimeType", "application/octet-stream"),
            "needs_auth": False,
        }

    except requests.exceptions.Timeout:
        return {
            "success": False,
            "needs_auth": False,
            "error": "Connection to Microsoft timed out.",
        }
    except requests.exceptions.RequestException as e:
        logger.exception(f"Error resolving sharing link: {e}")
        return {
            "success": False,
            "needs_auth": False,
            "error": f"Connection error: {str(e)}",
        }


def download_sharepoint_file(
    sharing_url: str,
    access_token: Optional[str] = None,
    max_size_mb: int = 500
) -> dict:
    """
    Download a file from SharePoint/OneDrive sharing link.

    Strategy:
    1. First try direct SharePoint download (works for "Anyone" links without auth)
    2. If that fails and needs auth, try Graph API with provided token
    3. If no token available, return needs_auth=True

    Args:
        sharing_url: The sharing URL
        access_token: Optional OAuth2 access token for "organization" links
        max_size_mb: Maximum file size in MB

    Returns:
        dict with:
        - success: bool
        - content: bytes (if successful)
        - filename: str
        - mime_type: str
        - file_size: int
        - error: str (if failed)
        - needs_auth: bool
    """
    # Step 1: Try direct SharePoint download (works for "Anyone" links)
    logger.info(f"Attempting direct SharePoint download for: {sharing_url[:50]}...")
    direct_result = try_direct_sharepoint_download(sharing_url, max_size_mb)

    if direct_result["success"]:
        logger.info("Direct SharePoint download successful")
        return direct_result

    # Step 2: If direct download failed and we have a token, try Graph API
    if access_token:
        logger.info("Direct download failed, trying Graph API with token...")

        resolve_result = resolve_sharing_link(sharing_url, access_token)

        if not resolve_result["success"]:
            return resolve_result

        # Check file size before downloading
        file_size = resolve_result.get("file_size", 0)
        max_bytes = max_size_mb * 1024 * 1024

        if file_size > max_bytes:
            return {
                "success": False,
                "needs_auth": False,
                "error": f"File too large: {file_size / (1024*1024):.1f} MB (max {max_size_mb} MB)",
            }

        # Download the file content
        download_url = resolve_result["download_url"]
        headers = get_graph_headers(access_token)

        try:
            response = requests.get(download_url, headers=headers, timeout=120, stream=True)

            if not response.ok:
                return {
                    "success": False,
                    "needs_auth": response.status_code in [401, 403],
                    "error": f"Download failed: HTTP {response.status_code}",
                }

            # Read content with size limit
            content = b""
            for chunk in response.iter_content(chunk_size=8192):
                content += chunk
                if len(content) > max_bytes:
                    return {
                        "success": False,
                        "needs_auth": False,
                        "error": f"File exceeds maximum size of {max_size_mb} MB",
                    }

            return {
                "success": True,
                "content": content,
                "filename": resolve_result["filename"],
                "mime_type": resolve_result.get("mime_type", "application/octet-stream"),
                "file_size": len(content),
                "needs_auth": False,
            }

        except requests.exceptions.Timeout:
            return {
                "success": False,
                "needs_auth": False,
                "error": "Download timed out.",
            }
        except requests.exceptions.RequestException as e:
            logger.exception(f"Error downloading file: {e}")
            return {
                "success": False,
                "needs_auth": False,
                "error": f"Download error: {str(e)}",
            }

    # Step 3: Direct download failed and no token - return the direct result
    # (which includes needs_auth status)
    logger.info(f"Direct download failed: {direct_result.get('error')}")
    return direct_result


# =============================================================================
# Azure AD OAuth2 Authentication
# =============================================================================

def get_azure_ad_config() -> dict:
    """Get Azure AD configuration from settings."""
    return {
        "client_id": getattr(settings, "AZURE_AD_CLIENT_ID", None),
        "client_secret": getattr(settings, "AZURE_AD_CLIENT_SECRET", None),
        "tenant_id": getattr(settings, "AZURE_AD_TENANT_ID", "common"),
        "redirect_uri": getattr(settings, "AZURE_AD_REDIRECT_URI", None),
    }


def is_azure_ad_configured() -> bool:
    """Check if Azure AD is properly configured."""
    config = get_azure_ad_config()
    return bool(config["client_id"] and config["client_secret"])


def get_authorization_url(state: str) -> str:
    """
    Get the Azure AD authorization URL for OAuth2 flow.

    Args:
        state: Random state parameter for CSRF protection

    Returns:
        Authorization URL to redirect user to
    """
    config = get_azure_ad_config()

    # Scopes needed for SharePoint file access (delegated, minimal)
    scopes = "Files.Read User.Read offline_access"

    auth_url = (
        f"https://login.microsoftonline.com/{config['tenant_id']}/oauth2/v2.0/authorize"
        f"?client_id={config['client_id']}"
        f"&response_type=code"
        f"&redirect_uri={config['redirect_uri']}"
        f"&scope={scopes}"
        f"&state={state}"
        f"&response_mode=query"
    )

    return auth_url


def exchange_code_for_token(code: str) -> dict:
    """
    Exchange authorization code for access token.

    Args:
        code: Authorization code from OAuth2 callback

    Returns:
        dict with access_token, refresh_token, expires_in, or error
    """
    config = get_azure_ad_config()

    token_url = f"https://login.microsoftonline.com/{config['tenant_id']}/oauth2/v2.0/token"

    data = {
        "client_id": config["client_id"],
        "client_secret": config["client_secret"],
        "code": code,
        "redirect_uri": config["redirect_uri"],
        "grant_type": "authorization_code",
        "scope": "Files.Read User.Read offline_access",
    }

    try:
        response = requests.post(token_url, data=data, timeout=30)

        if response.ok:
            token_data = response.json()
            return {
                "success": True,
                "access_token": token_data["access_token"],
                "refresh_token": token_data.get("refresh_token"),
                "expires_in": token_data.get("expires_in", 3600),
            }
        else:
            error_data = response.json()
            return {
                "success": False,
                "error": error_data.get("error_description", "Token exchange failed"),
            }

    except requests.exceptions.RequestException as e:
        return {
            "success": False,
            "error": f"Token exchange failed: {str(e)}",
        }


def refresh_access_token(refresh_token: str) -> dict:
    """
    Refresh an expired access token.

    Args:
        refresh_token: The refresh token

    Returns:
        dict with new access_token, refresh_token, expires_in, or error
    """
    config = get_azure_ad_config()

    token_url = f"https://login.microsoftonline.com/{config['tenant_id']}/oauth2/v2.0/token"

    data = {
        "client_id": config["client_id"],
        "client_secret": config["client_secret"],
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
        "scope": "Files.Read User.Read offline_access",
    }

    try:
        response = requests.post(token_url, data=data, timeout=30)

        if response.ok:
            token_data = response.json()
            return {
                "success": True,
                "access_token": token_data["access_token"],
                "refresh_token": token_data.get("refresh_token", refresh_token),
                "expires_in": token_data.get("expires_in", 3600),
            }
        else:
            return {
                "success": False,
                "error": "Token refresh failed - user needs to re-authenticate",
            }

    except requests.exceptions.RequestException as e:
        return {
            "success": False,
            "error": f"Token refresh failed: {str(e)}",
        }
