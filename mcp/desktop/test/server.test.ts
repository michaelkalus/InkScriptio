// Drives the built bundle (dist/server.js, made by `npm run build` before the tests)
// over stdio, the way Claude Desktop runs it.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import path from 'node:path';
import { after, before, test } from 'node:test';
import { fileURLToPath } from 'node:url';

import { Client } from '@modelcontextprotocol/client';
import { StdioClientTransport } from '@modelcontextprotocol/client/stdio';

import { closedPort, FAKE_KEY, FAKE_TOOLS, startFake, type Fake } from './fake-server.ts';

const SERVER_JS = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'dist', 'server.js');
const LOCAL_TOOLS = ['upload_recording', 'get_job'];

let fake: Fake;

before(async () => {
  fake = await startFake();
});

after(async () => {
  await fake.close();
});

function baseEnv(): Record<string, string> {
  // PATH and HOME only: the bundle must not depend on anything else from the shell.
  return { PATH: process.env.PATH ?? '', HOME: process.env.HOME ?? '' };
}

async function connect(env: Record<string, string>) {
  const transport = new StdioClientTransport({
    command: process.execPath,
    args: [SERVER_JS],
    env: { ...baseEnv(), ...env },
    stderr: 'pipe',
  });
  const client = new Client({ name: 'test', version: '0.0.0' }, { logger: {} });
  await client.connect(transport, { timeout: 15000 });
  return client;
}

function text(result: { content?: unknown }): string {
  const content = (result.content ?? []) as Array<{ type: string; text?: string }>;
  return content.filter((c) => c.type === 'text').map((c) => c.text).join('\n');
}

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

    const pending = await client.callTool({ name: 'upload_recording', arguments: { path: '/tmp/a.wav' } });
    assert.equal(pending.isError, true);
    assert.match(text(pending), /not available yet/);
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
