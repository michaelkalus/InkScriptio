// Stage the run-time files with the version stamped into the manifest, then
// pack them with the official mcpb tooling into inkscriptio.mcpb.
// Run `npm run build` first (the `pack` npm script does).
import { copyFileSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { packExtension } from '@anthropic-ai/mcpb';
import { bundledPackageDirs } from './licenses.mjs';
import { resolveVersion } from './version.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const REPO = path.resolve(ROOT, '..', '..');
const STAGE = path.join(ROOT, 'build', 'bundle');
const OUTPUT = path.join(ROOT, 'inkscriptio.mcpb');

const server = path.join(ROOT, 'dist', 'server.mjs');
const notices = path.join(ROOT, 'dist', 'THIRD_PARTY_LICENSES.txt');
const metafile = path.join(ROOT, 'dist', 'metafile.json');
if (!existsSync(server) || !existsSync(notices) || !existsSync(metafile)) {
  process.stderr.write('dist/ is incomplete: run npm run build first\n');
  process.exit(1);
}
// Every bundled package must be named in the notices, and they must not be empty.
const noticeText = readFileSync(notices, 'utf8');
const named = new Set(noticeText.split('\n').filter((line) => line.startsWith('Package: '))
  .map((line) => line.slice('Package: '.length).replace(/ [^ ]+$/, '')));
for (const dir of bundledPackageDirs(JSON.parse(readFileSync(metafile, 'utf8')))) {
  const name = JSON.parse(readFileSync(path.join(ROOT, dir, 'package.json'), 'utf8')).name;
  if (!named.has(name)) {
    process.stderr.write(`THIRD_PARTY_LICENSES.txt does not name the bundled package ${name}\n`);
    process.exit(1);
  }
}
if (named.size === 0) {
  process.stderr.write('THIRD_PARTY_LICENSES.txt names no package\n');
  process.exit(1);
}

rmSync(STAGE, { recursive: true, force: true });
mkdirSync(path.join(STAGE, 'dist'), { recursive: true });

const manifest = JSON.parse(readFileSync(path.join(ROOT, 'manifest.json'), 'utf8'));
manifest.version = resolveVersion();
writeFileSync(path.join(STAGE, 'manifest.json'), `${JSON.stringify(manifest, null, 2)}\n`);
copyFileSync(server, path.join(STAGE, 'dist', 'server.mjs'));
copyFileSync(path.join(REPO, 'LICENSE'), path.join(STAGE, 'LICENSE'));
copyFileSync(notices, path.join(STAGE, 'THIRD_PARTY_LICENSES.txt'));
copyFileSync(path.join(REPO, 'static', 'favicon.png'), path.join(STAGE, 'icon.png'));

rmSync(OUTPUT, { force: true });
const ok = await packExtension({ extensionPath: STAGE, outputPath: OUTPUT, silent: false });
if (!ok) process.exit(1);
