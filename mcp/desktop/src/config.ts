// Extension settings: INK_SERVER, INK_API_KEY and the allowed upload folders.
import { realpathSync } from 'node:fs';
import os from 'node:os';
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

/**
 * A leading ${HOME} or ~ is the home directory: the mcpb reference host passes
 * an array default such as "${HOME}/Downloads" through without substitution.
 * Either counts only as a whole first segment (followed by / or \ or nothing),
 * so "~user" or "${HOME}x" are not expanded. A folder that needs the home
 * directory when it is unknown (empty) is dropped, and so is a folder with any
 * other placeholder left in it (for example the whole "${user_config.upload_dirs}"
 * when nothing was chosen).
 */
function expandFolder(value: string): string | null {
  let folder = value.trim();
  for (const prefix of ['${HOME}', '~']) {
    const next = folder.charAt(prefix.length);
    if (folder.startsWith(prefix) && (next === '' || next === '/' || next === '\\')) {
      const home = os.homedir();
      if (!home) return null;
      folder = home + folder.slice(prefix.length);
      break;
    }
  }
  if (folder.length === 0 || /\$\{[^}]*\}/.test(folder)) return null;
  return folder;
}

function cleanDirs(values: string[]): string[] {
  return values.map(expandFolder).filter((folder): folder is string => folder !== null);
}

export const UPLOADS_DISABLED = 'No upload folder is set or none of them exists: uploads are disabled '
  + 'until folders are chosen in the extension settings.';

/**
 * One fixed sentence (no paths) when no configured upload folder can match a file
 * at start: by the rule of src/paths.ts, a folder counts when it is absolute and
 * its real path resolves.
 */
export function uploadsDisabledWarning(uploadDirs: string[]): string | null {
  const usable = uploadDirs.some((folder) => {
    if (!path.isAbsolute(folder)) return false;
    try {
      realpathSync.native(folder);
      return true;
    } catch {
      return false;
    }
  });
  return usable ? null : UPLOADS_DISABLED;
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
