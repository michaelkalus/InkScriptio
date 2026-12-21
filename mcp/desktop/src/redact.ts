// The one credential filter of the bridge. A hostile or misconfigured server could
// echo the API key back (in a tool result, a tool definition or an error); every
// value that goes to the host or to stderr passes through here first and has each
// occurrence of the exact key replaced.

export const REDACTED = '[redacted]';

// Shorter keys are not filtered: replacing a short string would mangle ordinary text.
// config.ts refuses only an empty key; InkScriptio keys are much longer.
const MIN_SECRET_CHARS = 8;

let secret: string | null = null;

/** The key of this process; set once the configuration is read. */
export function registerSecret(value: string): void {
  secret = value.length >= MIN_SECRET_CHARS ? value : null;
}

/** `text` with every occurrence of the key replaced. */
export function redactText(text: string): string {
  return secret !== null && text.includes(secret) ? text.split(secret).join(REDACTED) : text;
}

/**
 * A copy of a JSON value (tool list, tool result) with the key replaced in every
 * string and every property name, at any depth. Values that are not plain JSON
 * (functions, symbols) do not occur in MCP messages and are dropped.
 */
export function redact<T>(value: T): T {
  if (secret === null) return value;
  return walk(value) as T;
}

function walk(value: unknown): unknown {
  if (typeof value === 'string') return redactText(value);
  if (Array.isArray(value)) return value.map(walk);
  if (value && typeof value === 'object') {
    const copy: Record<string, unknown> = {};
    for (const [name, item] of Object.entries(value)) {
      Object.defineProperty(copy, redactText(name), { value: walk(item), enumerable: true, writable: true, configurable: true });
    }
    return copy;
  }
  if (typeof value === 'function' || typeof value === 'symbol') return undefined;
  return value;
}

/** One diagnostic line on stderr, never stdout. */
export function log(sentence: string): void {
  process.stderr.write(`inkscriptio-desktop: ${redactText(sentence)}\n`);
}
