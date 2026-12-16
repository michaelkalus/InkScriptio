// Smoke run of the built bundle without a server and without node_modules:
// start dist/server.js with a fake address and key, send initialize and
// tools/list over stdio and expect the two local tools.
// Usage: node scripts/smoke.mjs [path/to/server.js]
import { spawn } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const serverPath = path.resolve(process.argv[2] ?? path.join(ROOT, 'dist', 'server.js'));
const FAKE_KEY = 'ink_smoke_FAKEKEY_do_not_use';
const EXPECTED = ['upload_recording', 'get_job'];

const child = spawn(process.execPath, [serverPath], {
  env: {
    PATH: process.env.PATH ?? '',
    // Port 9 (discard) on loopback: nothing answers, the server must still list its local tools.
    INK_SERVER: 'http://127.0.0.1:9',
    INK_API_KEY: FAKE_KEY,
  },
  stdio: ['pipe', 'pipe', 'pipe'],
});

let stdout = '';
let everything = '';
const waiting = new Map();
child.stderr.on('data', (chunk) => { everything += chunk; });
child.stdout.on('data', (chunk) => {
  stdout += chunk;
  everything += chunk;
  let index;
  while ((index = stdout.indexOf('\n')) >= 0) {
    const line = stdout.slice(0, index).trim();
    stdout = stdout.slice(index + 1);
    if (!line) continue;
    let frame;
    try {
      frame = JSON.parse(line);
    } catch {
      fail(`stdout carried a line that is not JSON: ${line.slice(0, 80)}`);
    }
    if (frame.jsonrpc !== '2.0') fail('stdout carried a frame that is not JSON-RPC 2.0');
    const resolve = waiting.get(frame.id);
    if (resolve) {
      waiting.delete(frame.id);
      resolve(frame);
    }
  }
});

function fail(message) {
  process.stderr.write(`smoke: FAIL: ${message}\n`);
  child.kill();
  process.exit(1);
}

function request(id, method, params) {
  return new Promise((resolve) => {
    waiting.set(id, resolve);
    child.stdin.write(`${JSON.stringify({ jsonrpc: '2.0', id, method, params })}\n`);
  });
}

const timer = setTimeout(() => fail('no answer within 30 seconds'), 30000);

const init = await request(1, 'initialize', {
  protocolVersion: '2025-06-18',
  capabilities: {},
  clientInfo: { name: 'inkscriptio-smoke', version: '0.0.0' },
});
if (!init.result?.serverInfo?.name) fail('initialize returned no serverInfo');
child.stdin.write(`${JSON.stringify({ jsonrpc: '2.0', method: 'notifications/initialized' })}\n`);

const list = await request(2, 'tools/list', {});
const names = (list.result?.tools ?? []).map((tool) => tool.name);
for (const name of EXPECTED) {
  if (!names.includes(name)) fail(`tools/list lacks ${name} (got: ${names.join(', ') || 'nothing'})`);
}
clearTimeout(timer);
child.stdin.end();
child.kill();

if (everything.includes(FAKE_KEY)) fail('the API key appeared in the output');
process.stdout.write(`smoke: ok on Node ${process.versions.node}: server ${init.result.serverInfo.name} `
  + `${init.result.serverInfo.version}, tools: ${names.join(', ')}\n`);
