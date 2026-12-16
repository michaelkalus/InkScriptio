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
