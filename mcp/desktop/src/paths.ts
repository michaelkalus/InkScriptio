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

function normalizeForCompare(value: string, platform: string, foldCase: boolean): string {
  if (platform !== 'win32') {
    return path.posix.normalize(value);
  }
  let result = value.replace(/\//g, '\\');
  if (/^\\\\\?\\UNC\\/i.test(result)) {
    result = `\\\\${result.slice(8)}`;
  } else if (result.startsWith('\\\\?\\')) {
    result = result.slice(4);
  }
  result = path.win32.normalize(result);
  if (foldCase) return result.toLowerCase();
  // Real paths keep their case; only the drive letter may be spelled either way.
  return /^[A-Za-z]:/.test(result) ? result.charAt(0).toUpperCase() + result.slice(1) : result;
}

/**
 * True when `child` equals `parent` or lies below it, compared by whole path
 * segments. On win32 slash direction is ignored and `\\?\` prefixes removed.
 * `foldCase` (the default) also ignores letter case on win32; the final check of
 * two real paths passes false, because realpath returns the case stored on disk
 * on macOS and Windows. POSIX paths are always compared as they are.
 */
export function isInside(child: string, parent: string, platform: string = process.platform,
  options: { foldCase?: boolean } = {}): boolean {
  const api = pathApi(platform);
  const fold = options.foldCase ?? true;
  const parentPath = normalizeForCompare(parent, platform, fold);
  const childPath = normalizeForCompare(child, platform, fold);
  if (platform === 'win32' && !fold) {
    // path.win32.relative ignores letter case itself: compare whole segments exactly.
    const parts = (value: string) => value.split('\\').filter((part, index) => part !== '' || index === 0);
    const parentParts = parts(parentPath);
    const childParts = parts(childPath);
    return childParts.length >= parentParts.length && parentParts.every((part, index) => part === childParts[index]);
  }
  const relative = api.relative(parentPath, childPath);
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

function ascii(head: Buffer, start: number, text: string): boolean {
  return head.length >= start + text.length && head.toString('latin1', start, start + text.length) === text;
}

// Chunks a WAVE file starts with: the format chunk, padding, metadata (BWF bext,
// LIST, id3, cue), fact, and the ds64 of an RF64-style header written as RIFF.
const WAVE_FIRST_CHUNKS = new Set(['fmt ', 'JUNK', 'junk', 'bext', 'LIST', 'fact', 'ds64', 'PAD ', 'id3 ', 'ID3 ', 'cue ']);

/**
 * RIFF WAVE or AVI: a plausible size (a placeholder 0 or 0xFFFFFFFF, written by
 * recorders that never finished, or at least form type plus one chunk header),
 * then the form type and a known first chunk; an AVI starts with its LIST chunk.
 */
function isRiffMedia(head: Buffer): boolean {
  if (!ascii(head, 0, 'RIFF') || head.length < 16) return false;
  const size = head.readUInt32LE(4);
  if (size !== 0 && size !== 0xffffffff && size < 12) return false;
  if (ascii(head, 8, 'WAVE')) return head.length >= 16 && WAVE_FIRST_CHUNKS.has(head.toString('latin1', 12, 16));
  if (ascii(head, 8, 'AVI ')) return ascii(head, 12, 'LIST');
  return false;
}

// Identification packets that open the first Ogg page of a codec.
const OGG_CODECS = [Buffer.from('\x01vorbis', 'latin1'), Buffer.from('OpusHead'), Buffer.from('\x7fFLAC', 'latin1'),
  Buffer.from('Speex   '), Buffer.from('\x80theora', 'latin1')];

/** The length of a valid Ogg page header at `offset` and of its data, or null. */
function oggPage(head: Buffer, offset: number): { header: number; data: number } | null {
  if (!ascii(head, offset, 'OggS') || head.length < offset + 27) return null;
  // Stream structure version 0; header type flags continued (1), first (2), last (4).
  if (head[offset + 4] !== 0 || head[offset + 5] > 7) return null;
  const segments = head[offset + 26];
  if (segments === 0 || head.length < offset + 27 + segments) return null;
  let data = 0;
  for (let index = 0; index < segments; index += 1) data += head[offset + 27 + index];
  return { header: 27 + segments, data };
}

/** An Ogg page whose first packet identifies a codec, or which is followed by a second page. */
function isOgg(head: Buffer): boolean {
  const first = oggPage(head, 0);
  if (!first) return false;
  const packet = head.subarray(first.header);
  if (OGG_CODECS.some((codec) => packet.length >= codec.length && packet.subarray(0, codec.length).equals(codec))) {
    return true;
  }
  return oggPage(head, first.header + first.data) !== null;
}

/** fLaC followed by the mandatory STREAMINFO block (type 0, 34 bytes long). */
function isFlac(head: Buffer): boolean {
  if (!ascii(head, 0, 'fLaC') || head.length < 8) return false;
  return (head[4] & 0x7f) === 0 && head[5] === 0 && head[6] === 0 && head[7] === 34;
}

/** An EBML variable-length integer at `offset`: its length in bytes and value, or null. */
function ebmlVint(head: Buffer, offset: number): { length: number; value: number } | null {
  if (offset >= head.length) return null;
  const first = head[offset];
  let length = 1;
  while (length <= 8 && (first & (0x80 >> (length - 1))) === 0) length += 1;
  if (length > 8 || head.length < offset + length) return null;
  let value = first & (0xff >> length);
  for (let index = 1; index < length; index += 1) value = value * 256 + head[offset + index];
  return { length, value };
}

/** The EBML header of a WebM or Matroska file: its DocType element says which. */
function isMatroska(head: Buffer): boolean {
  if (head.length < 5 || head[0] !== 0x1a || head[1] !== 0x45 || head[2] !== 0xdf || head[3] !== 0xa3) return false;
  const size = ebmlVint(head, 4);
  if (!size) return false;
  const end = Math.min(head.length, 4 + size.length + size.value);
  for (let offset = 4 + size.length; offset + 2 < end; offset += 1) {
    if (head[offset] !== 0x42 || head[offset + 1] !== 0x82) continue;
    const length = ebmlVint(head, offset + 2);
    if (!length) continue;
    const start = offset + 2 + length.length;
    const docType = head.toString('latin1', start, Math.min(end, start + length.value));
    if (docType === 'webm' || docType === 'matroska') return true;
  }
  return false;
}

function looksLikeMedia(head: Buffer): boolean {
  return isRiffMedia(head) || isId3(head) || isMpegAudio(head) || isAdts(head) || isIsoMedia(head)
    || isOgg(head) || isFlac(head) || isMatroska(head);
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

  // Both sides are real paths in the case stored on disk: compared exactly.
  if (!dirs.some((dir) => isInside(realPath, dir, platform, { foldCase: false }))) {
    throw new UploadRefused('outside_allowed');
  }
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
