// The bundle ships third-party code: its licence notices must ship with it.
// Reads what `npm run build` (run before the tests) left in dist/.
import assert from 'node:assert/strict';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

const DIST = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'dist');

/** Package names of every node_modules input esbuild put into the bundle. */
function bundled(metafile: { inputs: Record<string, unknown> }): string[] {
  const names = new Set<string>();
  for (const input of Object.keys(metafile.inputs)) {
    const parts = input.split('/');
    const at = parts.lastIndexOf('node_modules');
    if (at < 0) continue;
    const first = parts[at + 1];
    names.add(first.startsWith('@') ? `${first}/${parts[at + 2]}` : first);
  }
  return [...names].sort();
}

test('THIRD_PARTY_LICENSES.txt names every bundled package with its licence text', async () => {
  const metafile = JSON.parse(await readFile(path.join(DIST, 'metafile.json'), 'utf8'));
  const notices = await readFile(path.join(DIST, 'THIRD_PARTY_LICENSES.txt'), 'utf8');
  const names = bundled(metafile);
  assert.ok(names.length > 0, 'the bundle holds third-party packages');
  assert.ok(names.includes('@modelcontextprotocol/server'));
  const headers = notices.split('\n').filter((line) => line.startsWith('Package: '));
  assert.deepEqual(headers.map((line) => line.slice('Package: '.length).replace(/ [^ ]+$/, '')), names);
  for (const block of notices.split(/^={10,}$/m).slice(1)) {
    assert.ok(block.trim().split('\n').length > 3, `a licence text follows: ${block.slice(0, 80)}`);
  }
});

test('a bundled package without a licence file stops the build', async () => {
  const script = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'scripts', 'licenses.mjs');
  const { thirdPartyNotices } = await import(pathToFileURL(script).href);
  const root = await mkdtemp(path.join(os.tmpdir(), 'ink-licenses-'));
  try {
    for (const [name, licence] of [['with-licence', true], ['@scope/bare', false]] as const) {
      const dir = path.join(root, 'node_modules', name);
      await mkdir(dir, { recursive: true });
      await writeFile(path.join(dir, 'package.json'), JSON.stringify({ name, version: '1.0.0', license: 'MIT' }));
      if (licence) await writeFile(path.join(dir, 'LICENSE'), 'MIT License\n\nCopyright\n\nText\n');
    }
    const inputs = (...names: string[]) => ({
      inputs: Object.fromEntries(names.map((name) => [`node_modules/${name}/index.js`, {}])),
    });
    const text: string = thirdPartyNotices(inputs('with-licence'), root);
    assert.match(text, /^Package: with-licence 1\.0\.0$/m);
    assert.throws(() => thirdPartyNotices(inputs('with-licence', '@scope/bare'), root), /@scope\/bare/);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});
