// The server's own MCP tools at <server>/mcp, reached with the official client
// over Streamable HTTP. The SDK negotiates the protocol revision.
import { AsyncLocalStorage } from 'node:async_hooks';

import {
  Client,
  ProtocolError,
  ProtocolErrorCode,
  StreamableHTTPClientTransport,
  type CallToolResult,
  type FetchLike,
  type Tool,
} from '@modelcontextprotocol/client';

import type { Config } from './config.ts';
import { answerTooLarge, explain, protocolFailure, RATE_LIMITED, unexpected, unreachable } from './errors.ts';

export type ToolDef = Tool;
export type ToolResult = CallToolResult;

export const CLIENT_INFO = { name: 'inkscriptio-desktop', version: process.env.INK_DESKTOP_VERSION ?? '0.0.0-dev' };

// Handshake and listing are quick on a working server; tool calls keep the SDK default.
const LIST_TIMEOUT_MS = 15000;

/**
 * A remote failure; the message is a sentence for the user, free of response bodies.
 * `status`, `code` (the server's fixed `error` value) and `network` are kept for
 * decisions only and never shown.
 */
export class RemoteError extends Error {
  override name = 'RemoteError';
  readonly status: number | undefined;
  readonly code: string | undefined;
  readonly network: boolean;

  constructor(message: string, failure?: Failure) {
    super(message);
    this.status = failure?.status;
    this.network = failure?.network === true;
    const body = failure?.body;
    const code = body && typeof body === 'object' && !Array.isArray(body)
      ? (body as Record<string, unknown>).error
      : undefined;
    this.code = typeof code === 'string' ? code : undefined;
  }
}

interface Failure {
  network?: boolean;
  /** An answer was longer than the extension reads. */
  oversize?: boolean;
  status?: number;
  body?: unknown;
  retryAfter?: string;
}

// The HTTP failure seen during one operation, so concurrent calls do not mix them up.
const operation = new AsyncLocalStorage<{ failure?: Failure }>();

// Decoded bytes of one answer the SDK may read: a success (a tool result or the
// tool list) and an error answer. A longer answer is cut off and fails the call.
const MAX_ANSWER_BYTES = 4 * 1024 * 1024;
const MAX_ERROR_BODY_BYTES = 64 * 1024;
// Statuses whose Response must not carry a body.
const NULL_BODY = new Set([101, 103, 204, 205, 304]);

/**
 * The body as a stream that ends in an error once more than `limit` bytes came;
 * the rest of the underlying body is cancelled, so nothing more is received.
 */
function capped(body: ReadableStream<Uint8Array>, limit: number, onCut: () => void): ReadableStream<Uint8Array> {
  const reader = body.getReader();
  let length = 0;
  return new ReadableStream<Uint8Array>({
    async pull(controller) {
      let chunk: Awaited<ReturnType<typeof reader.read>>;
      try {
        chunk = await reader.read();
      } catch (error) {
        controller.error(error);
        return;
      }
      if (chunk.done) {
        controller.close();
        return;
      }
      length += chunk.value.byteLength;
      if (length > limit) {
        onCut();
        reader.cancel().catch(() => undefined);
        controller.error(new Error('answer too large'));
        return;
      }
      controller.enqueue(chunk.value);
    },
    cancel(reason) {
      return reader.cancel(reason);
    },
  }, { highWaterMark: 0 });
}

/** At most `limit` bytes of the body, or null when it is longer (then cancelled) or broken. */
async function readCapped(body: ReadableStream<Uint8Array> | null, limit: number): Promise<{ bytes: Uint8Array; cut: boolean }> {
  if (!body) return { bytes: new Uint8Array(), cut: false };
  const chunks: Uint8Array[] = [];
  let cut = false;
  const reader = capped(body, limit, () => { cut = true; }).getReader();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      chunks.push(value);
    }
  } catch {
    // cut off, aborted or interrupted: what arrived is not used when cut
  }
  return { bytes: cut ? new Uint8Array() : Buffer.concat(chunks), cut };
}

function parseJson(bytes: Uint8Array): unknown {
  try {
    return JSON.parse(Buffer.from(bytes).toString('utf8'));
  } catch {
    return null;
  }
}

const recordingFetch: FetchLike = async (url, init) => {
  const slot = operation.getStore();
  let response: Response;
  try {
    response = await fetch(url, init);
  } catch (error) {
    // A network error never hides an HTTP answer seen earlier in the same operation, and a
    // request the SDK aborted itself (a timeout) is not a network failure.
    if (slot && !slot.failure && !init?.signal?.aborted) slot.failure = { network: true };
    throw error;
  }
  const meta = { status: response.status, statusText: response.statusText, headers: response.headers };
  if (!response.ok) {
    // Only the start of an error answer is read; a longer body is not parsed at all.
    const { bytes, cut } = await readCapped(response.body, MAX_ERROR_BODY_BYTES);
    if (slot) {
      slot.failure = cut
        ? { oversize: true, status: response.status }
        : { status: response.status, body: parseJson(bytes), retryAfter: response.headers.get('retry-after') ?? undefined };
    }
    return new Response(NULL_BODY.has(response.status) ? null : bytes, meta);
  }
  if (!response.body || NULL_BODY.has(response.status)) return response;
  // The SDK reads the answer as a whole: it gets a body that ends at the cap.
  return new Response(capped(response.body, MAX_ANSWER_BYTES, () => {
    if (slot) slot.failure = { oversize: true };
  }), meta);
};

export function errorResult(text: string): ToolResult {
  return { content: [{ type: 'text', text }], isError: true };
}

/** One client of the server's /mcp and the operations that still use it. */
interface Connection {
  client: Client;
  ready: Promise<Client>;
  uses: number;
  retired: boolean;
  /** Aborts every request of this client, also the version probe of a connect. */
  abort: AbortController;
}

export class RemoteTools {
  readonly config: Config;
  #current: Connection | null = null;
  // Every client not closed yet: the current one, one still connecting, and retired
  // ones that operations in flight still use. All of them are closed by close().
  readonly #connections = new Set<Connection>();
  #closed = false;
  readonly #listTimeoutMs: number;

  constructor(config: Config, options: { listTimeoutMs?: number } = {}) {
    this.config = config;
    this.#listTimeoutMs = options.listTimeoutMs ?? LIST_TIMEOUT_MS;
  }

  #connect(): Connection {
    if (this.#closed) throw new RemoteError(unexpected(this.config.serverUrl));
    if (!this.#current) {
      const client = new Client(CLIENT_INFO, {
        logger: {}, // SDK diagnostics may quote response bodies; nothing is logged.
        versionNegotiation: { mode: 'auto' },
      });
      const apiKey = this.config.apiKey;
      const abort = new AbortController();
      const transport = new StreamableHTTPClientTransport(new URL(`${this.config.serverUrl}/mcp`), {
        authProvider: { token: async () => apiKey },
        fetch: (url, init) => recordingFetch(url, {
          ...init,
          signal: init?.signal ? AbortSignal.any([init.signal, abort.signal]) : abort.signal,
        }),
      });
      // The handshake runs in its own operation: calls that wait for it share its failure.
      const ready = operation.run({}, async () => {
        try {
          await client.connect(transport, { timeout: this.#listTimeoutMs });
          return client;
        } catch {
          const failure = operation.getStore()?.failure;
          throw new RemoteError(this.#sentence(failure), failure);
        }
      });
      const connection: Connection = { client, ready, uses: 0, retired: false, abort };
      // A failed connect is retried by the next operation.
      ready.catch(() => this.#retire(connection));
      this.#connections.add(connection);
      this.#current = connection;
    }
    return this.#current;
  }

  /**
   * The connection is not used for new operations any more. It is closed once no
   * operation uses it: other requests may still be in flight on it.
   */
  #retire(connection: Connection): void {
    if (this.#current === connection) this.#current = null;
    connection.retired = true;
    this.#closeIfIdle(connection);
  }

  #closeIfIdle(connection: Connection): void {
    if (!connection.retired || connection.uses > 0 || !this.#connections.has(connection)) return;
    this.#connections.delete(connection);
    connection.abort.abort();
    connection.client.close().catch(() => undefined);
  }

  #sentence(failure: Failure | undefined): string {
    if (failure?.oversize) return answerTooLarge(this.config.serverUrl);
    if (failure?.network) return unreachable(this.config.serverUrl);
    if (failure?.status) return explain(failure.status, failure.body, failure.retryAfter);
    return unexpected(this.config.serverUrl);
  }

  async #run<T>(action: (client: Client) => Promise<T>, signal?: AbortSignal): Promise<T> {
    return operation.run({}, async () => {
      let connection: Connection | null = null;
      try {
        connection = this.#connect();
        connection.uses += 1;
        return await action(await connection.ready);
      } catch (error) {
        const failure = operation.getStore()?.failure;
        if (failure?.oversize) {
          if (connection) this.#retire(connection);
          throw new RemoteError(this.#sentence(failure), failure);
        }
        // A JSON-RPC error of the server keeps its code; its text is never passed on.
        if (error instanceof ProtocolError) {
          const code = Number.isSafeInteger(error.code) ? error.code : ProtocolErrorCode.InternalError;
          throw new ProtocolError(code, protocolFailure(code));
        }
        // The server is stateless: an HTTP status such as 429, 403 or 413 says nothing about
        // the connection. A network failure, a refused key or an unexpected answer start
        // afresh; a call the client cancelled leaves the connection alone.
        if (connection && !signal?.aborted && (!failure?.status || failure.status === 401)) this.#retire(connection);
        if (error instanceof RemoteError) throw error;
        throw new RemoteError(this.#sentence(failure), failure);
      } finally {
        if (connection) {
          connection.uses -= 1;
          this.#closeIfIdle(connection);
        }
      }
    });
  }

  /** The server's tool list, unchanged. Throws RemoteError. */
  async list(): Promise<ToolDef[]> {
    return this.#run(async (client) => (await client.listTools(undefined, { timeout: this.#listTimeoutMs })).tools);
  }

  /**
   * Forwards one call as it is. Throws RemoteError when the server could not answer.
   * `signal` ends the call when the client cancels it or the extension stops.
   */
  async forward(name: string, args: Record<string, unknown>, signal?: AbortSignal): Promise<ToolResult> {
    return this.#run((client) => client.callTool({ name, arguments: args }, signal ? { signal } : undefined), signal);
  }

  /** Forwards one call; a remote failure becomes an isError result with a sentence. */
  async call(name: string, args: Record<string, unknown>, signal?: AbortSignal): Promise<ToolResult> {
    try {
      return await this.forward(name, args, signal);
    } catch (error) {
      if (error instanceof RemoteError) return errorResult(error.message);
      throw error;
    }
  }

  /**
   * Closes every client, also one still connecting and retired ones with requests in
   * flight: their requests are aborted. No new client is made afterwards.
   */
  async close(): Promise<void> {
    this.#closed = true;
    this.#current = null;
    const connections = [...this.#connections];
    this.#connections.clear();
    await Promise.all(connections.map((connection) => {
      connection.abort.abort();
      return connection.client.close().catch(() => undefined);
    }));
  }
}

/** Why whoami gave no usable answer, when it did not refuse outright. */
export type AccountProblem = 'rate_limited' | 'unreachable' | 'unexpected';

export interface Account {
  /**
   * Set when the server refused whoami in a way that stops every local tool: a key
   * it does not accept (401), or an administrator who switched the API or MCP off
   * (403). The fixed sentence of errors.ts explain().
   */
  refusal: string | null;
  /**
   * Set when whoami failed in any other way (network, 429, 5xx, a non-JSON answer,
   * an unexpected shape). The account state is then unknown: what needs it fails closed.
   */
  problem: AccountProblem | null;
  scopes: string[] | null;
  readBlocked: string | null;
  uploadMaxMb: number | null;
  methods: { local: string[]; cloud: string[] } | null;
}

/** The sentence for an account problem. */
export function accountProblem(problem: AccountProblem, serverUrl: string): string {
  if (problem === 'rate_limited') return RATE_LIMITED;
  if (problem === 'unreachable') return unreachable(serverUrl);
  return unexpected(serverUrl);
}

function record(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function strings(value: unknown): string[] | null {
  return Array.isArray(value) && value.every((item) => typeof item === 'string') ? value : null;
}

const SWITCHED_OFF = new Set(['mcp disabled', 'api disabled']);
// The text of the server's per-tool rate limit (core/mcp/protocol.py).
const TOOL_RATE_LIMIT = /^Rate limit reached\./;

function stopsEverything(error: RemoteError): boolean {
  return error.status === 401 || (error.status === 403 && error.code !== undefined && SWITCHED_OFF.has(error.code));
}

function firstText(result: ToolResult): string {
  const first = result.content?.[0];
  return first && first.type === 'text' && typeof first.text === 'string' ? first.text : '';
}

/**
 * What the server's whoami says about the key. `refusal` is set when the server
 * refused the key or the organization switched MCP or the API off; `problem` when
 * whoami failed otherwise or answered without the key's scopes. Only an answer with
 * neither is a successful whoami; the other fields are null when the server left
 * them out or sent them in another shape.
 */
export async function fetchAccount(remote: Pick<RemoteTools, 'forward'>, signal?: AbortSignal): Promise<Account> {
  const account: Account = {
    refusal: null, problem: null, scopes: null, readBlocked: null, uploadMaxMb: null, methods: null,
  };
  let result: ToolResult;
  try {
    result = await remote.forward('whoami', {}, signal);
  } catch (error) {
    if (error instanceof RemoteError && stopsEverything(error)) {
      account.refusal = error.message;
    } else if (error instanceof RemoteError && error.status === 429) {
      account.problem = 'rate_limited';
    } else {
      account.problem = error instanceof RemoteError && error.network ? 'unreachable' : 'unexpected';
    }
    return account;
  }
  if (result.isError) {
    account.problem = TOOL_RATE_LIMIT.test(firstText(result)) ? 'rate_limited' : 'unexpected';
    return account;
  }
  const data = record(result.structuredContent);
  const scopes = strings(record(data?.key)?.scopes);
  if (!data || !scopes) {
    account.problem = 'unexpected';
    return account;
  }
  account.scopes = scopes;
  account.readBlocked = typeof data.read_blocked === 'string' ? data.read_blocked : null;
  const maxMb = data.upload_max_mb;
  account.uploadMaxMb = typeof maxMb === 'number' && Number.isFinite(maxMb) && maxMb > 0 ? maxMb : null;
  const methods = record(data.methods);
  const local = strings(methods?.local);
  const cloud = strings(methods?.cloud);
  account.methods = local && cloud ? { local, cloud } : null;
  return account;
}
