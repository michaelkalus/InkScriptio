// In-process fake of the InkScriptio /mcp endpoint (core/mcp/views.py, protocol.py).
// Stateless JSON responses, Bearer key, legacy initialize and the 2026-07-28 era.
import http from 'node:http';
import type { AddressInfo } from 'node:net';

export const FAKE_KEY = 'ink_test_FAKEKEY_do_not_use';
const MODERN = '2026-07-28';
const LEGACY = ['2025-11-25', '2025-06-18', '2025-03-26'];
const SERVER_INFO = { name: 'inkscriptio', version: '0.0.0-test' };

export const SLOW_MS = 400;

export const FAKE_TOOLS: Array<Record<string, any>> = [
  {
    name: 'whoami',
    description: 'Show who the API key belongs to.',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
    annotations: { readOnlyHint: true },
  },
  {
    name: 'echo',
    title: 'Echo',
    description: 'Echo the arguments back.',
    inputSchema: {
      type: 'object',
      properties: { text: { type: 'string' } },
      required: ['text'],
      additionalProperties: false,
    },
    annotations: { readOnlyHint: true },
    _meta: { 'example.org/hint': { keep: true } },
  },
  {
    name: 'broken',
    description: 'Always reports a tool error with structured content.',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
    annotations: { readOnlyHint: true },
  },
  {
    name: 'slow',
    description: 'Answers after a short delay.',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
    annotations: { readOnlyHint: true },
  },
];

export const FAKE_WHOAMI = {
  user: { username: 'alice', name: 'Alice' },
  key: { name: 'desktop', scopes: ['read', 'upload'] },
  read_blocked: null,
  upload_max_mb: 500,
  methods: { local: ['large-v3'], cloud: [] },
  default_method: { model: 'large-v3', strategy: 'local' },
};

export interface Failure {
  status: number;
  body: unknown;
  headers?: Record<string, string>;
}

export interface Recorded {
  method: string | undefined;
  authorization: string | undefined;
  protocolVersion: string | undefined;
}

export interface Fake {
  url: string;
  requests: Recorded[];
  fail: Failure | null;
  /** HTTP failure for calls of one tool only. */
  failTool: { name: string; failure: Failure } | null;
  /** tools/list never answers. */
  hangList: boolean;
  tools: Array<Record<string, any>>;
  close(): Promise<void>;
}

function toolResult(name: string, args: Record<string, unknown>) {
  if (name === 'broken') {
    return { content: [{ type: 'text', text: 'Reading is blocked.' }],
      structuredContent: { reason: 'secure_mode' }, isError: true };
  }
  if (name === 'slow') {
    return { content: [{ type: 'text', text: 'slow done' }], isError: false };
  }
  if (name === 'whoami') {
    return { content: [{ type: 'text', text: 'Permissions of this API key: read, upload.' }],
      structuredContent: FAKE_WHOAMI, isError: false };
  }
  return { content: [{ type: 'text', text: `echo: ${String(args.text)}` }],
    structuredContent: { echoed: args }, isError: false };
}

export async function startFake(port = 0): Promise<Fake> {
  const fake: Fake = { url: '', requests: [], fail: null, failTool: null, hangList: false,
    tools: [...FAKE_TOOLS], close: async () => {} };
  const server = http.createServer((req, res) => {
    const chunks: Buffer[] = [];
    req.on('data', (chunk: Buffer) => chunks.push(chunk));
    req.on('end', () => {
      const send = (status: number, body?: unknown, headers: Record<string, string> = {}) => {
        if (body === undefined) {
          res.writeHead(status, headers);
          res.end();
          return;
        }
        res.writeHead(status, { 'Content-Type': 'application/json', ...headers });
        res.end(JSON.stringify(body));
      };
      let message: any;
      try {
        message = JSON.parse(Buffer.concat(chunks).toString('utf8') || 'null');
      } catch {
        message = null;
      }
      const version = req.headers['mcp-protocol-version'] as string | undefined;
      fake.requests.push({
        method: message?.method,
        authorization: req.headers.authorization,
        protocolVersion: version,
      });
      if (req.method !== 'POST' || req.url !== '/mcp') {
        send(405, { error: 'method not allowed' }, { Allow: 'POST' });
        return;
      }
      if (fake.fail) {
        send(fake.fail.status, fake.fail.body, fake.fail.headers);
        return;
      }
      if (req.headers.authorization !== `Bearer ${FAKE_KEY}`) {
        send(401, { error: 'invalid api key' }, { 'WWW-Authenticate': 'Bearer' });
        return;
      }
      if (!message || typeof message.method !== 'string') {
        send(400, { jsonrpc: '2.0', id: null, error: { code: -32600, message: 'Invalid Request' } });
        return;
      }
      if (!('id' in message)) {
        send(202);
        return;
      }
      const id = message.id;
      const params = message.params ?? {};
      const modern = version === MODERN;
      if (modern) {
        // Like core/mcp/views.py: 2026-07-28 requests carry Mcp-Method (and Mcp-Name for
        // tools/call) matching the body, and _meta with the protocol version.
        const nameOk = message.method !== 'tools/call' || req.headers['mcp-name'] === params.name;
        const metaOk = params._meta?.['io.modelcontextprotocol/protocolVersion'] === MODERN;
        if (req.headers['mcp-method'] !== message.method || !nameOk || !metaOk) {
          send(400, { jsonrpc: '2.0', id, error: { code: -32020, message: 'Header mismatch' } });
          return;
        }
      }
      const wrap = (result: Record<string, unknown>) => (modern
        ? { resultType: 'complete', ...result, _meta: { 'io.modelcontextprotocol/serverInfo': SERVER_INFO } }
        : result);
      let result: Record<string, unknown>;
      switch (message.method) {
        case 'initialize':
          if (modern) {
            send(404, { jsonrpc: '2.0', id, error: { code: -32601, message: 'Method not found' } });
            return;
          }
          result = {
            protocolVersion: LEGACY.includes(params.protocolVersion) ? params.protocolVersion : LEGACY[0],
            capabilities: { tools: {} },
            serverInfo: SERVER_INFO,
          };
          break;
        case 'server/discover':
          if (!modern) {
            send(200, { jsonrpc: '2.0', id, error: { code: -32601, message: 'Method not found' } });
            return;
          }
          result = { supportedVersions: [MODERN, ...LEGACY], capabilities: { tools: {} },
            ttlMs: 300000, cacheScope: 'public' };
          break;
        case 'ping':
          result = {};
          break;
        case 'tools/list':
          if (fake.hangList) return;
          result = { tools: fake.tools };
          if (modern) Object.assign(result, { ttlMs: 300000, cacheScope: 'public' });
          break;
        case 'tools/call': {
          const tool = fake.tools.find((t) => t.name === params.name);
          if (!tool) {
            send(200, { jsonrpc: '2.0', id, error: { code: -32602, message: `Unknown tool: ${params.name}` } });
            return;
          }
          const failTool = fake.failTool;
          if (failTool && failTool.name === tool.name) {
            send(failTool.failure.status, failTool.failure.body, failTool.failure.headers);
            return;
          }
          result = toolResult(tool.name, params.arguments ?? {});
          if (tool.name === 'slow') {
            setTimeout(() => send(200, { jsonrpc: '2.0', id, result: wrap(result) }), SLOW_MS);
            return;
          }
          break;
        }
        default:
          send(modern ? 404 : 200, { jsonrpc: '2.0', id, error: { code: -32601, message: 'Method not found' } });
          return;
      }
      send(200, { jsonrpc: '2.0', id, result: wrap(result) });
    });
  });
  await new Promise<void>((resolve) => server.listen(port, '127.0.0.1', resolve));
  fake.url = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  fake.close = () => new Promise<void>((resolve) => {
    server.closeAllConnections();
    server.close(() => resolve());
  });
  return fake;
}

/** A port on 127.0.0.1 that nothing listens on. */
export async function closedPort(): Promise<number> {
  const server = http.createServer();
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address() as AddressInfo;
  await new Promise<void>((resolve) => server.close(() => resolve()));
  return port;
}
