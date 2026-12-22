// Bundle src/main.ts into one file, dist/server.mjs, with the version stamped in,
// and collect the licence notices of the bundled packages into
// dist/THIRD_PARTY_LICENSES.txt (dist/metafile.json lists what was bundled).
import { writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';
import { thirdPartyNotices } from './licenses.mjs';
import { resolveVersion } from './version.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const version = resolveVersion();

const result = await build({
  absWorkingDir: ROOT,
  entryPoints: ['src/main.ts'],
  outfile: 'dist/server.mjs',
  bundle: true,
  platform: 'node',
  target: 'node20',
  format: 'esm',
  metafile: true,
  define: { 'process.env.INK_DESKTOP_VERSION': JSON.stringify(version) },
  logLevel: 'warning',
});
writeFileSync(path.join(ROOT, 'dist', 'metafile.json'), `${JSON.stringify(result.metafile, null, 2)}\n`);
writeFileSync(path.join(ROOT, 'dist', 'THIRD_PARTY_LICENSES.txt'), thirdPartyNotices(result.metafile, ROOT));
process.stderr.write(`built dist/server.mjs (version ${version}) and dist/THIRD_PARTY_LICENSES.txt\n`);
