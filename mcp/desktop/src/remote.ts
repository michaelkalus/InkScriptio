// The server's own MCP tools at <server>/mcp, reached with the official client
// over Streamable HTTP. The SDK negotiates the protocol revision.
import { AsyncLocalStorage } from 'node:async_hooks';

import {
  Client,
  ProtocolError,
  StreamableHTTPClientTransport,
  type CallToolResult,
  type FetchLike,
  type Tool,
} from '@modelcontextprotocol/client';

import type { Config } from './config.ts';
import { explain, unexpected, unreachable } from './errors.ts';

export type ToolDef = Tool;
export type ToolResult = CallToolResult;

export const CLIENT_INFO = { name: 'inkscriptio-desktop', version: '0.1.0' };

/** A remote failure; the message is a sentence for the user, free of response bodies. */
export class RemoteError extends Error {
  override name = 'RemoteError';
}

interface Failure {
  network?: boolean;
  status?: number;
  body?: unknown;
  retryAfter?: string;
}

// The HTTP failure seen during one operation, so concurrent calls do not mix them up.
const operation = new AsyncLocalStorage<{ failure?: Failure }>();

async function readBody(response: Response): Promise<unknown> {
  try {
    return await response.clone().json();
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
    if (slot && !slot.failure) slot.failure = { network: true };
    throw error;
  }
  if (!response.ok && slot) {
    slot.failure = {
      status: response.status,
      body: await readBody(response),
      retryAfter: response.headers.get('retry-after') ?? undefined,
    };
  }
  return response;
};

export function errorResult(text: string): ToolResult {
  return { content: [{ type: 'text', text }], isError: true };
}

export class RemoteTools {
  readonly config: Config;
  #client: Promise<Client> | null = null;

  constructor(config: Config) {
    this.config = config;
  }

  #connect(): Promise<Client> {
    if (!this.#client) {
      const client = new Client(CLIENT_INFO, {
        logger: {}, // SDK diagnostics may quote response bodies; nothing is logged.
        versionNegotiation: { mode: 'auto' },
      });
      const apiKey = this.config.apiKey;
      const transport = new StreamableHTTPClientTransport(new URL(`${this.config.serverUrl}/mcp`), {
        authProvider: { token: async () => apiKey },
        fetch: recordingFetch,
      });
      // The handshake runs in its own operation: calls that wait for it share its failure.
      const connecting = operation.run({}, async () => {
        try {
          await client.connect(transport);
          return client;
        } catch {
          throw new RemoteError(this.#sentence(operation.getStore()?.failure));
        }
      });
      connecting.catch(() => {
        // A failed connect is retried by the next operation.
        if (this.#client === connecting) this.#client = null;
      });
      this.#client = connecting;
    }
    return this.#client;
  }

  async #reset(): Promise<void> {
    const pending = this.#client;
    this.#client = null;
    if (pending) {
      try {
        await (await pending).close();
      } catch {
        // already closed or never connected
      }
    }
  }

  #sentence(failure: Failure | undefined): string {
    if (failure?.network) return unreachable(this.config.serverUrl);
    if (failure?.status) return explain(failure.status, failure.body, failure.retryAfter);
    return unexpected(this.config.serverUrl);
  }

  async #run<T>(action: (client: Client) => Promise<T>): Promise<T> {
    return operation.run({}, async () => {
      try {
        return await action(await this.#connect());
      } catch (error) {
        // A JSON-RPC error of the server (for example an unknown tool) is passed on as it is.
        if (error instanceof ProtocolError) throw error;
        const failure = operation.getStore()?.failure;
        await this.#reset();
        if (error instanceof RemoteError) throw error;
        throw new RemoteError(this.#sentence(failure));
      }
    });
  }

  /** The server's tool list, unchanged. Throws RemoteError. */
  async list(): Promise<ToolDef[]> {
    return this.#run(async (client) => (await client.listTools()).tools);
  }

  /** Forwards one call; a remote failure becomes an isError result with a sentence. */
  async call(name: string, args: Record<string, unknown>): Promise<ToolResult> {
    try {
      return await this.#run((client) => client.callTool({ name, arguments: args }));
    } catch (error) {
      if (error instanceof RemoteError) return errorResult(error.message);
      throw error;
    }
  }

  async close(): Promise<void> {
    await this.#reset();
  }
}

export interface Account {
  scopes: string[] | null;
  readBlocked: string | null;
  uploadMaxMb: number | null;
  methods: { local: string[]; cloud: string[] } | null;
}

function record(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function strings(value: unknown): string[] | null {
  return Array.isArray(value) && value.every((item) => typeof item === 'string') ? value : null;
}

/**
 * What the server's whoami says about the key. Every field that is missing or
 * malformed is null, and null always means "unknown, do not block on it".
 */
export async function fetchAccount(remote: Pick<RemoteTools, 'call'>): Promise<Account> {
  const account: Account = { scopes: null, readBlocked: null, uploadMaxMb: null, methods: null };
  let result: ToolResult;
  try {
    result = await remote.call('whoami', {});
  } catch {
    return account;
  }
  const data = result.isError ? null : record(result.structuredContent);
  if (!data) return account;
  account.scopes = strings(record(data.key)?.scopes);
  account.readBlocked = typeof data.read_blocked === 'string' ? data.read_blocked : null;
  const maxMb = data.upload_max_mb;
  account.uploadMaxMb = typeof maxMb === 'number' && Number.isFinite(maxMb) && maxMb > 0 ? maxMb : null;
  const methods = record(data.methods);
  const local = strings(methods?.local);
  const cloud = strings(methods?.cloud);
  account.methods = local && cloud ? { local, cloud } : null;
  return account;
}
