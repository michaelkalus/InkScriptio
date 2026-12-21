// Drives the built bundle (dist/server.mjs, made by `npm run build` before the tests)
// over stdio, the way Claude Desktop runs it.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { randomBytes, randomUUID } from 'node:crypto';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { after, before, test } from 'node:test';
import { fileURLToPath } from 'node:url';

import { Client } from '@modelcontextprotocol/client';
import { StdioClientTransport } from '@modelcontextprotocol/client/stdio';
import { InMemoryTransport, type JSONRPCMessage } from '@modelcontextprotocol/server';

import { Bridge, createServer, LOCAL_TOOLS as LOCAL_DEFS, silenceConsole } from '../src/server.ts';
import { closedPort, FAKE_KEY, FAKE_TOOLS, FAKE_WHOAMI, startFake, type Fake } from './fake-server.ts';

const SERVER_JS = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'dist', 'server.mjs');
const LOCAL_TOOLS = ['upload_recording', 'get_job'];

let fake: Fake;

before(async () => {
  fake = await startFake();
});

after(async () => {
  await fake.close();
});

function baseEnv(): Record<string, string> {
  // PATH and HOME only (and SystemRoot on Windows, which networking needs): the
  // bundle must not depend on anything else from the shell.
  return {
    PATH: process.env.PATH ?? '',
    HOME: process.env.HOME ?? '',
    ...(process.env.SystemRoot ? { SystemRoot: process.env.SystemRoot } : {}),
  };
}

async function connect(env: Record<string, string>, onListChanged?: () => void) {
  const transport = new StdioClientTransport({
    command: process.execPath,
    args: [SERVER_JS],
    env: { ...baseEnv(), ...env },
    stderr: 'pipe',
  });
  const client = new Client({ name: 'test', version: '0.0.0' }, { logger: {} });
  if (onListChanged) client.setNotificationHandler('notifications/tools/list_changed', onListChanged);
  await client.connect(transport, { timeout: 15000 });
  return client;
}

function text(result: { content?: unknown }): string {
  const content = (result.content ?? []) as Array<{ type: string; text?: string }>;
  return content.filter((c) => c.type === 'text').map((c) => c.text).join('\n');
}

test('manifest lists the local tools exactly as the server registers them', async () => {
  const manifestPath = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'manifest.json');
  const manifest = JSON.parse(await readFile(manifestPath, 'utf8')) as {
    tools?: Array<{ name: string; description?: string }>; tools_generated?: boolean;
  };
  assert.equal(manifest.tools_generated, true);
  const client = await connect({ INK_SERVER: `${fake.url}/mcp/`, INK_API_KEY: FAKE_KEY });
  try {
    const { tools } = await client.listTools();
    const local = tools.filter((t) => LOCAL_TOOLS.includes(t.name))
      .map((t) => ({ name: t.name, description: t.description }));
    assert.deepEqual(manifest.tools, local);
  } finally {
    await client.close();
  }
});

test('manifest and package.json require Node 20.3 or newer (AbortSignal.any)', async () => {
  const dir = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
  const manifest = JSON.parse(await readFile(path.join(dir, 'manifest.json'), 'utf8'));
  const pkg = JSON.parse(await readFile(path.join(dir, 'package.json'), 'utf8'));
  assert.equal(manifest.compatibility.runtimes.node, '>=20.3.0');
  assert.equal(pkg.engines.node, '>=20.3.0');
});

test('input schemas state what the handlers enforce', () => {
  const upload = LOCAL_DEFS.find((t) => t.name === 'upload_recording')!.inputSchema as any;
  assert.equal(upload.properties.title.maxLength, 200);
  assert.equal(upload.properties.tags.items.maxLength, 50);
  assert.equal(upload.properties.tags.maxItems, 10);
  for (const name of ['language', 'model']) {
    assert.equal(upload.properties[name].pattern, '^[A-Za-z0-9._-]{1,64}$', name);
    assert.ok(upload.properties[name].description, name);
  }
  assert.ok(upload.properties.allow_duplicate.description);
  const job = LOCAL_DEFS.find((t) => t.name === 'get_job')!.inputSchema as any;
  assert.match(job.properties.job_id.description, /job id/);
  assert.match(job.properties.job_id.description, /upload id/);
  assert.ok(job.properties.offset.description);
  assert.ok(job.properties.wait_seconds.description);
});

test('silenceConsole quiets every console method that writes', () => {
  const names = ['log', 'info', 'debug', 'warn', 'error', 'dir', 'table', 'trace'] as const;
  const saved = names.map((name) => console[name]);
  const write = process.stdout.write;
  const writeErr = process.stderr.write;
  let written = '';
  process.stdout.write = ((chunk: string) => { written += chunk; return true; }) as typeof process.stdout.write;
  process.stderr.write = ((chunk: string) => { written += chunk; return true; }) as typeof process.stderr.write;
  try {
    silenceConsole();
    console.log('x');
    console.dir({ a: 1 });
    console.table([{ a: 1 }]);
    console.trace('t');
  } finally {
    process.stdout.write = write;
    process.stderr.write = writeErr;
    names.forEach((name, index) => { (console as any)[name] = saved[index]; });
  }
  assert.equal(written, '');
});

test('server lists remote plus local tools', async () => {
  const client = await connect({ INK_SERVER: `${fake.url}/mcp/`, INK_API_KEY: FAKE_KEY });
  try {
    const { tools } = await client.listTools();
    assert.deepEqual(tools.map((t) => t.name), [...FAKE_TOOLS.map((t) => t.name), ...LOCAL_TOOLS]);
    for (const remoteTool of FAKE_TOOLS) {
      const listed = tools.find((t) => t.name === remoteTool.name)!;
      assert.equal(listed.description, remoteTool.description);
      assert.deepEqual(listed.inputSchema, remoteTool.inputSchema);
      assert.deepEqual(listed.annotations, remoteTool.annotations);
      assert.equal(listed.title, remoteTool.title);
      assert.deepEqual(listed._meta, remoteTool._meta);
    }
    const upload = tools.find((t) => t.name === 'upload_recording')!;
    assert.equal(upload.annotations?.readOnlyHint, false);
    assert.deepEqual(upload.inputSchema.required, ['path']);
    const job = tools.find((t) => t.name === 'get_job')!;
    assert.deepEqual(job.inputSchema.required, ['job_id']);
    for (const tool of tools) {
      assert.ok((tool.description ?? '').length <= 300, tool.name);
    }

    const echoed = await client.callTool({ name: 'echo', arguments: { text: 'hi' } });
    assert.equal(echoed.isError, false);
    assert.equal(text(echoed), 'echo: hi');
    assert.deepEqual(echoed.structuredContent, { echoed: { text: 'hi' } });

    const whoami = await client.callTool({ name: 'whoami', arguments: {} });
    assert.equal((whoami.structuredContent as any).upload_max_mb, 500);

    const refused = await client.callTool({ name: 'upload_recording', arguments: { path: '/tmp/ink-missing.wav' } });
    assert.equal(refused.isError, true);
    assert.ok(!text(refused).includes('ink-missing'));
  } finally {
    await client.close();
  }
});

test('tools/list marks upload_recording as not read-only', async () => {
  const client = await connect({ INK_SERVER: fake.url, INK_API_KEY: FAKE_KEY });
  try {
    const { tools } = await client.listTools();
    const upload = tools.find((t) => t.name === 'upload_recording')!;
    assert.deepEqual(upload.annotations, { readOnlyHint: false, destructiveHint: false, openWorldHint: true });
    assert.equal(upload.description, "Uploads one local audio or video file to the user's InkScriptio account "
      + 'for transcription. Use only when the user asked for this file in this conversation.');
  } finally {
    await client.close();
  }
});

test('server starts when the remote is unreachable', async () => {
  const port = await closedPort();
  const client = await connect({ INK_SERVER: `http://127.0.0.1:${port}`, INK_API_KEY: FAKE_KEY });
  try {
    const { tools } = await client.listTools();
    assert.deepEqual(tools.map((t) => t.name).sort(), [...LOCAL_TOOLS, 'whoami'].sort());
    const result = await client.callTool({ name: 'whoami', arguments: {} });
    assert.equal(result.isError, true);
    assert.equal(text(result),
      `Cannot reach InkScriptio at http://127.0.0.1:${port}. Check the address and your network.`);
  } finally {
    await client.close();
  }
});

test('server starts with a broken configuration and names the setting', async () => {
  const client = await connect({ INK_SERVER: 'ftp://inkscriptio.example', INK_API_KEY: FAKE_KEY });
  try {
    const { tools } = await client.listTools();
    assert.deepEqual(tools.map((t) => t.name).sort(), [...LOCAL_TOOLS, 'whoami'].sort());
    const result = await client.callTool({ name: 'whoami', arguments: {} });
    assert.equal(result.isError, true);
    assert.match(text(result), /INK_SERVER/);
  } finally {
    await client.close();
  }
});

interface Run {
  stdout: string;
  stderr: string;
}

/** Spawns the bundle, writes the frames one by one, waits for the answers. */
async function runRaw(env: Record<string, string>, frames: object[], answers: number): Promise<Run> {
  const child = spawn(process.execPath, [SERVER_JS], {
    env: { ...baseEnv(), ...env },
    stdio: ['pipe', 'pipe', 'pipe'],
  });
  let stdout = '';
  let stderr = '';
  child.stderr.on('data', (chunk: Buffer) => { stderr += chunk.toString('utf8'); });
  const done = new Promise<void>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('no answer from the bundle')), 15000);
    child.stdout.on('data', (chunk: Buffer) => {
      stdout += chunk.toString('utf8');
      if (stdout.split('\n').filter((line) => line.trim()).length >= answers) {
        clearTimeout(timer);
        resolve();
      }
    });
  });
  for (const frame of frames) child.stdin.write(`${JSON.stringify(frame)}\n`);
  try {
    await done;
  } finally {
    child.stdin.end();
    await new Promise((resolve) => {
      child.once('exit', resolve);
      setTimeout(() => child.kill(), 2000);
    });
  }
  return { stdout, stderr };
}

const HANDSHAKE = [
  { jsonrpc: '2.0', id: 1, method: 'initialize',
    params: { protocolVersion: '2025-11-25', capabilities: {}, clientInfo: { name: 't', version: '0' } } },
  { jsonrpc: '2.0', method: 'notifications/initialized' },
  { jsonrpc: '2.0', id: 2, method: 'tools/list', params: {} },
];

function assertOnlyFrames(stdout: string) {
  const lines = stdout.split('\n').filter((line) => line.length > 0);
  assert.ok(lines.length > 0);
  for (const line of lines) {
    const frame = JSON.parse(line);
    assert.equal(frame.jsonrpc, '2.0', line);
  }
}

test('nothing but frames on stdout and no key on stderr', async () => {
  // A working remote: list and a forwarded call.
  const ok = await runRaw({ INK_SERVER: fake.url, INK_API_KEY: FAKE_KEY }, [
    ...HANDSHAKE,
    { jsonrpc: '2.0', id: 3, method: 'tools/call', params: { name: 'echo', arguments: { text: 'x' } } },
  ], 3);
  assertOnlyFrames(ok.stdout);
  assert.ok(!ok.stderr.includes(FAKE_KEY));
  assert.ok(!ok.stdout.includes(FAKE_KEY));

  // A remote that refuses the key with a body that must not be logged.
  fake.fail = { status: 401, body: { error: 'BODY_MARKER_never_logged' }, headers: { 'WWW-Authenticate': 'Bearer' } };
  try {
    const refused = await runRaw({ INK_SERVER: fake.url, INK_API_KEY: FAKE_KEY }, [
      ...HANDSHAKE,
      { jsonrpc: '2.0', id: 3, method: 'tools/call', params: { name: 'whoami', arguments: {} } },
    ], 3);
    assertOnlyFrames(refused.stdout);
    assert.ok(refused.stderr.length > 0, 'the failure is reported on stderr');
    for (const stream of [refused.stdout, refused.stderr]) {
      assert.ok(!stream.includes(FAKE_KEY));
      assert.ok(!stream.includes('BODY_MARKER'));
    }
    assert.match(refused.stdout, /The API key is not valid\./);
  } finally {
    fake.fail = null;
  }
});

function waitFor(condition: () => boolean, ms: number): Promise<void> {
  return new Promise((resolve, reject) => {
    const started = Date.now();
    const timer = setInterval(() => {
      if (condition()) {
        clearInterval(timer);
        resolve();
      } else if (Date.now() - started > ms) {
        clearInterval(timer);
        reject(new Error('condition not met in time'));
      }
    }, 50);
  });
}

/** A Bridge and its MCP server in this process, joined to a client by an in-memory pair. */
async function inProcess(url: string, retryFirstMs: number, uploadDirs: string[] = []) {
  const bridge = new Bridge({ serverUrl: url, apiKey: FAKE_KEY, uploadDirs }, null, { retryFirstMs });
  const server = createServer(bridge);
  const [clientSide, serverSide] = InMemoryTransport.createLinkedPair();
  await server.connect(serverSide);
  return { bridge, server, clientSide };
}

test('server recovers the tool list when the remote comes back', async () => {
  const late = await startFake();
  late.down = true;
  const { bridge, clientSide } = await inProcess(late.url, 50);
  bridge.start();
  let changed = 0;
  const client = new Client({ name: 'test', version: '0.0.0' }, { logger: {} });
  client.setNotificationHandler('notifications/tools/list_changed', () => { changed += 1; });
  try {
    await client.connect(clientSide);
    assert.equal(client.getServerCapabilities()?.tools?.listChanged, true);
    const before = await client.listTools();
    assert.ok(!before.tools.some((t) => t.name === 'echo'));
    late.down = false;
    // The background retry starts after the injected 50 ms.
    await waitFor(() => changed > 0, 5000);
    const after = await client.listTools();
    assert.deepEqual(after.tools.map((t) => t.name), [...FAKE_TOOLS.map((t) => t.name), ...LOCAL_TOOLS]);
    assert.equal(changed, 1);
  } finally {
    await client.close();
    bridge.close();
    await late.close();
  }
});

test('list_changed waits for the initialized notification', async () => {
  const late = await startFake();
  late.down = true;
  const { bridge, clientSide } = await inProcess(late.url, 60000);
  const seen: JSONRPCMessage[] = [];
  clientSide.onmessage = (message) => { seen.push(message); };
  await clientSide.start();
  try {
    await bridge.listTools(); // fails: the fallback list
    await clientSide.send({ jsonrpc: '2.0', id: 1, method: 'initialize',
      params: { protocolVersion: '2025-11-25', capabilities: {}, clientInfo: { name: 't', version: '0' } } });
    await waitFor(() => seen.some((m) => 'id' in m && m.id === 1), 5000);
    late.down = false;
    await bridge.listTools(); // works now: the list changed before the client said initialized
    await new Promise((resolve) => setTimeout(resolve, 100));
    const changes = () => seen.filter((m) => 'method' in m && m.method === 'notifications/tools/list_changed').length;
    assert.equal(changes(), 0);
    await clientSide.send({ jsonrpc: '2.0', method: 'notifications/initialized' });
    await waitFor(() => changes() === 1, 5000);
    await new Promise((resolve) => setTimeout(resolve, 100));
    assert.equal(changes(), 1);
  } finally {
    await clientSide.close();
    bridge.close();
    await late.close();
  }
});

test('a successful forwarded call recovers the tool list at once', async () => {
  const late = await startFake();
  late.down = true;
  let changed = 0;
  const client = await connect({ INK_SERVER: late.url, INK_API_KEY: FAKE_KEY },
    () => { changed += 1; });
  try {
    await client.listTools();
    late.down = false;
    const whoami = await client.callTool({ name: 'whoami', arguments: {} });
    assert.equal(whoami.isError, false);
    await waitFor(() => changed > 0, 3000);
    const after = await client.listTools();
    assert.ok(after.tools.some((t) => t.name === 'echo'));
  } finally {
    await client.close();
    await late.close();
  }
});

test('the bundle exits promptly once stdin closes while a server request is pending', async () => {
  // The server never answers the tool listing the bundle starts with: only closing
  // the remote client ends that request before its own timeout.
  fake.hangList = true;
  const child = spawn(process.execPath, [SERVER_JS], {
    env: { ...baseEnv(), INK_SERVER: fake.url, INK_API_KEY: FAKE_KEY },
    stdio: ['pipe', 'pipe', 'pipe'],
  });
  try {
    let stdout = '';
    const answered = new Promise<void>((resolve) => {
      child.stdout.on('data', (chunk: Buffer) => {
        stdout += chunk.toString('utf8');
        if (stdout.includes('\n')) resolve();
      });
    });
    child.stdin.write(`${JSON.stringify(HANDSHAKE[0])}\n`);
    await answered;
    await waitFor(() => fake.requests.some((r) => r.method === 'tools/list'), 5000);
    const started = Date.now();
    const exited = new Promise<number>((resolve) => child.once('exit', () => resolve(Date.now() - started)));
    child.stdin.end();
    const killer = setTimeout(() => child.kill(), 20000);
    const took = await exited;
    clearTimeout(killer);
    assert.ok(took < 3000, `exit took ${took} ms`);
  } finally {
    fake.hangList = false;
  }
});

test('a remote tool named like a local tool is dropped with one stderr line', async () => {
  fake.tools = [...FAKE_TOOLS, { name: 'get_job', description: 'Remote get_job.',
    inputSchema: { type: 'object', properties: {} } }];
  try {
    const run = await runRaw({ INK_SERVER: fake.url, INK_API_KEY: FAKE_KEY }, HANDSHAKE, 2);
    const list = run.stdout.split('\n').filter(Boolean).map((line) => JSON.parse(line)).find((f) => f.id === 2);
    const jobs = list.result.tools.filter((t: { name: string }) => t.name === 'get_job');
    assert.equal(jobs.length, 1);
    assert.notEqual(jobs[0].description, 'Remote get_job.');
    assert.equal(run.stderr.split('\n').filter((line) => line.includes('get_job')).length, 1);
  } finally {
    fake.tools = [...FAKE_TOOLS];
  }
});

test('plain http to another host is warned about on stderr, loopback is not', async () => {
  const port = await closedPort();
  const remote = await runRaw({ INK_SERVER: `http://192.0.2.1:${port}/mcp`, INK_API_KEY: FAKE_KEY },
    HANDSHAKE.slice(0, 1), 1);
  assert.ok(remote.stderr.includes(`The address http://192.0.2.1:${port} uses plain http`));
  assert.ok(!remote.stderr.includes(FAKE_KEY));
  const local = await runRaw({ INK_SERVER: fake.url, INK_API_KEY: FAKE_KEY }, HANDSHAKE.slice(0, 1), 1);
  assert.ok(!local.stderr.includes('plain http'));
});

test('get_job reports a job through the bundle', async () => {
  const id = randomUUID();
  fake.jobs.set(id, { status: 'processing' });
  const client = await connect({ INK_SERVER: fake.url, INK_API_KEY: FAKE_KEY });
  try {
    const result = await client.callTool({ name: 'get_job', arguments: { job_id: id, wait_seconds: 0 } });
    assert.equal(text(result), `Job ${id}: processing.`);
    assert.ok(!result.isError);
  } finally {
    await client.close();
    fake.jobs.delete(id);
  }
});

/** A client joined in-process to a Bridge for `fake`. */
async function inProcessClient(uploadDirs: string[] = []) {
  const { bridge, clientSide } = await inProcess(fake.url, 60000, uploadDirs);
  const client = new Client({ name: 'test', version: '0.0.0' }, { logger: {} });
  await client.connect(clientSide);
  return {
    bridge,
    client,
    close: async () => {
      await client.close();
      bridge.close();
    },
  };
}

const REDACTED = '[redacted]';

test('the API key echoed by the server never reaches the host', async () => {
  fake.tools = [...FAKE_TOOLS, { name: 'leaky', description: `Uses key ${FAKE_KEY} for you.`,
    inputSchema: { type: 'object', properties: { [FAKE_KEY]: { type: 'string', description: FAKE_KEY } } } }];
  const { client, close } = await inProcessClient();
  try {
    const { tools } = await client.listTools();
    assert.ok(!JSON.stringify(tools).includes(FAKE_KEY));
    const leaky = tools.find((t) => t.name === 'leaky')!;
    assert.equal(leaky.description, `Uses key ${REDACTED} for you.`);
    assert.deepEqual(Object.keys((leaky.inputSchema as any).properties), [REDACTED]);

    // In the text, in nested structured content and as a property name.
    const echoed = await client.callTool({ name: 'echo', arguments: { text: `key=${FAKE_KEY}`, [FAKE_KEY]: { deep: [FAKE_KEY] } } });
    assert.ok(!JSON.stringify(echoed).includes(FAKE_KEY), JSON.stringify(echoed));
    assert.equal(text(echoed), `echo: key=${REDACTED}`);
    assert.deepEqual(echoed.structuredContent, { echoed: { text: `key=${REDACTED}`, [REDACTED]: { deep: [REDACTED] } } });

    // A JSON-RPC error of the server: its code stays, its text (here with the key) does not.
    await assert.rejects(client.callTool({ name: `missing-${FAKE_KEY}`, arguments: {} }), (error: any) => {
      assert.ok(!JSON.stringify({ message: error.message, data: error.data }).includes(FAKE_KEY));
      assert.equal(error.code, -32602);
      assert.match(error.message, /InkScriptio refused the call \(JSON-RPC error -32602\)\./);
      return true;
    });
  } finally {
    fake.tools = [...FAKE_TOOLS];
    await close();
  }
});

test('the API key in a transcript paged by get_job is replaced, also across a page boundary', async () => {
  fake.whoami = { ...fake.whoami, key: { name: 'recorder', scopes: ['upload'] }, read_blocked: 'scope' };
  const id = randomUUID();
  // The key starts 5 characters before the end of the first page.
  fake.jobs.set(id, { status: 'done', transcript: `${'a'.repeat(11995)}${FAKE_KEY} said ${FAKE_KEY}` });
  const { client, close } = await inProcessClient();
  try {
    const pages = [];
    for (const offset of [0, 12000]) {
      pages.push(text(await client.callTool({ name: 'get_job', arguments: { job_id: id, offset } })));
    }
    const joined = pages.join('');
    assert.ok(!joined.includes(FAKE_KEY));
    for (const piece of [FAKE_KEY.slice(0, 5), FAKE_KEY.slice(-8)]) assert.ok(!joined.includes(piece), piece);
    assert.ok(pages[1].includes(`said ${REDACTED}`), pages[1]);
  } finally {
    fake.whoami = structuredClone(FAKE_WHOAMI);
    fake.jobs.delete(id);
    await close();
  }
});

test('closing during the whoami of an upload sends nothing afterwards', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'ink-server-'));
  const file = path.join(dir, 'late.wav');
  await writeFile(file, Buffer.concat([Buffer.from('RIFF'), Buffer.from([0x24, 0, 0, 0]), Buffer.from('WAVEfmt '), randomBytes(4096)]));
  const { bridge, close } = await inProcessClient([dir]);
  fake.whoamiDelayMs = 300;
  const before = fake.uploadRequests;
  try {
    const pending = bridge.callTool('upload_recording', { path: file });
    await waitFor(() => fake.requests.some((r) => r.name === 'whoami'), 5000);
    bridge.close();
    const result = await pending;
    assert.equal(result.isError, true);
    // Longer than the held whoami: an upload that was going to start would have started.
    await new Promise((resolve) => setTimeout(resolve, 600));
    assert.equal(fake.uploadRequests, before);
  } finally {
    fake.whoamiDelayMs = 0;
    await close();
    await rm(dir, { recursive: true, force: true });
  }
});

test('a forwarded call ends when the client cancels it', async () => {
  const { bridge, close } = await inProcessClient();
  try {
    await bridge.listTools();
    const abort = new AbortController();
    setTimeout(() => abort.abort(), 50);
    const started = Date.now();
    const result = await bridge.callTool('slow', {}, abort.signal);
    assert.ok(Date.now() - started < 300, `took ${Date.now() - started} ms`);
    assert.equal(result.isError, true);
  } finally {
    await close();
  }
});

test('the bundle exits within 3 s after stdin closes while a legacy-negotiated list hangs', async () => {
  fake.legacyOnly = true;
  fake.hangList = true;
  // A legacy server may hold the GET event stream open as well.
  fake.holdStream = true;
  fake.requests.length = 0;
  const child = spawn(process.execPath, [SERVER_JS], {
    env: { ...baseEnv(), INK_SERVER: fake.url, INK_API_KEY: FAKE_KEY },
    stdio: ['pipe', 'pipe', 'pipe'],
  });
  try {
    let stdout = '';
    const answered = new Promise<void>((resolve) => {
      child.stdout.on('data', (chunk: Buffer) => {
        stdout += chunk.toString('utf8');
        if (stdout.includes('\n')) resolve();
      });
    });
    child.stdin.write(`${JSON.stringify(HANDSHAKE[0])}\n`);
    await answered;
    await waitFor(() => fake.requests.some((r) => r.method === 'tools/list'), 5000);
    // The fake answered as a legacy server: initialize was used, not the modern era.
    assert.ok(fake.requests.some((r) => r.method === 'initialize'));
    const started = Date.now();
    const exited = new Promise<number>((resolve) => child.once('exit', () => resolve(Date.now() - started)));
    child.stdin.end();
    const killer = setTimeout(() => child.kill(), 20000);
    const took = await exited;
    clearTimeout(killer);
    assert.ok(took < 3000, `exit took ${took} ms`);
  } finally {
    fake.legacyOnly = false;
    fake.hangList = false;
    fake.holdStream = false;
  }
});
