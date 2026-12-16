// In-process fake of the InkScriptio /mcp endpoint (core/mcp/views.py, protocol.py),
// of POST /api/v1/recordings and of GET /api/v1/jobs/<id> (core/api_v1/jobs.py).
// Stateless JSON responses, Bearer key, legacy initialize and the 2026-07-28 era.
import { createHash, randomUUID } from 'node:crypto';
import http from 'node:http';
import net from 'node:net';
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

export const FAKE_ME = {
  user: { username: 'alice', name: 'Alice' },
  key: { name: 'desktop', prefix: 'ink_test', scopes: ['read', 'upload'] },
  sharing_enabled: true,
  read_blocked_by_secure_mode: false,
  read_blocked_by_sign_in_age: false,
};

export interface Failure {
  status: number;
  body: unknown;
  headers?: Record<string, string>;
  /** Sent as it is instead of the JSON body, for example the HTML page of a proxy. */
  text?: string;
}

export interface Recorded {
  method: string | undefined;
  /** The tool name of a tools/call. */
  name: string | undefined;
  authorization: string | undefined;
  protocolVersion: string | undefined;
}

/** What the fake saw of one POST /api/v1/recordings. */
export interface UploadRecord {
  meta: Record<string, any>;
  contentLength: number | null;
  receivedBytes: number;
  chunked: boolean;
  audioBytes: number;
  audioSha256: string;
  audioFilename: string | null;
}

export interface Fake {
  url: string;
  /** whoami structuredContent; tests may change it. */
  whoami: Record<string, any>;
  /** whoami answers with this isError text instead (core/mcp/protocol.py tool errors). */
  whoamiError: string | null;
  /** whoami answers after this many milliseconds. */
  whoamiDelayMs: number;
  /** Answers like a server that knows only the 2025 revisions: no server/discover. */
  legacyOnly: boolean;
  /** GET /mcp opens an event stream that never ends (instead of 405). */
  holdStream: boolean;
  /** Every request to /api/v1/recordings, also those whose body never completed. */
  uploadRequests: number;
  /** Every complete upload body received, answered or not. */
  uploads: UploadRecord[];
  /** HTTP failure for uploads, answered after the body was read. */
  uploadFail: Failure | null;
  /** Uploads are read but not answered until releaseUploads(). */
  holdUploads: boolean;
  releaseUploads(): void;
  /**
   * Job payloads by job id (job_status_payload: status, transcript, summary,
   * ai_disclosure, error), as polling and the replay of an upload report them.
   * Every job in the map belongs to FAKE_KEY; any other id is 404.
   */
  jobs: Map<string, Record<string, unknown>>;
  /** Path and query of every GET /api/v1/jobs/... request. */
  jobRequests: string[];
  /** Called with the job id before each job request is answered; may change fake.jobs. */
  onJobRequest: ((jobId: string) => void) | null;
  /** HTTP failure for job requests. */
  jobFail: Failure | null;
  /** Job requests are answered after this many milliseconds (checked after onJobRequest). */
  jobDelayMs: number;
  /** GET /api/v1/me answer (core/api_v1/read.py me); tests may change it. */
  me: Record<string, unknown>;
  /** Number of GET /api/v1/me requests. */
  meRequests: number;
  /** HTTP failure for /api/v1/me. */
  meFail: Failure | null;
  /** /api/v1/me closes the connection without an answer. */
  meDrop: boolean;
  requests: Recorded[];
  fail: Failure | null;
  /** HTTP failure for calls of one tool only. */
  failTool: { name: string; failure: Failure } | null;
  /** tools/list never answers. */
  hangList: boolean;
  /** Every request is dropped without an answer, as if the server were down (the port stays bound). */
  down: boolean;
  tools: Array<Record<string, any>>;
  close(): Promise<void>;
}

function toolResult(name: string, args: Record<string, unknown>, whoami: Record<string, any>) {
  if (name === 'broken') {
    return { content: [{ type: 'text', text: 'Reading is blocked.' }],
      structuredContent: { reason: 'secure_mode' }, isError: true };
  }
  if (name === 'slow') {
    return { content: [{ type: 'text', text: 'slow done' }], isError: false };
  }
  if (name === 'whoami') {
    return { content: [{ type: 'text', text: 'Permissions of this API key: read, upload.' }],
      structuredContent: whoami, isError: false };
  }
  return { content: [{ type: 'text', text: `echo: ${String(args.text)}` }],
    structuredContent: { echoed: args }, isError: false };
}

export async function startFake(port = 0): Promise<Fake> {
  const held: Array<() => void> = [];
  // Delayed answers never keep the test process alive and end with the fake.
  const timers = new Set<NodeJS.Timeout>();
  const later = (ms: number, action: () => void) => {
    const timer = setTimeout(() => {
      timers.delete(timer);
      action();
    }, ms);
    timer.unref();
    timers.add(timer);
  };
  const keys = new Map<string, string>(); // device_id:recording_id -> job id
  const fake: Fake = { url: '', requests: [], fail: null, failTool: null, hangList: false,
    down: false, tools: [...FAKE_TOOLS], whoami: structuredClone(FAKE_WHOAMI), uploadRequests: 0, uploads: [], uploadFail: null,
    holdUploads: false, jobs: new Map(), jobRequests: [], onJobRequest: null, jobFail: null, jobDelayMs: 0,
    whoamiError: null, whoamiDelayMs: 0, legacyOnly: false, holdStream: false,
    me: structuredClone(FAKE_ME), meRequests: 0, meFail: null, meDrop: false,
    releaseUploads: () => { for (const answer of held.splice(0)) answer(); },
    close: async () => {} };
  const server = http.createServer((req, res) => {
    if (fake.down) {
      req.socket.destroy();
      return;
    }
    if (req.url === '/api/v1/recordings') {
      fake.uploadRequests += 1;
      receiveUpload(req, (record) => {
        if (record) fake.uploads.push(record);
        const answer = () => answerUpload(fake, keys, req, res, record);
        if (fake.holdUploads) held.push(answer);
        else answer();
      });
      return;
    }
    if (req.url === '/api/v1/me') {
      req.resume();
      req.on('end', () => answerMe(fake, req, res));
      return;
    }
    if (req.url?.startsWith('/api/v1/jobs/')) {
      req.resume();
      req.on('end', () => answerJob(fake, req, res, later));
      return;
    }
    const chunks: Buffer[] = [];
    req.on('data', (chunk: Buffer) => chunks.push(chunk));
    req.on('end', () => {
      const send = (status: number, body?: unknown, headers: Record<string, string> = {}, text?: string) => {
        if (text !== undefined) {
          res.writeHead(status, { 'Content-Type': 'text/html', ...headers });
          res.end(text);
          return;
        }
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
      const version = fake.legacyOnly ? undefined : req.headers['mcp-protocol-version'] as string | undefined;
      fake.requests.push({
        method: message?.method,
        name: message?.method === 'tools/call' ? message?.params?.name : undefined,
        authorization: req.headers.authorization,
        protocolVersion: version,
      });
      if (req.method === 'GET' && req.url === '/mcp' && fake.holdStream) {
        res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache' });
        res.write(': open\n\n');
        return;
      }
      if (req.method !== 'POST' || req.url !== '/mcp') {
        send(405, { error: 'method not allowed' }, { Allow: 'POST' });
        return;
      }
      if (fake.fail) {
        send(fake.fail.status, fake.fail.body, fake.fail.headers, fake.fail.text);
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
            send(failTool.failure.status, failTool.failure.body, failTool.failure.headers, failTool.failure.text);
            return;
          }
          result = toolResult(tool.name, params.arguments ?? {}, fake.whoami);
          if (tool.name === 'whoami' && fake.whoamiError !== null) {
            result = { content: [{ type: 'text', text: fake.whoamiError }], isError: true };
          }
          const delay = tool.name === 'slow' ? SLOW_MS : tool.name === 'whoami' ? fake.whoamiDelayMs : 0;
          if (delay > 0) {
            later(delay, () => send(200, { jsonrpc: '2.0', id, result: wrap(result) }));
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
    for (const timer of timers) clearTimeout(timer);
    timers.clear();
    server.closeAllConnections();
    server.close(() => resolve());
  });
  return fake;
}

const HEAD_LIMIT = 64 * 1024;

/**
 * Reads a multipart body as a stream, the way Django's parser would see it: the
 * meta field, then the audio file, counted and hashed without keeping it.
 */
function receiveUpload(req: http.IncomingMessage, done: (record: UploadRecord | null) => void): void {
  const type = req.headers['content-type'] ?? '';
  const boundary = /boundary=([^;]+)/.exec(type)?.[1];
  const lengthHeader = req.headers['content-length'];
  const record: UploadRecord = {
    meta: {},
    contentLength: lengthHeader === undefined ? null : Number(lengthHeader),
    receivedBytes: 0,
    chunked: /chunked/i.test(String(req.headers['transfer-encoding'] ?? '')),
    audioBytes: 0,
    audioSha256: '',
    audioFilename: null,
  };
  const closing = Buffer.from(`\r\n--${boundary}--\r\n`);
  const hash = createHash('sha256');
  let head: Buffer | null = Buffer.alloc(0);
  let pending = Buffer.alloc(0);
  let broken = !boundary;

  const feedAudio = (chunk: Buffer) => {
    const joined = Buffer.concat([pending, chunk]);
    const keep = Math.min(closing.length, joined.length);
    const body = joined.subarray(0, joined.length - keep);
    hash.update(body);
    record.audioBytes += body.length;
    pending = Buffer.from(joined.subarray(joined.length - keep));
  };

  req.on('data', (chunk: Buffer) => {
    record.receivedBytes += chunk.length;
    if (broken) return;
    if (head === null) {
      feedAudio(chunk);
      return;
    }
    head = Buffer.concat([head, chunk]);
    const marker = head.indexOf('name="audio"');
    const start = marker < 0 ? -1 : head.indexOf('\r\n\r\n', marker);
    if (start < 0) {
      if (head.length > HEAD_LIMIT) broken = true;
      return;
    }
    const text = head.subarray(0, marker).toString('utf8');
    const metaMatch = /name="meta"[^]*?\r\n\r\n([^]*?)\r\n--/.exec(text);
    try {
      const parsed = metaMatch ? JSON.parse(metaMatch[1]) : {};
      record.meta = parsed && typeof parsed === 'object' ? parsed : {};
    } catch {
      record.meta = {};
    }
    const disposition = head.subarray(marker, start).toString('utf8');
    record.audioFilename = /filename="([^"]*)"/.exec(disposition)?.[1] ?? null;
    const rest = head.subarray(start + 4);
    head = null;
    feedAudio(rest);
  });
  req.on('end', () => {
    if (broken || head !== null || !pending.equals(closing)) {
      done(null);
      return;
    }
    record.audioSha256 = hash.digest('hex');
    done(record);
  });
}

function answerUpload(fake: Fake, keys: Map<string, string>, req: http.IncomingMessage,
  res: http.ServerResponse, record: UploadRecord | null): void {
  const send = (status: number, body: unknown, headers: Record<string, string> = {}) => {
    res.writeHead(status, { 'Content-Type': 'application/json', ...headers });
    res.end(JSON.stringify(body));
  };
  if (req.method !== 'POST') {
    send(405, { error: 'method not allowed' }, { Allow: 'POST' });
    return;
  }
  if (req.headers.authorization !== `Bearer ${FAKE_KEY}`) {
    send(401, { error: 'invalid api key' }, { 'WWW-Authenticate': 'Bearer' });
    return;
  }
  if (fake.uploadFail) {
    send(fake.uploadFail.status, fake.uploadFail.body, fake.uploadFail.headers);
    return;
  }
  if (!record || record.audioBytes === 0) {
    send(400, { error: 'missing audio part' });
    return;
  }
  const meta = record.meta;
  const deviceId = typeof meta.device_id === 'string' ? meta.device_id.slice(0, 64) : '';
  const recordingId = typeof meta.recording_id === 'string' ? meta.recording_id.slice(0, 64) : '';
  const key = deviceId && recordingId ? `${deviceId}:${recordingId}` : '';
  const existing = key ? keys.get(key) : undefined;
  if (existing) {
    send(200, { job_id: existing, ...fake.jobs.get(existing) });
    return;
  }
  const strategy = typeof meta.strategy === 'string' ? meta.strategy : null;
  if (strategy !== null && strategy !== 'local' && strategy !== 'cloud') {
    send(400, { error: 'transcription method not allowed', detail: 'unknown_strategy' });
    return;
  }
  const jobId = randomUUID();
  if (key) keys.set(key, jobId);
  fake.jobs.set(jobId, { status: 'queued' });
  send(201, {
    job_id: jobId,
    status: 'queued',
    model: typeof meta.model === 'string' ? meta.model : 'large-v3',
    strategy: strategy ?? 'local',
  });
}

function answerMe(fake: Fake, req: http.IncomingMessage, res: http.ServerResponse): void {
  fake.meRequests += 1;
  const send = (status: number, body: unknown, headers: Record<string, string> = {}) => {
    if (res.destroyed) return;
    res.writeHead(status, { 'Content-Type': 'application/json', ...headers });
    res.end(JSON.stringify(body));
  };
  if (fake.meDrop) {
    req.socket.destroy();
    return;
  }
  if (req.headers.authorization !== `Bearer ${FAKE_KEY}`) {
    send(401, { error: 'invalid api key' }, { 'WWW-Authenticate': 'Bearer' });
    return;
  }
  if (fake.meFail) {
    send(fake.meFail.status, fake.meFail.body, fake.meFail.headers);
    return;
  }
  send(200, fake.me);
}

const JOB_FORMATS = ['text', 'segments', 'txt', 'srt', 'vtt'];

/** Like core/api_v1/jobs.py job_status for the text format. */
function answerJob(fake: Fake, req: http.IncomingMessage, res: http.ServerResponse,
  later: (ms: number, action: () => void) => void): void {
  const now = (status: number, body: unknown, headers: Record<string, string> = {}) => {
    if (res.destroyed) return;
    res.writeHead(status, { 'Content-Type': 'application/json', ...headers });
    res.end(JSON.stringify(body));
  };
  let delay = 0;
  const send = (status: number, body: unknown, headers: Record<string, string> = {}) => {
    if (delay > 0) later(delay, () => now(status, body, headers));
    else now(status, body, headers);
  };
  const url = new URL(req.url ?? '/', 'http://fake');
  fake.jobRequests.push(`${url.pathname}${url.search}`);
  if (req.method !== 'GET') {
    send(405, { error: 'method not allowed' }, { Allow: 'GET' });
    return;
  }
  if (req.headers.authorization !== `Bearer ${FAKE_KEY}`) {
    send(401, { error: 'invalid api key' }, { 'WWW-Authenticate': 'Bearer' });
    return;
  }
  if (fake.jobFail) {
    send(fake.jobFail.status, fake.jobFail.body, fake.jobFail.headers);
    return;
  }
  const format = url.searchParams.get('format') || 'text';
  if (!JOB_FORMATS.includes(format)) {
    send(400, { error: 'unsupported format', supported: JOB_FORMATS });
    return;
  }
  const jobId = decodeURIComponent(url.pathname.slice('/api/v1/jobs/'.length)).toLowerCase();
  fake.onJobRequest?.(jobId);
  delay = fake.jobDelayMs;
  const payload = fake.jobs.get(jobId);
  if (!payload) {
    send(404, { error: 'not found' });
    return;
  }
  if (url.searchParams.get('fields') === 'status') {
    const slim: Record<string, unknown> = { job_id: jobId, status: payload.status };
    if (payload.status === 'error') slim.error = payload.error;
    send(200, slim);
    return;
  }
  send(200, payload);
}

/**
 * A raw TCP server for misbehaving answers: `onRequest` gets each socket and the
 * first bytes of a request once they arrived.
 */
export async function startRaw(onRequest: (socket: net.Socket, first: Buffer) => void): Promise<{ url: string; close(): Promise<void> }> {
  const sockets = new Set<net.Socket>();
  const server = net.createServer((socket) => {
    sockets.add(socket);
    socket.on('error', () => undefined);
    socket.once('data', (first: Buffer) => onRequest(socket, first));
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  return {
    url: `http://127.0.0.1:${(server.address() as AddressInfo).port}`,
    close: () => new Promise<void>((resolve) => {
      for (const socket of sockets) socket.destroy();
      server.close(() => resolve());
    }),
  };
}

/** A port on 127.0.0.1 that nothing listens on. */
export async function closedPort(): Promise<number> {
  const server = http.createServer();
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address() as AddressInfo;
  await new Promise<void>((resolve) => server.close(() => resolve()));
  return port;
}
