import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';

import { ConfigError, insecureWarning, loadConfig, UPLOADS_DISABLED, uploadsDisabledWarning } from '../src/config.ts';

const KEY = 'ink_test_FAKEKEY_do_not_use';

test('config normalizes trailing slash, /mcp suffix and key whitespace', () => {
  const cases: Array<[string, string]> = [
    ['https://inkscriptio.example', 'https://inkscriptio.example'],
    ['https://inkscriptio.example/', 'https://inkscriptio.example'],
    ['https://inkscriptio.example/mcp', 'https://inkscriptio.example'],
    ['https://inkscriptio.example/mcp/', 'https://inkscriptio.example'],
    ['https://inkscriptio.example/api/v1', 'https://inkscriptio.example'],
    ['https://inkscriptio.example/api/v1/', 'https://inkscriptio.example'],
    ['  http://127.0.0.1:8140/sub/mcp  ', 'http://127.0.0.1:8140/sub'],
    ['HTTPS://InkScriptio.Example//', 'https://inkscriptio.example'],
  ];
  for (const [input, expected] of cases) {
    const config = loadConfig({ INK_SERVER: input, INK_API_KEY: KEY });
    assert.equal(config.serverUrl, expected, input);
  }
  const config = loadConfig({ INK_SERVER: 'https://inkscriptio.example', INK_API_KEY: `  ${KEY}\n` });
  assert.equal(config.apiKey, KEY);
});

test('config rejects non-http address', () => {
  for (const address of ['ftp://inkscriptio.example', 'inkscriptio.example', 'file:///etc/passwd',
    'javascript:alert(1)', '']) {
    assert.throws(() => loadConfig({ INK_SERVER: address, INK_API_KEY: KEY }),
      (error: unknown) => error instanceof ConfigError && error.message.includes('INK_SERVER'),
      address);
  }
});

test('config rejects a missing key and names the setting', () => {
  for (const key of [undefined, '', '   ']) {
    assert.throws(() => loadConfig({ INK_SERVER: 'https://inkscriptio.example', INK_API_KEY: key }),
      (error: unknown) => error instanceof ConfigError && error.message.includes('INK_API_KEY'));
  }
});

test('config reads upload folders from arguments, else from INK_UPLOAD_DIRS', () => {
  const env = { INK_SERVER: 'https://inkscriptio.example', INK_API_KEY: KEY };
  const fromArgs = loadConfig(env, ['/Users/a/Downloads', ' /Users/a/Music ', '']);
  assert.deepEqual(fromArgs.uploadDirs, ['/Users/a/Downloads', '/Users/a/Music']);

  const joined = ['/Users/a/Downloads', '/Users/a/Music'].join(path.delimiter);
  const fromEnv = loadConfig({ ...env, INK_UPLOAD_DIRS: joined });
  assert.deepEqual(fromEnv.uploadDirs, ['/Users/a/Downloads', '/Users/a/Music']);

  // An unsubstituted manifest placeholder means "nothing chosen", not a folder.
  const placeholder = loadConfig({ ...env, INK_UPLOAD_DIRS: '${user_config.upload_dirs}' },
    ['${user_config.upload_dirs}']);
  assert.deepEqual(placeholder.uploadDirs, []);
});

test('a literal ${HOME} or ~ at the start of a folder is the home directory', () => {
  const env = { INK_SERVER: 'https://inkscriptio.example', INK_API_KEY: KEY };
  const home = os.homedir();
  const config = loadConfig(env, ['${HOME}/Downloads', '${HOME}', '~/Desktop', '~']);
  assert.deepEqual(config.uploadDirs,
    [`${home}/Downloads`, home, `${home}/Desktop`, home]);
});

test('${HOME} and ~ expand only as a whole leading segment', () => {
  const env = { INK_SERVER: 'https://inkscriptio.example', INK_API_KEY: KEY };
  const home = os.homedir();
  const config = loadConfig(env, ['${HOME}x/Music', '~x/Music', '${HOME}\\Music', '~\\Music']);
  assert.deepEqual(config.uploadDirs, ['~x/Music', `${home}\\Music`, `${home}\\Music`]);
});

test('an empty home directory drops the folders that need it',
  { skip: process.platform === 'win32' }, () => {
    const env = { INK_SERVER: 'https://inkscriptio.example', INK_API_KEY: KEY };
    const saved = process.env.HOME;
    process.env.HOME = '';
    try {
      assert.equal(os.homedir(), '');
      const config = loadConfig(env, ['${HOME}/Downloads', '~/Desktop', '~', '${HOME}', '/srv/rec']);
      assert.deepEqual(config.uploadDirs, ['/srv/rec']);
    } finally {
      process.env.HOME = saved;
    }
  });

test('a folder with any other placeholder left in it is dropped', () => {
  const env = { INK_SERVER: 'https://inkscriptio.example', INK_API_KEY: KEY };
  const literal = loadConfig(env, ['${user_config.upload_dirs}']);
  assert.deepEqual(literal.uploadDirs, []);
  const mixed = loadConfig(env, ['${HOME}/Music', '${DOWNLOADS}', '/data/${USER}/x', '/srv/rec',
    'a/${HOME}/b', '~other/x']);
  assert.deepEqual(mixed.uploadDirs, [`${os.homedir()}/Music`, '/srv/rec', '~other/x']);
});

test('uploads are reported disabled when no chosen folder exists', () => {
  const missing = path.join(os.tmpdir(), 'ink-config-test-missing-folder');
  assert.equal(uploadsDisabledWarning([]), UPLOADS_DISABLED);
  assert.equal(uploadsDisabledWarning([missing]), UPLOADS_DISABLED);
  assert.doesNotMatch(UPLOADS_DISABLED, /[\\/]/);
  // The same rule as the upload gate: an absolute folder that resolves.
  assert.equal(uploadsDisabledWarning(['.']), UPLOADS_DISABLED);
  const dir = mkdtempSync(path.join(os.tmpdir(), 'ink-config-test-'));
  try {
    assert.equal(uploadsDisabledWarning([missing, dir]), null);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('plain http to a host other than loopback gets one warning', () => {
  for (const url of ['https://inkscriptio.example', 'http://127.0.0.1:8140', 'http://localhost:8000',
    'http://[::1]:8000', 'http://127.8.9.10']) {
    assert.equal(insecureWarning(url), null, url);
  }
  assert.equal(insecureWarning('http://192.0.2.10:8888/sub'),
    'The address http://192.0.2.10:8888 uses plain http: the API key is sent unencrypted. '
    + 'Use https where possible.');
});
