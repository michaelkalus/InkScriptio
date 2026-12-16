// Licence notices of the third-party packages esbuild put into dist/server.mjs,
// collected from node_modules by the metafile inputs. A bundled package without a
// licence file stops the build: the bundle must not ship code without its notice.
import { readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';

const NOTICE_FILE = /^(licen[cs]e|notice|copying)(\.(md|txt|markdown))?$/i;
const RULE = '='.repeat(78);

/** Package directories (relative to root, `/`-separated) of the bundled node_modules inputs. */
export function bundledPackageDirs(metafile) {
  const dirs = new Set();
  for (const input of Object.keys(metafile.inputs)) {
    const parts = input.split('/');
    const at = parts.lastIndexOf('node_modules');
    if (at < 0) continue;
    const length = parts[at + 1].startsWith('@') ? 3 : 2;
    dirs.add(parts.slice(0, at + length).join('/'));
  }
  return [...dirs];
}

/** The text of THIRD_PARTY_LICENSES.txt; throws when a package has no licence file. */
export function thirdPartyNotices(metafile, root) {
  const packages = bundledPackageDirs(metafile).map((dir) => {
    const absolute = path.join(root, dir);
    const pkg = JSON.parse(readFileSync(path.join(absolute, 'package.json'), 'utf8'));
    const files = readdirSync(absolute).filter((name) => NOTICE_FILE.test(name)).sort();
    if (files.length === 0) throw new Error(`no licence file in bundled package ${pkg.name}`);
    return { name: pkg.name, version: pkg.version, license: pkg.license ?? 'see the text below', absolute, files };
  });
  // Ordered by name, then version, so the file does not depend on the file system.
  packages.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : a.version < b.version ? -1 : 1));
  const parts = [
    'Third-party software bundled into dist/server.mjs of the InkScriptio Claude Desktop',
    'extension, with the licence notices of each package.',
    '',
  ];
  for (const item of packages) {
    parts.push(RULE, `Package: ${item.name} ${item.version}`, `License: ${item.license}`, '');
    for (const file of item.files) {
      parts.push(`--- ${file} ---`, readFileSync(path.join(item.absolute, file), 'utf8').trimEnd(), '');
    }
  }
  return `${parts.join('\n')}\n`;
}
