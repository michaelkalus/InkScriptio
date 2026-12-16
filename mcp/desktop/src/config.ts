// Extension settings: INK_SERVER, INK_API_KEY and the allowed upload folders.
import path from 'node:path';

export interface Config {
  serverUrl: string;
  apiKey: string;
  uploadDirs: string[];
}

export class ConfigError extends Error {
  override name = 'ConfigError';
}

const SUFFIXES = ['/mcp', '/api/v1'];

function normalizeAddress(raw: string | undefined): string {
  const value = (raw ?? '').trim();
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    throw new ConfigError('INK_SERVER (InkScriptio address) must be an http:// or https:// address, '
      + 'for example https://inkscriptio.example.');
  }
  if ((url.protocol !== 'http:' && url.protocol !== 'https:') || !url.hostname) {
    throw new ConfigError('INK_SERVER (InkScriptio address) must be an http:// or https:// address, '
      + 'for example https://inkscriptio.example.');
  }
  let pathname = url.pathname.replace(/\/+$/, '');
  for (const suffix of SUFFIXES) {
    if (pathname.endsWith(suffix)) {
      pathname = pathname.slice(0, -suffix.length).replace(/\/+$/, '');
    }
  }
  // Query, fragment and credentials are dropped: the address is the site root.
  return `${url.origin}${pathname}`;
}

function isLoopback(hostname: string): boolean {
  return hostname === 'localhost' || hostname === '[::1]' || /^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(hostname);
}

/**
 * One fixed sentence for plain http to a host other than loopback. A LAN install
 * without TLS is supported, so this is a warning and never a refusal.
 */
export function insecureWarning(serverUrl: string): string | null {
  const url = new URL(serverUrl);
  if (url.protocol !== 'http:' || isLoopback(url.hostname)) return null;
  return `The address ${url.origin} uses plain http: the API key is sent unencrypted. Use https where possible.`;
}

function isPlaceholder(value: string): boolean {
  // mcpb leaves ${user_config.x} in place when the user chose nothing.
  return /^\$\{[^}]*\}$/.test(value);
}

function cleanDirs(values: string[]): string[] {
  return values.map((value) => value.trim()).filter((value) => value.length > 0 && !isPlaceholder(value));
}

/**
 * Upload folders come from the command line arguments first: mcpb expands a
 * `multiple: true` directory setting into one argument per folder only in
 * `args`, never in `env`. INK_UPLOAD_DIRS (separated by the platform path
 * delimiter, ':' or ';') is for running the server by hand.
 */
export function loadConfig(env: Record<string, string | undefined>, argv: string[] = []): Config {
  const serverUrl = normalizeAddress(env.INK_SERVER);
  const apiKey = (env.INK_API_KEY ?? '').trim();
  if (!apiKey) {
    throw new ConfigError('INK_API_KEY (API key) is not set. Create a key in InkScriptio '
      + '(Settings, API keys) and enter it in the extension settings.');
  }
  let uploadDirs = cleanDirs(argv);
  if (uploadDirs.length === 0) {
    uploadDirs = cleanDirs((env.INK_UPLOAD_DIRS ?? '').split(path.delimiter));
  }
  return { serverUrl, apiKey, uploadDirs };
}
