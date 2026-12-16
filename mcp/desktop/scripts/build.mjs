// Bundle src/server.ts into one file, dist/server.mjs, with the version stamped in.
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';
import { resolveVersion } from './version.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const version = resolveVersion();

await build({
  absWorkingDir: ROOT,
  entryPoints: ['src/server.ts'],
  outfile: 'dist/server.mjs',
  bundle: true,
  platform: 'node',
  target: 'node20',
  format: 'esm',
  define: { 'process.env.INK_DESKTOP_VERSION': JSON.stringify(version) },
  logLevel: 'warning',
});
process.stderr.write(`built dist/server.mjs (version ${version})\n`);
