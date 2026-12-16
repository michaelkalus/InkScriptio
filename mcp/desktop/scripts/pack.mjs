// Stage the run-time files with the version stamped into the manifest, then
// pack them with the official mcpb tooling into inkscriptio.mcpb.
// Run `npm run build` first (the `pack` npm script does).
import { copyFileSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { packExtension } from '@anthropic-ai/mcpb';
import { resolveVersion } from './version.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const REPO = path.resolve(ROOT, '..', '..');
const STAGE = path.join(ROOT, 'build', 'bundle');
const OUTPUT = path.join(ROOT, 'inkscriptio.mcpb');

const server = path.join(ROOT, 'dist', 'server.mjs');
if (!existsSync(server)) {
  process.stderr.write('dist/server.mjs is missing: run npm run build first\n');
  process.exit(1);
}

rmSync(STAGE, { recursive: true, force: true });
mkdirSync(path.join(STAGE, 'dist'), { recursive: true });

const manifest = JSON.parse(readFileSync(path.join(ROOT, 'manifest.json'), 'utf8'));
manifest.version = resolveVersion();
writeFileSync(path.join(STAGE, 'manifest.json'), `${JSON.stringify(manifest, null, 2)}\n`);
copyFileSync(server, path.join(STAGE, 'dist', 'server.mjs'));
copyFileSync(path.join(REPO, 'LICENSE'), path.join(STAGE, 'LICENSE'));
copyFileSync(path.join(REPO, 'static', 'favicon.png'), path.join(STAGE, 'icon.png'));

rmSync(OUTPUT, { force: true });
const ok = await packExtension({ extensionPath: STAGE, outputPath: OUTPUT, silent: false });
if (!ok) process.exit(1);
