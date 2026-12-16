// Gate for local files the model asks to upload. The path may come from injected
// instructions, so only regular media files below a folder the user allowed are
// opened. Everything after the check works on one open handle.
import { constants, promises as fs } from 'node:fs';
import type { FileHandle } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';

export type UploadRefusalReason =
  | 'not_absolute'
  | 'not_found'
  | 'not_a_file'
  | 'outside_allowed'
  | 'not_media'
  | 'empty';

/** The message is the reason code only: never the path or file contents. */
export class UploadRefused extends Error {
  override name = 'UploadRefused';
  readonly reason: UploadRefusalReason;

  constructor(reason: UploadRefusalReason) {
    super(reason);
    this.reason = reason;
  }
}

export interface OpenedUpload {
  handle: FileHandle;
  realPath: string;
  size: number;
  name: string;
}

const HEAD_BYTES = 4096;

function pathApi(platform: string): typeof path.posix {
  return platform === 'win32' ? path.win32 : path.posix;
}

/** `~` only as the whole first segment; `~user` is left alone (and then not absolute). */
function expandHome(input: string, platform: string): string {
  if (input === '~') return os.homedir();
  if (input.startsWith('~/') || (platform === 'win32' && input.startsWith('~\\'))) {
    return pathApi(platform).join(os.homedir(), input.slice(2));
  }
  return input;
}

function normalizeForCompare(value: string, platform: string): string {
  if (platform !== 'win32') {
    return path.posix.normalize(value);
  }
  let result = value.replace(/\//g, '\\');
  if (/^\\\\\?\\UNC\\/i.test(result)) {
    result = `\\\\${result.slice(8)}`;
  } else if (result.startsWith('\\\\?\\')) {
    result = result.slice(4);
  }
  return path.win32.normalize(result).toLowerCase();
}

/**
 * True when `child` equals `parent` or lies below it, compared by whole path
 * segments. On win32 case and slash direction are ignored and `\\?\` prefixes
 * removed. Both paths are expected to be resolved already.
 */
export function isInside(child: string, parent: string, platform: string = process.platform): boolean {
  const api = pathApi(platform);
  const relative = api.relative(normalizeForCompare(parent, platform), normalizeForCompare(child, platform));
  if (relative === '') return true;
  if (api.isAbsolute(relative)) return false;
  const first = relative.split(platform === 'win32' ? '\\' : '/')[0];
  return first !== '..';
}

function looksLikeMedia(head: Buffer): boolean {
  const ascii = (start: number, text: string): boolean =>
    head.length >= start + text.length && head.toString('latin1', start, start + text.length) === text;
  if (ascii(0, 'RIFF') && (ascii(8, 'WAVE') || ascii(8, 'AVI '))) return true;
  if (ascii(0, 'ID3')) return true;
  if (head.length >= 2 && head[0] === 0xff && (head[1] & 0xe0) === 0xe0) return true;
  if (ascii(4, 'ftyp')) return true;
  if (ascii(0, 'OggS') || ascii(0, 'fLaC')) return true;
  if (head.length >= 4 && head[0] === 0x1a && head[1] === 0x45 && head[2] === 0xdf && head[3] === 0xa3) return true;
  return false;
}

async function resolvedDirs(allowedDirs: string[], platform: string): Promise<string[]> {
  const dirs: string[] = [];
  for (const dir of allowedDirs) {
    const expanded = expandHome(dir, platform);
    if (!pathApi(platform).isAbsolute(expanded)) continue;
    try {
      dirs.push(await fs.realpath(expanded));
    } catch {
      // A folder that does not exist (any more) matches nothing.
    }
  }
  return dirs;
}

function openFlags(): number {
  // O_NOFOLLOW: a symlink swapped in after the check fails to open.
  // O_NONBLOCK: a FIFO swapped in cannot hang the open. Both are absent on Windows,
  // where the dev/ino comparison below still catches a swap.
  return constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0) | (constants.O_NONBLOCK ?? 0);
}

/**
 * Open a file the model named for upload, or throw UploadRefused. On success the
 * caller owns the handle: it hashes and streams from it and closes it.
 * `afterCheck` runs between the checks on the path and the open (tests only).
 */
export async function openUpload(
  input: string,
  allowedDirs: string[],
  platform: string = process.platform,
  afterCheck?: () => Promise<void>,
): Promise<OpenedUpload> {
  const api = pathApi(platform);
  const expanded = expandHome(input, platform);
  if (!expanded || !api.isAbsolute(expanded)) throw new UploadRefused('not_absolute');

  let realPath: string;
  try {
    realPath = await fs.realpath(expanded);
  } catch {
    throw new UploadRefused('not_found');
  }

  const dirs = await resolvedDirs(allowedDirs, platform);
  if (!dirs.some((dir) => isInside(realPath, dir, platform))) throw new UploadRefused('outside_allowed');

  let checked;
  try {
    checked = await fs.stat(realPath, { bigint: true });
  } catch {
    throw new UploadRefused('not_found');
  }
  if (!checked.isFile()) throw new UploadRefused('not_a_file');

  if (afterCheck) await afterCheck();

  let handle: FileHandle;
  try {
    handle = await fs.open(realPath, openFlags());
  } catch (error) {
    const code = (error as NodeJS.ErrnoException).code;
    throw new UploadRefused(code === 'ENOENT' ? 'not_found' : 'outside_allowed');
  }

  try {
    const opened = await handle.stat({ bigint: true });
    if (opened.dev !== checked.dev || opened.ino !== checked.ino) throw new UploadRefused('outside_allowed');
    if (!opened.isFile()) throw new UploadRefused('not_a_file');
    if (opened.size === 0n) throw new UploadRefused('empty');

    const head = Buffer.alloc(HEAD_BYTES);
    const { bytesRead } = await handle.read(head, 0, HEAD_BYTES, 0);
    if (!looksLikeMedia(head.subarray(0, bytesRead))) throw new UploadRefused('not_media');

    return { handle, realPath, size: Number(opened.size), name: api.basename(realPath) };
  } catch (error) {
    await handle.close().catch(() => undefined);
    if (error instanceof UploadRefused) throw error;
    throw new UploadRefused('not_found');
  }
}
