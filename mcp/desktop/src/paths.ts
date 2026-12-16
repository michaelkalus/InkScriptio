// Gate for local files the model asks to upload. The path may come from injected
// instructions, so only regular media files below a folder the user allowed are
// opened. Everything after the check works on one open handle.
import { constants, promises as fs } from 'node:fs';
import type { FileHandle } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';

export const UPLOAD_REFUSAL_REASONS = [
  'not_absolute',
  'not_found',
  'not_a_file',
  'outside_allowed',
  'not_media',
  'empty',
  'unreadable',
] as const;

export type UploadRefusalReason = typeof UPLOAD_REFUSAL_REASONS[number];

/** The message is the reason code only: never the path or file contents. */
export class UploadRefused extends Error {
  override name = 'UploadRefused';
  readonly reason: UploadRefusalReason;

  constructor(reason: UploadRefusalReason) {
    super(reason);
    this.reason = reason;
  }
}

/** Test seams: run between realpath and the first stat, and between the checks and the open. */
export interface UploadTestHooks {
  afterRealpath?: () => Promise<void>;
  beforeOpen?: () => Promise<void>;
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

/**
 * The lexical pre-check of openUpload. On darwin letter case is ignored too, as
 * the default macOS volume does; the realpath containment check that follows
 * still decides.
 */
function lexicallyInside(child: string, parent: string, platform: string): boolean {
  if (platform === 'darwin') return isInside(child.toLowerCase(), parent.toLowerCase(), platform);
  return isInside(child, parent, platform);
}

// Kilobits per second by bitrate index 1..14 (index 0 is free format, 15 is invalid).
const MPEG_BITRATES = {
  v1l1: [32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448],
  v1l2: [32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384],
  v1l3: [32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
  v2l1: [32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256],
  v2l23: [8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
};
// Hz by sample rate index 0..2, keyed by the version bits (0 = 2.5, 2 = 2, 3 = 1).
const MPEG_SAMPLE_RATES: Record<number, number[]> = {
  0: [11025, 12000, 8000],
  2: [22050, 24000, 16000],
  3: [44100, 48000, 32000],
};

interface MpegFrame {
  version: number;
  layer: number;
  length: number;
}

/** A valid 4-byte MPEG audio frame header at `offset`, or null. */
function mpegFrame(head: Buffer, offset: number): MpegFrame | null {
  if (head.length < offset + 4) return null;
  const b1 = head[offset + 1];
  const b2 = head[offset + 2];
  if (head[offset] !== 0xff || (b1 & 0xe0) !== 0xe0) return null;
  const version = (b1 >> 3) & 3; // 1 is reserved
  const layer = (b1 >> 1) & 3; // 0 is reserved; 3 = I, 2 = II, 1 = III
  const bitrateIndex = b2 >> 4;
  const rateIndex = (b2 >> 2) & 3;
  const padding = (b2 >> 1) & 1;
  if (version === 1 || layer === 0 || bitrateIndex === 0 || bitrateIndex === 15 || rateIndex === 3) return null;
  const v1 = version === 3;
  let table: number[];
  if (layer === 3) table = v1 ? MPEG_BITRATES.v1l1 : MPEG_BITRATES.v2l1;
  else if (v1) table = layer === 2 ? MPEG_BITRATES.v1l2 : MPEG_BITRATES.v1l3;
  else table = MPEG_BITRATES.v2l23;
  const bitrate = table[bitrateIndex - 1] * 1000;
  const sampleRate = MPEG_SAMPLE_RATES[version][rateIndex];
  let length: number;
  if (layer === 3) length = (Math.floor((12 * bitrate) / sampleRate) + padding) * 4;
  else if (layer === 1 && !v1) length = Math.floor((72 * bitrate) / sampleRate) + padding;
  else length = Math.floor((144 * bitrate) / sampleRate) + padding;
  return { version, layer, length };
}

/** Two consecutive frames: one 0xFF byte pair alone matches too much (UTF-16LE text). */
function isMpegAudio(head: Buffer): boolean {
  const first = mpegFrame(head, 0);
  if (!first) return false;
  const second = mpegFrame(head, first.length);
  return second !== null && second.version === first.version && second.layer === first.layer;
}

/**
 * Length of a valid ADTS (raw AAC) frame at `offset`, or null: 12 sync bits, layer
 * 00, a defined sampling index and a frame length that holds at least the header.
 */
function adtsFrame(head: Buffer, offset: number): number | null {
  if (head.length < offset + 7) return null;
  if (head[offset] !== 0xff || (head[offset + 1] & 0xf6) !== 0xf0) return null;
  if (((head[offset + 2] >> 2) & 0x0f) > 12) return null;
  const headerLength = (head[offset + 1] & 0x01) === 1 ? 7 : 9;
  const length = ((head[offset + 3] & 0x03) << 11) | (head[offset + 4] << 3) | (head[offset + 5] >> 5);
  return length >= headerLength ? length : null;
}

/** Two consecutive ADTS frames, for the same reason as isMpegAudio. */
function isAdts(head: Buffer): boolean {
  const first = adtsFrame(head, 0);
  return first !== null && adtsFrame(head, first) !== null;
}

// Major brands of audio and video ISO media files; image brands (heic, avif, crx, jp2) are not listed.
const FTYP_BRANDS = new Set(['isom', 'iso2', 'iso3', 'iso4', 'iso5', 'iso6', 'iso7', 'iso8', 'iso9', 'mp41',
  'mp42', 'avc1', 'M4A ', 'M4B ', 'M4V ', 'f4v ', 'f4a ', 'qt  ', 'dash', 'mmp4', 'MSNV', 'XAVC']);

function isIsoMedia(head: Buffer): boolean {
  if (head.length < 12 || head.toString('latin1', 4, 8) !== 'ftyp') return false;
  const brand = head.toString('latin1', 8, 12);
  return FTYP_BRANDS.has(brand) || brand.startsWith('3gp') || brand.startsWith('3g2');
}

/** ID3v2 header: version 2..4, revision not 0xFF, no undefined flags, syncsafe size. */
function isId3(head: Buffer): boolean {
  if (head.length < 10 || head.toString('latin1', 0, 3) !== 'ID3') return false;
  if (head[3] < 2 || head[3] > 4 || head[4] === 0xff || (head[5] & 0x0f) !== 0) return false;
  return head.subarray(6, 10).every((byte) => byte < 0x80);
}

function looksLikeMedia(head: Buffer): boolean {
  const ascii = (start: number, text: string): boolean =>
    head.length >= start + text.length && head.toString('latin1', start, start + text.length) === text;
  if (ascii(0, 'RIFF') && (ascii(8, 'WAVE') || ascii(8, 'AVI '))) return true;
  if (isId3(head) || isMpegAudio(head) || isAdts(head) || isIsoMedia(head)) return true;
  if (ascii(0, 'OggS') || ascii(0, 'fLaC')) return true;
  if (head.length >= 4 && head[0] === 0x1a && head[1] === 0x45 && head[2] === 0xdf && head[3] === 0xa3) return true;
  return false;
}

interface AllowedDirs {
  /** Configured folders as spelled (home expanded), absolute and existing. */
  raw: string[];
  /** Their resolved paths. */
  real: string[];
}

async function allowedFolders(allowedDirs: unknown, platform: string): Promise<AllowedDirs> {
  const dirs: AllowedDirs = { raw: [], real: [] };
  if (!Array.isArray(allowedDirs)) return dirs;
  for (const dir of allowedDirs) {
    if (typeof dir !== 'string') continue;
    const expanded = expandHome(dir, platform);
    if (!pathApi(platform).isAbsolute(expanded)) continue;
    try {
      dirs.real.push(await fs.realpath(expanded));
      dirs.raw.push(expanded);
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

function lookupRefusal(error: unknown): UploadRefused {
  const code = (error as NodeJS.ErrnoException | undefined)?.code;
  return new UploadRefused(code === 'ENOENT' || code === 'ENOTDIR' || code === 'ELOOP' ? 'not_found' : 'unreadable');
}

/**
 * The opened file must still be the one at `realPath` inside an allowed folder.
 * On linux /proc maps the descriptor to its path. On macOS and Windows a residual
 * race remains for an attacker with concurrent write access to the allowed folder
 * (no fd-to-path mapping from Node).
 */
async function stillInside(handle: FileHandle, realPath: string, dirs: string[], platform: string,
  opened: { dev: bigint; ino: bigint }): Promise<boolean> {
  if ((await fs.realpath(realPath)) !== realPath) return false;
  const fresh = await fs.stat(realPath, { bigint: true });
  if (fresh.dev !== opened.dev || fresh.ino !== opened.ino) return false;
  if (process.platform === 'linux') {
    let fdPath: string | null = null;
    try {
      fdPath = await fs.readlink(`/proc/self/fd/${handle.fd}`);
    } catch {
      // No /proc: rely on the checks above.
    }
    if (fdPath !== null && !dirs.some((dir) => isInside(fdPath, dir, platform))) return false;
  }
  return true;
}

/**
 * Open a file the model named for upload, or throw UploadRefused. On success the
 * caller owns the handle: it hashes and streams from it and closes it.
 */
export async function openUpload(
  input: string,
  allowedDirs: string[],
  platform: string = process.platform,
  hooks: UploadTestHooks = {},
): Promise<OpenedUpload> {
  if (typeof input !== 'string') throw new UploadRefused('not_absolute');
  const api = pathApi(platform);
  const expanded = expandHome(input, platform);
  if (!expanded || !api.isAbsolute(expanded)) throw new UploadRefused('not_absolute');

  // A path that is not even spelled inside an allowed folder is refused before the
  // file system is asked: no existence oracle outside the folders, and no lookup of
  // a network path (on Windows that could send the user's credentials).
  const allowed = await allowedFolders(allowedDirs, platform);
  const dirs = allowed.real;
  if (![...allowed.raw, ...dirs].some((dir) => lexicallyInside(expanded, dir, platform))) {
    throw new UploadRefused('outside_allowed');
  }

  let realPath: string;
  try {
    realPath = await fs.realpath(expanded);
  } catch (error) {
    throw lookupRefusal(error);
  }
  if (hooks.afterRealpath) await hooks.afterRealpath();

  // Stat before the containment check, so every later comparison refers to this lookup.
  let checked;
  try {
    checked = await fs.stat(realPath, { bigint: true });
  } catch (error) {
    throw lookupRefusal(error);
  }

  if (!dirs.some((dir) => isInside(realPath, dir, platform))) throw new UploadRefused('outside_allowed');
  if (!checked.isFile()) throw new UploadRefused('not_a_file');

  if (hooks.beforeOpen) await hooks.beforeOpen();

  let handle: FileHandle;
  try {
    handle = await fs.open(realPath, openFlags());
  } catch (error) {
    const code = (error as NodeJS.ErrnoException).code;
    if (code === 'ELOOP') throw new UploadRefused('outside_allowed');
    throw new UploadRefused(code === 'ENOENT' ? 'not_found' : 'unreadable');
  }

  try {
    const opened = await handle.stat({ bigint: true });
    if (opened.dev !== checked.dev || opened.ino !== checked.ino) throw new UploadRefused('outside_allowed');
    if (!opened.isFile()) throw new UploadRefused('not_a_file');
    let inside = false;
    try {
      inside = await stillInside(handle, realPath, dirs, platform, opened);
    } catch {
      inside = false;
    }
    if (!inside) throw new UploadRefused('outside_allowed');
    if (opened.size === 0n) throw new UploadRefused('empty');

    const head = Buffer.alloc(HEAD_BYTES);
    const { bytesRead } = await handle.read(head, 0, HEAD_BYTES, 0);
    if (!looksLikeMedia(head.subarray(0, bytesRead))) throw new UploadRefused('not_media');

    return { handle, realPath, size: Number(opened.size), name: api.basename(realPath) };
  } catch (error) {
    await handle.close().catch(() => undefined);
    if (error instanceof UploadRefused) throw error;
    throw new UploadRefused('unreadable');
  }
}
