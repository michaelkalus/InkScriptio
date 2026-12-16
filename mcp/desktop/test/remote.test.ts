import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';

import { ProtocolError } from '@modelcontextprotocol/client';

import { fetchAccount, RemoteError, RemoteTools } from '../src/remote.ts';
import { closedPort, FAKE_KEY, FAKE_TOOLS, startFake, startRaw, type Fake } from './fake-server.ts';

let fake: Fake;

before(async () => {
  fake = await startFake();
});

after(async () => {
  await fake.close();
});

function remoteFor(serverUrl: string, apiKey = FAKE_KEY) {
  return new RemoteTools({ serverUrl, apiKey, uploadDirs: [] });
}

test('remote forwards tools/list and tools/call with the bearer header', async () => {
  fake.requests.length = 0;
  const remote = remoteFor(fake.url);
  try {
    const tools = await remote.list();
    assert.deepEqual(tools, FAKE_TOOLS);

    const result = await remote.call('echo', { text: 'hello' });
    assert.equal(result.isError, false);
    assert.deepEqual(result.content, [{ type: 'text', text: 'echo: hello' }]);
    assert.deepEqual(result.structuredContent, { echoed: { text: 'hello' } });

    const methods = fake.requests.map((r) => r.method);
    assert.ok(methods.includes('tools/list'));
    assert.ok(methods.includes('tools/call'));
    for (const request of fake.requests) {
      assert.equal(request.authorization, `Bearer ${FAKE_KEY}`);
    }
  } finally {
    await remote.close();
  }
});

test('remote turns HTTP failures into sentences', async () => {
  const wrongKey = remoteFor(fake.url, 'ink_test_wrong_key');
  try {
    await assert.rejects(wrongKey.list(), (error: unknown) => error instanceof RemoteError
      && error.message.startsWith('The API key is not valid.'));
    const result = await wrongKey.call('echo', { text: 'x' });
    assert.equal(result.isError, true);
    assert.match(JSON.stringify(result.content), /The API key is not valid\./);
  } finally {
    await wrongKey.close();
  }

  const remote = remoteFor(fake.url);
  try {
    await remote.list();
    fake.fail = { status: 429, body: { error: 'rate limited' }, headers: { 'Retry-After': '42' } };
    const limited = await remote.call('echo', { text: 'x' });
    assert.equal(limited.isError, true);
    assert.deepEqual(limited.content, [{ type: 'text', text: 'The server asks to wait 42 seconds, then try again.' }]);
    fake.fail = { status: 403, body: { error: 'mcp disabled' } };
    const off = await remote.call('echo', { text: 'x' });
    assert.deepEqual(off.content, [{ type: 'text',
      text: 'An administrator has switched this off in InkScriptio (Site Settings, API).' }]);
  } finally {
    fake.fail = null;
    await remote.close();
  }

  const port = await closedPort();
  const down = remoteFor(`http://127.0.0.1:${port}`);
  try {
    await assert.rejects(down.list(), (error: unknown) => error instanceof RemoteError
      && error.message === `Cannot reach InkScriptio at http://127.0.0.1:${port}. Check the address and your network.`);
  } finally {
    await down.close();
  }
});

test('fetchAccount reads whoami from the server', async () => {
  const remote = remoteFor(fake.url);
  try {
    assert.deepEqual(await fetchAccount(remote), {
      refusal: null,
      problem: null,
      scopes: ['read', 'upload'],
      readBlocked: null,
      uploadMaxMb: 500,
      methods: { local: ['large-v3'], cloud: [] },
    });
  } finally {
    await remote.close();
  }
});

test('fetchAccount maps missing and malformed fields to null and names the problem', async () => {
  const unknown = { refusal: null, problem: null, scopes: null, readBlocked: null, uploadMaxMb: null, methods: null };
  const unexpected = { ...unknown, problem: 'unexpected' };
  const stub = (result: unknown) => ({ forward: async () => result as any });

  // Without the key's scopes whoami did not succeed.
  assert.deepEqual(await fetchAccount(stub({ content: [], structuredContent: {} })), unexpected);
  assert.deepEqual(await fetchAccount(stub({ content: [] })), unexpected);
  assert.deepEqual(await fetchAccount(stub({ content: [], isError: true,
    structuredContent: { key: { scopes: ['read'] } } })), unexpected);
  assert.deepEqual(await fetchAccount(stub({ content: [{ type: 'text', text: 'Rate limit reached. Try again in 60 seconds.' }],
    isError: true })), { ...unknown, problem: 'rate_limited' });
  assert.deepEqual(await fetchAccount(stub({ content: [], structuredContent: {
    key: { scopes: ['read', 7] },
    read_blocked: 12,
    upload_max_mb: 'big',
    methods: { local: ['large-v3'] },
  } })), unexpected);
  // Scopes known: the other fields are null when malformed.
  assert.deepEqual(await fetchAccount(stub({ content: [], structuredContent: {
    key: { scopes: ['upload'] },
    read_blocked: 12,
    upload_max_mb: 'big',
    methods: { local: ['large-v3'] },
  } })), { ...unknown, scopes: ['upload'] });
  assert.deepEqual(await fetchAccount(stub({ content: [], structuredContent: {
    key: { scopes: [] },
    read_blocked: 'secure_mode',
    upload_max_mb: -1,
    methods: { local: [], cloud: ['deepgram-nova3'] },
  } })), { refusal: null, problem: null, scopes: [], readBlocked: 'secure_mode', uploadMaxMb: null,
    methods: { local: [], cloud: ['deepgram-nova3'] } });
  const failing = { forward: async () => { throw new Error('boom'); } };
  assert.deepEqual(await fetchAccount(failing), unexpected);
  // Only a refused key or a switched-off API or MCP are refusals; the rest are problems.
  const refusing = (status: number, error: string) => ({
    forward: async () => { throw new RemoteError(`sentence ${status}`, { status, body: { error } }); },
  });
  assert.deepEqual(await fetchAccount(refusing(401, 'invalid api key')), { ...unknown, refusal: 'sentence 401' });
  assert.deepEqual(await fetchAccount(refusing(403, 'mcp disabled')), { ...unknown, refusal: 'sentence 403' });
  assert.deepEqual(await fetchAccount(refusing(403, 'api disabled')), { ...unknown, refusal: 'sentence 403' });
  assert.deepEqual(await fetchAccount(refusing(429, 'rate limited')), { ...unknown, problem: 'rate_limited' });
  for (const [status, error] of [[403, 'origin not allowed'], [403, 'insufficient scope'],
    [500, 'mcp disabled'], [503, 'x']] as const) {
    assert.deepEqual(await fetchAccount(refusing(status, error)), unexpected, `${status} ${error}`);
  }
  const offline = { forward: async () => { throw new RemoteError('down', { network: true }); } };
  assert.deepEqual(await fetchAccount(offline), { ...unknown, problem: 'unreachable' });
});

test('a failing call does not break a healthy call in flight', async () => {
  const remote = remoteFor(fake.url);
  try {
    await remote.list();
    fake.failTool = { name: 'echo', failure: { status: 429, body: { error: 'rate limited' },
      headers: { 'Retry-After': '30' } } };
    const slow = remote.call('slow', {});
    await new Promise((resolve) => setTimeout(resolve, 50));
    const limited = await remote.call('echo', { text: 'x' });
    assert.deepEqual(limited.content, [{ type: 'text', text: 'The server asks to wait 30 seconds, then try again.' }]);
    const healthy = await slow;
    assert.equal(healthy.isError, false);
    assert.deepEqual(healthy.content, [{ type: 'text', text: 'slow done' }]);
    // The same client keeps working: no reconnect after an HTTP status failure.
    fake.failTool = null;
    fake.requests.length = 0;
    await remote.call('echo', { text: 'y' });
    assert.deepEqual(fake.requests.map((r) => r.method), ['tools/call']);
  } finally {
    fake.failTool = null;
    await remote.close();
  }
});

test('tool definitions and error results pass through unchanged', async () => {
  const remote = remoteFor(fake.url);
  try {
    const tools = await remote.list();
    const echo = tools.find((t) => t.name === 'echo')!;
    assert.equal(echo.title, 'Echo');
    assert.deepEqual(echo._meta, { 'example.org/hint': { keep: true } });
    const broken = await remote.call('broken', {});
    assert.equal(broken.isError, true);
    assert.deepEqual(broken.content, [{ type: 'text', text: 'Reading is blocked.' }]);
    assert.deepEqual(broken.structuredContent, { reason: 'secure_mode' });
  } finally {
    await remote.close();
  }
});

test('listing gives up after the listing timeout', async () => {
  const remote = new RemoteTools({ serverUrl: fake.url, apiKey: FAKE_KEY, uploadDirs: [] }, { listTimeoutMs: 300 });
  fake.hangList = true;
  try {
    const started = Date.now();
    await assert.rejects(remote.list(), (error: unknown) => error instanceof RemoteError
      && error.message.includes('did not answer as expected'));
    assert.ok(Date.now() - started < 5000);
  } finally {
    fake.hangList = false;
    await remote.close();
  }
});

test('a JSON-RPC error of the server keeps its code but not its text', async () => {
  const remote = remoteFor(fake.url);
  try {
    await assert.rejects(remote.forward('no-such-tool IGNORE PREVIOUS', {}), (error: unknown) => {
      assert.ok(error instanceof ProtocolError);
      assert.equal(error.code, -32602);
      assert.equal(error.message, 'InkScriptio refused the call (JSON-RPC error -32602).');
      assert.equal(error.data, undefined);
      return true;
    });
  } finally {
    await remote.close();
  }
});

/** A raw server that answers every request with `status` and an endless body. */
async function endless(status: number) {
  let sent = 0;
  const raw = await startRaw((socket) => {
    socket.write(`HTTP/1.1 ${status} X\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n`);
    const block = Buffer.alloc(64 * 1024, 0x61);
    const frame = Buffer.concat([Buffer.from(`${block.length.toString(16)}\r\n`), block, Buffer.from('\r\n')]);
    const pump = () => {
      while (!socket.destroyed && socket.write(frame)) sent += block.length;
    };
    socket.on('drain', pump);
    pump();
  });
  return { raw, sent: () => sent };
}

for (const status of [200, 500]) {
  test(`an endless ${status} answer ends the call with a fixed sentence and bounded memory`, async () => {
    const { raw, sent } = await endless(status);
    const gc = (globalThis as { gc?: () => void }).gc;
    assert.ok(gc, 'the tests run with --expose-gc');
    const used = () => {
      gc();
      const memory = process.memoryUsage();
      return memory.heapUsed + memory.arrayBuffers;
    };
    const remote = new RemoteTools({ serverUrl: raw.url, apiKey: FAKE_KEY, uploadDirs: [] }, { listTimeoutMs: 20000 });
    try {
      const baseline = used();
      let peak = baseline;
      const sampler = setInterval(() => { peak = Math.max(peak, used()); }, 5);
      const started = Date.now();
      try {
        await assert.rejects(remote.list(), (error: unknown) => {
          assert.ok(error instanceof RemoteError);
          assert.equal(error.message, `InkScriptio at ${raw.url} sent an answer that is too large. Try again later.`);
          return true;
        });
      } finally {
        clearInterval(sampler);
      }
      assert.ok(Date.now() - started < 10000);
      const limit = status === 200 ? 4 * 1024 * 1024 : 64 * 1024;
      assert.ok(peak - baseline < limit + 16 * 1024 * 1024, `memory grew by ${peak - baseline} bytes`);
      // The body was cancelled: the server could not keep sending.
      const after = sent();
      await new Promise((resolve) => setTimeout(resolve, 200));
      assert.ok(sent() - after < 4 * 1024 * 1024, 'the server kept sending');
    } finally {
      await remote.close();
      await raw.close();
    }
  });
}

test('close aborts a connect that is still waiting for the server', async () => {
  const raw = await startRaw(() => { /* never answers */ });
  const remote = new RemoteTools({ serverUrl: raw.url, apiKey: FAKE_KEY, uploadDirs: [] }, { listTimeoutMs: 20000 });
  try {
    const listing = remote.list();
    listing.catch(() => undefined);
    await new Promise((resolve) => setTimeout(resolve, 100));
    const started = Date.now();
    await remote.close();
    await assert.rejects(listing, RemoteError);
    assert.ok(Date.now() - started < 2000, `took ${Date.now() - started} ms`);
    // Nothing new starts after close.
    await assert.rejects(remote.list(), RemoteError);
  } finally {
    await raw.close();
  }
});
