import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';

import { log, redact, redactText, registerSecret } from '../src/redact.ts';

const KEY = 'ink_test_FAKEKEY_do_not_use';

afterEach(() => registerSecret(KEY));

test('every occurrence of the key is replaced in text', () => {
  registerSecret(KEY);
  assert.equal(redactText(`a ${KEY} b ${KEY}${KEY}`), 'a [redacted] b [redacted][redacted]');
  assert.equal(redactText('nothing here'), 'nothing here');
});

test('values and property names are replaced at any depth', () => {
  registerSecret(KEY);
  const value = { list: [KEY, { [KEY]: [`x${KEY}`, 1, true, null] }], n: 2, ['__proto__']: KEY };
  const copy = redact(JSON.parse(JSON.stringify(value)));
  assert.ok(!JSON.stringify(copy).includes(KEY));
  assert.deepEqual(copy.list, ['[redacted]', { '[redacted]': ['x[redacted]', 1, true, null] }]);
  assert.equal(copy.n, 2);
});

test('a key shorter than 8 characters is not filtered', () => {
  registerSecret('short');
  assert.equal(redactText('a short word'), 'a short word');
  const value = { short: 'short' };
  assert.equal(redact(value), value);
});

test('stderr lines are filtered too', (t) => {
  registerSecret(KEY);
  const written: string[] = [];
  t.mock.method(process.stderr, 'write', (chunk: string) => { written.push(chunk); return true; });
  log(`the server said ${KEY}`);
  assert.deepEqual(written, ['inkscriptio-desktop: the server said [redacted]\n']);
});
