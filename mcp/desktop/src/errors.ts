// Sentences for failed HTTP answers of the server. Only fixed server codes are
// copied into a sentence; any other part of a response body is never shown.

// Values copied into a sentence: API key scopes and the reasons of
// core/transcription_policy.py MethodNotAllowed.REASONS. Anything else is left out.
const SCOPES = new Set(['read', 'upload']);
const REASONS = new Set(['unknown_strategy', 'unknown_model', 'secure_mode', 'model_not_allowed',
  'model_missing', 'language_unsupported', 'none_available']);
const DEFAULT_WAIT_SECONDS = 60;

function field(body: unknown, name: string): string | undefined {
  if (body && typeof body === 'object' && !Array.isArray(body)) {
    const value = (body as Record<string, unknown>)[name];
    if (typeof value === 'string') return value;
  }
  return undefined;
}

function waitSeconds(retryAfter: string | undefined): number {
  const value = (retryAfter ?? '').trim();
  if (/^\d{1,6}$/.test(value)) {
    const seconds = Number(value);
    if (seconds > 0) return seconds;
  }
  return DEFAULT_WAIT_SECONDS;
}

export function explain(status: number, body: unknown, retryAfter?: string): string {
  const error = field(body, 'error');
  switch (status) {
    case 401:
      return 'The API key is not valid. Create a new key in InkScriptio (Settings, API keys) '
        + 'and update the extension settings.';
    case 403:
      if (error === 'api disabled' || error === 'mcp disabled') {
        return 'An administrator has switched this off in InkScriptio (Site Settings, API).';
      }
      if (error === 'insufficient scope') {
        const required = field(body, 'required');
        return required && SCOPES.has(required)
          ? `This API key lacks the "${required}" permission.`
          : 'This API key lacks a permission this needs.';
      }
      break;
    case 409:
      if (error === 'duplicate') {
        return 'This file was already uploaded with another key; open it in InkScriptio.';
      }
      break;
    case 413:
      return 'The file is larger than the server allows.';
    case 429:
    case 503:
      return `The server asks to wait ${waitSeconds(retryAfter)} seconds, then try again.`;
    case 400:
      if (error === 'transcription method not allowed') {
        const detail = field(body, 'detail');
        return detail && REASONS.has(detail)
          ? `This transcription method is not allowed for your account (${detail}).`
          : 'This transcription method is not allowed for your account.';
      }
      if (error === 'no transcription method available') {
        return 'No transcription method is available for your account. Ask an administrator of InkScriptio.';
      }
      break;
    default:
      break;
  }
  return `InkScriptio refused the request (HTTP ${status}).`;
}

function originOf(serverUrl: string): string {
  try {
    return new URL(serverUrl).origin;
  } catch {
    return serverUrl;
  }
}

/** The origin only: a path could hold something the user did not mean to show. */
export function unreachable(serverUrl: string): string {
  return `Cannot reach InkScriptio at ${originOf(serverUrl)}. Check the address and your network.`;
}

export function unexpected(serverUrl: string): string {
  return `InkScriptio at ${originOf(serverUrl)} did not answer as expected. Try again later.`;
}

/** An answer longer than the extension reads; the rest was not taken. */
export function answerTooLarge(serverUrl: string): string {
  return `InkScriptio at ${originOf(serverUrl)} sent an answer that is too large. Try again later.`;
}

/** A JSON-RPC error of the server: only its numeric code is kept, never its text. */
export function protocolFailure(code: number): string {
  return `InkScriptio refused the call (JSON-RPC error ${code}).`;
}

/** whoami was rate limited (HTTP 429 or the server's per-tool limit). */
export const RATE_LIMITED = 'InkScriptio is limiting requests right now. Try again in a minute.';

export const SHUTTING_DOWN = 'The extension is shutting down; nothing was uploaded.';

// Sentences for files refused by the path gate (src/paths.ts). They never name the path.
const REFUSALS: Record<string, string> = {
  not_absolute: 'The path must be the absolute path of the file.',
  not_found: 'The file was not found.',
  not_a_file: 'The path does not name a regular file.',
  outside_allowed: 'Uploads are limited to the folders chosen in the extension settings. '
    + 'Ask the user to move the file into one of them or to add its folder there.',
  not_media: 'The file is not an audio or video file.',
  empty: 'The file is empty.',
  unreadable: 'The file cannot be read. Check its permissions.',
};

export function refused(reason: string): string {
  return REFUSALS[reason] ?? 'The file cannot be uploaded.';
}

export function tooLarge(maxMb: number): string {
  return `The file is larger than the server allows (${maxMb} MB).`;
}

export const FILE_CHANGED = 'The file changed while it was being uploaded. Try again.';
