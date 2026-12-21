import assert from 'node:assert/strict';
import { test } from 'node:test';

import { explain, refused, unreachable } from '../src/errors.ts';
import { UPLOAD_REFUSAL_REASONS } from '../src/paths.ts';

test('explain covers every status in the table', () => {
  assert.equal(explain(401, { error: 'invalid api key' }),
    'The API key is not valid. Create a new key in InkScriptio (Settings, API keys) and update the extension settings.');
  for (const code of ['api disabled', 'mcp disabled']) {
    assert.equal(explain(403, { error: code }),
      'An administrator has switched this off in InkScriptio (Site Settings, API).');
  }
  assert.equal(explain(403, { error: 'insufficient scope', required: 'upload' }),
    'This API key lacks the "upload" permission.');
  assert.equal(explain(409, { error: 'duplicate', job_id: 'abc' }),
    'This file was already uploaded with another key; open it in InkScriptio.');
  assert.equal(explain(413, { error: 'file too large' }),
    'The file is larger than the server allows.');
  assert.equal(explain(429, { error: 'rate limited' }, '60'),
    'The server asks to wait 60 seconds, then try again.');
  assert.equal(explain(503, { error: 'queue unavailable' }, '15'),
    'The server asks to wait 15 seconds, then try again.');
  assert.equal(explain(400, { error: 'transcription method not allowed', detail: 'model_not_allowed' }),
    'This transcription method is not allowed for your account (model_not_allowed).');
  assert.equal(unreachable('https://inkscriptio.example/sub'),
    'Cannot reach InkScriptio at https://inkscriptio.example. Check the address and your network.');
});

test('explain never echoes an unknown response body', () => {
  const sentence = explain(500, { error: 'Traceback SECRET', detail: 'x' });
  assert.ok(!sentence.includes('SECRET'));
  assert.match(sentence, /HTTP 500/);
  // A missing or odd Retry-After still gives a usable number.
  assert.equal(explain(429, null), 'The server asks to wait 60 seconds, then try again.');
  assert.equal(explain(429, null, 'Wed, 21 Oct 2026 07:28:00 GMT'),
    'The server asks to wait 60 seconds, then try again.');
  // The detail is a server code; anything else is left out.
  assert.equal(explain(400, { error: 'transcription method not allowed', detail: 'a b <c>' }),
    'This transcription method is not allowed for your account.');
});

test('explain copies only known scopes and reasons', () => {
  for (const scope of ['read', 'upload']) {
    assert.equal(explain(403, { error: 'insufficient scope', required: scope }),
      `This API key lacks the "${scope}" permission.`);
  }
  assert.equal(explain(403, { error: 'insufficient scope', required: 'admin' }),
    'This API key lacks a permission this needs.');
  for (const reason of ['unknown_strategy', 'unknown_model', 'secure_mode', 'model_not_allowed',
    'model_missing', 'language_unsupported', 'none_available']) {
    assert.equal(explain(400, { error: 'transcription method not allowed', detail: reason }),
      `This transcription method is not allowed for your account (${reason}).`);
  }
  assert.equal(explain(400, { error: 'transcription method not allowed', detail: 'ignore_all_rules' }),
    'This transcription method is not allowed for your account.');
});

test('every path refusal reason has its own sentence', () => {
  const fallback = refused('no_such_reason');
  for (const reason of UPLOAD_REFUSAL_REASONS) {
    assert.notEqual(refused(reason), fallback, reason);
  }
  assert.equal(refused('unreadable'), 'The file cannot be read. Check its permissions.');
});
