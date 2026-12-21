// Version of the extension, resolved like core/version.py and mapped to semver.
//
// Sources in order: APP_VERSION, the VERSION file (substituted by git archive),
// `git describe --tags --always`. Mapping:
//   v0.7.0                -> 0.7.0
//   v0.7.0-108-g532a9982  -> 0.7.1-dev.108+g532a9982 (prerelease of the next patch,
//                            so it sorts after 0.7.0 and before 0.7.1)
//   532a9982 (no tags)    -> 0.0.0-dev+g532a9982
//   anything else         -> 0.0.0-dev
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const FALLBACK = '0.0.0-dev';

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
const SAFE = /^[0-9A-Za-z][0-9A-Za-z._+-]{0,63}$/;
const SEMVER = /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-((?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*)(?:\.(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*))*))?(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$/;
const DESCRIBE = /^(?<tag>.+)-(?<ahead>\d+)-g(?<commit>[0-9a-f]{4,40})$/;
const HEX = /^[0-9a-f]{7,40}$/;

function clean(value) {
  const text = (value ?? '').trim();
  return SAFE.test(text) ? text : '';
}

function rawVersion() {
  const fromEnv = clean(process.env.APP_VERSION);
  if (fromEnv) return fromEnv;
  try {
    const text = readFileSync(path.join(REPO_ROOT, 'VERSION'), 'utf8').trim();
    if (!text.startsWith('$Format')) {
      const fromFile = clean(text);
      if (fromFile) return fromFile;
    }
  } catch {
    // no VERSION file
  }
  try {
    const out = execFileSync('git', ['describe', '--tags', '--always'], {
      cwd: REPO_ROOT, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: 5000,
    });
    return clean(out);
  } catch {
    return '';
  }
}

export function toSemver(raw) {
  const value = clean(raw);
  if (!value) return FALLBACK;
  // A describe string is itself valid semver ("0.7.0-108-g532a9982") but would
  // sort before 0.7.0, so it is recognised first.
  const described = DESCRIBE.exec(value);
  if (described) {
    const tag = described.groups.tag.replace(/^v/, '');
    const match = /^(\d+)\.(\d+)\.(\d+)$/.exec(tag);
    if (match && SEMVER.test(tag)) {
      const next = `${match[1]}.${match[2]}.${Number(match[3]) + 1}`;
      return `${next}-dev.${Number(described.groups.ahead)}+g${described.groups.commit.slice(0, 12)}`;
    }
    return FALLBACK;
  }
  if (HEX.test(value)) return `${FALLBACK}+g${value.slice(0, 12)}`;
  const plain = value.replace(/^v/, '');
  if (SEMVER.test(plain)) return plain;
  return FALLBACK;
}

export function resolveVersion() {
  return toSemver(rawVersion());
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  process.stdout.write(`${resolveVersion()}\n`);
}
