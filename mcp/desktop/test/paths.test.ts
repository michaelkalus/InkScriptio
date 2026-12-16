import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { promises as fs } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, before, test } from 'node:test';

import { isInside, openUpload, UPLOAD_REFUSAL_REASONS, UploadRefused } from '../src/paths.ts';

// A short WAV header followed by silence: enough for the signature check.
const WAV = Buffer.concat([Buffer.from('RIFF'), Buffer.from([0x24, 0, 0, 0]), Buffer.from('WAVEfmt '),
  Buffer.alloc(32)]);

let root: string; // as os.tmpdir() spells it (on macOS below the /var symlink)
let allowed: string;
let outside: string;

before(async () => {
  root = await fs.mkdtemp(path.join(os.tmpdir(), 'ink-paths-'));
  allowed = path.join(root, 'Down');
  outside = path.join(root, 'elsewhere');
  await fs.mkdir(allowed);
  await fs.mkdir(outside);
});

after(async () => {
  await fs.rm(root, { recursive: true, force: true });
});

async function write(dir: string, name: string, content: Buffer | string): Promise<string> {
  const file = path.join(dir, name);
  await fs.writeFile(file, content);
  return file;
}

async function refused(promise: Promise<unknown>, reason: string): Promise<void> {
  await assert.rejects(promise, (error: unknown) => {
    assert.ok(error instanceof UploadRefused, String(error));
    assert.equal(error.reason, reason);
    return true;
  });
}

test('file inside allowed dir passes', async () => {
  const file = await write(allowed, 'meeting.wav', WAV);
  const upload = await openUpload(file, [allowed]);
  try {
    assert.equal(upload.realPath, await fs.realpath(file));
    assert.equal(upload.size, WAV.length);
    assert.equal(upload.name, 'meeting.wav');
    const { bytesRead } = await upload.handle.read(Buffer.alloc(4), 0, 4, 0);
    assert.equal(bytesRead, 4);
  } finally {
    await upload.handle.close();
  }
});

test('allowed dir given through a symlinked path still matches', async () => {
  const link = path.join(root, 'down-link');
  await fs.symlink(allowed, link);
  const file = await write(allowed, 'via-link.wav', WAV);
  const upload = await openUpload(path.join(link, 'via-link.wav'), [link]);
  await upload.handle.close();
  assert.equal(upload.realPath, await fs.realpath(file));
});

test('relative path refused', async () => {
  await refused(openUpload('meeting.wav', [allowed]), 'not_absolute');
  await refused(openUpload('./Down/meeting.wav', [allowed]), 'not_absolute');
  await refused(openUpload('', [allowed]), 'not_absolute');
  await refused(openUpload('~someone/meeting.wav', [allowed]), 'not_absolute');
});

test('leading tilde expands to the home folder', async () => {
  // Expanded, the path lies inside the home folder: refused as missing, not as relative or outside.
  await refused(openUpload('~/ink-paths-no-such-file-7f3a.wav', [os.homedir()]), 'not_found');
  await refused(openUpload('~/ink-paths-no-such-file-7f3a.wav', [allowed]), 'outside_allowed');
});

test('missing file refused', async () => {
  await refused(openUpload(path.join(allowed, 'missing.wav'), [allowed]), 'not_found');
});

test('sibling dir with the same prefix refused', async () => {
  const downloads = path.join(root, 'Downloads');
  await fs.mkdir(downloads);
  const file = await write(downloads, 'sibling.wav', WAV);
  await refused(openUpload(file, [allowed]), 'outside_allowed');
});

test('no allowed dir, or one that does not exist, refuses everything', async () => {
  const file = await write(allowed, 'nolist.wav', WAV);
  await refused(openUpload(file, []), 'outside_allowed');
  await refused(openUpload(file, [path.join(root, 'does-not-exist')]), 'outside_allowed');
});

test('a path outside every allowed folder is refused before the file system is asked', async () => {
  // Missing or present, the answer is the same: no existence oracle outside the folders.
  await refused(openUpload(path.join(outside, 'no-such-file.wav'), [allowed]), 'outside_allowed');
  await refused(openUpload('/ink-no-such-dir-7f3a/x.wav', [allowed]), 'outside_allowed');
  const present = await write(outside, 'present.wav', WAV);
  await refused(openUpload(present, [allowed]), 'outside_allowed');
  // A lexical escape with .. is outside too.
  await refused(openUpload(path.join(allowed, '..', 'elsewhere', 'missing.wav'), [allowed]), 'outside_allowed');
  // Inside paths keep their reasons.
  await refused(openUpload(path.join(allowed, 'missing-inside.wav'), [allowed]), 'not_found');
});

test('a path through the resolved form of an allowed folder still works', async () => {
  // os.tmpdir() is below a symlink on macOS (/var -> /private/var): the folder is
  // configured as spelled, the file given in its resolved spelling, and the other way round.
  const file = await write(allowed, 'alias.wav', WAV);
  const realAllowed = await fs.realpath(allowed);
  const viaReal = await openUpload(path.join(realAllowed, 'alias.wav'), [allowed]);
  await viaReal.handle.close();
  assert.equal(viaReal.realPath, await fs.realpath(file));
  const resolvedBoth = await openUpload(path.join(realAllowed, 'alias.wav'), [realAllowed]);
  await resolvedBoth.handle.close();
  // The other way round (the folder configured resolved, the file spelled through the
  // symlink) is refused before any lookup: the lexical pre-check knows both spellings
  // of a configured folder but only the one spelling of the path it was given, and it
  // does not ask the file system about a path that is not spelled inside a folder.
  if (realAllowed !== allowed) {
    await refused(openUpload(path.join(allowed, 'alias.wav'), [realAllowed]), 'outside_allowed');
    await refused(openUpload(path.join(allowed, 'alias-missing.wav'), [realAllowed]), 'outside_allowed');
  }
});

/** True when the temp volume ignores letter case (the default on macOS). */
async function caseInsensitiveTemp(): Promise<boolean> {
  try {
    await fs.stat(root.toUpperCase());
    return true;
  } catch {
    return false;
  }
}

test('on darwin a path differing in letter case from an allowed folder is accepted', async (t) => {
  if (process.platform !== 'darwin' || !(await caseInsensitiveTemp())) {
    t.skip('needs macOS with a case-insensitive temp volume');
    return;
  }
  const file = await write(allowed, 'case.wav', WAV);
  const variant = path.join(path.dirname(allowed), path.basename(allowed).toUpperCase(), 'case.wav');
  const upload = await openUpload(variant, [allowed]);
  await upload.handle.close();
  assert.equal(upload.realPath, await fs.realpath(file));
});

test('on win32 an ordinary case-variant path inside an allowed folder is accepted',
  { skip: process.platform !== 'win32' ? 'needs Windows' : false }, async () => {
    // realpath returns the case stored on disk; the exact comparison of the real paths
    // must still accept a path the user typed in another case.
    const file = await write(allowed, 'win-case.wav', WAV);
    const variant = path.join(path.dirname(allowed), path.basename(allowed).toUpperCase(), 'WIN-CASE.WAV');
    const upload = await openUpload(variant, [allowed.toLowerCase()]);
    await upload.handle.close();
    assert.equal(upload.realPath, await fs.realpath(file));
  });

// The darwin rules are simulated with host paths, so the host must have POSIX paths.
test('a case-variant path that is lexically outside is refused without a lookup',
  { skip: process.platform === 'win32' ? 'simulates darwin with host paths; Windows paths are not POSIX' : false },
  async () => {
    // A lookup would answer not_found; the lexical pre-check answers first.
    await refused(openUpload(path.join(root, 'ELSEWHERE', 'missing.wav'), [allowed], 'darwin'), 'outside_allowed');
    await refused(openUpload(path.join(root, 'DOWNLOADS', 'missing.wav'), [allowed], 'darwin'), 'outside_allowed');
  });

test('symlink pointing outside refused', async () => {
  const secret = await write(outside, 'secret.wav', WAV);
  const link = path.join(allowed, 'innocent.wav');
  await fs.symlink(secret, link);
  await refused(openUpload(link, [allowed]), 'outside_allowed');

  const dirLink = path.join(allowed, 'outside-dir');
  await fs.symlink(outside, dirLink);
  await refused(openUpload(path.join(dirLink, 'secret.wav'), [allowed]), 'outside_allowed');
});

test('file replaced by a symlink between check and open is refused', async () => {
  const secret = await write(outside, 'swap-secret.wav', WAV);
  const file = await write(allowed, 'swap.wav', WAV);
  const swap = async (): Promise<void> => {
    await fs.unlink(file);
    await fs.symlink(secret, file);
  };
  await refused(openUpload(file, [allowed], process.platform, { beforeOpen: swap }), 'outside_allowed');
});

test('file replaced by another file between check and open is refused', async () => {
  const file = await write(allowed, 'swap2.wav', WAV);
  const swap = async (): Promise<void> => {
    // Rename instead of unlink, so the file system cannot hand out the same inode again.
    await fs.rename(file, `${file}.old`);
    await fs.writeFile(file, WAV);
  };
  await refused(openUpload(file, [allowed], process.platform, { beforeOpen: swap }), 'outside_allowed');
});

test('on win32 a directory junction leaving the folder is refused',
  { skip: process.platform !== 'win32' }, async () => {
    await write(outside, 'junction-secret.wav', WAV);
    const junction = path.join(allowed, 'junction');
    await fs.symlink(outside, junction, 'junction');
    await refused(openUpload(path.join(junction, 'junction-secret.wav'), [allowed]), 'outside_allowed');
  });

test('win32 comparison ignores case and slash direction', () => {
  const w = 'win32';
  assert.equal(isInside('C:\\Users\\Ann\\Downloads\\a.wav', 'c:/users/ann/downloads', w), true);
  assert.equal(isInside('c:/USERS/ann/DOWNLOADS', 'C:\\Users\\Ann\\Downloads\\', w), true);
  assert.equal(isInside('\\\\?\\C:\\Users\\Ann\\Downloads\\a.wav', 'C:\\Users\\Ann\\Downloads', w), true);
  assert.equal(isInside('\\\\server\\share\\rec\\a.wav', '\\\\?\\UNC\\server\\share\\rec', w), true);
  assert.equal(isInside('C:\\Users\\Ann\\Downloads2\\a.wav', 'C:\\Users\\Ann\\Downloads', w), false);
  assert.equal(isInside('C:\\Users\\Ann\\Down', 'C:\\Users\\Ann\\Downloads', w), false);
  assert.equal(isInside('D:\\Users\\Ann\\Downloads\\a.wav', 'C:\\Users\\Ann\\Downloads', w), false);
  assert.equal(isInside('C:\\Users\\Ann\\Downloads\\..\\x.wav', 'C:\\Users\\Ann\\Downloads', w), false);
  // Real paths (foldCase false) are compared exactly, apart from the drive letter and slashes.
  const exact = { foldCase: false };
  assert.equal(isInside('C:\\Users\\Ann\\Downloads\\a.wav', 'c:/Users/Ann/Downloads', w, exact), true);
  assert.equal(isInside('\\\\?\\C:\\Users\\Ann\\Downloads\\a.wav', 'C:\\Users\\Ann\\Downloads\\', w, exact), true);
  assert.equal(isInside('\\\\server\\share\\rec\\a.wav', '\\\\?\\UNC\\server\\share\\rec', w, exact), true);
  assert.equal(isInside('C:\\Users\\Ann\\downloads\\a.wav', 'C:\\Users\\Ann\\Downloads', w, exact), false);
  assert.equal(isInside('C:\\Users\\Ann\\Downloads2\\a.wav', 'C:\\Users\\Ann\\Downloads', w, exact), false);
  assert.equal(isInside('C:\\Users\\Ann\\Downloads\\..\\x.wav', 'C:\\Users\\Ann\\Downloads', w, exact), false);
  assert.equal(isInside('D:\\Users\\Ann\\Downloads\\a.wav', 'C:\\Users\\Ann\\Downloads', w, exact), false);
  assert.equal(isInside('/Users/ann/Downloads/a.wav', '/Users/Ann/Downloads', 'darwin', exact), false);
  // POSIX comparison stays case-sensitive.
  assert.equal(isInside('/Users/ann/Downloads/a.wav', '/users/ann/downloads', 'darwin'), false);
  assert.equal(isInside('/Users/ann/Downloads/a.wav', '/Users/ann/Downloads/', 'darwin'), true);
  assert.equal(isInside('/Users/ann/Downloads', '/Users/ann/Downloads', 'linux'), true);
  assert.equal(isInside('/Users/ann/Downloads2/a.wav', '/Users/ann/Downloads', 'linux'), false);
});

test('directory refused', async () => {
  const dir = path.join(allowed, 'sub');
  await fs.mkdir(dir);
  await refused(openUpload(dir, [allowed]), 'not_a_file');
  await refused(openUpload(allowed, [allowed]), 'not_a_file');
});

test('text file refused as not_media', async () => {
  const file = await write(allowed, 'notes.wav', 'These are my private notes.\n');
  await refused(openUpload(file, [allowed]), 'not_media');
});

test('empty file refused', async () => {
  const file = await write(allowed, 'empty.wav', Buffer.alloc(0));
  await refused(openUpload(file, [allowed]), 'empty');
});

test('refusal messages carry the reason code only', async () => {
  const file = await write(allowed, 'secret-name.txt', 'top secret content');
  await assert.rejects(openUpload(file, [allowed]), (error: unknown) => {
    assert.ok(error instanceof UploadRefused);
    assert.equal(error.message, 'not_media');
    return true;
  });
});

/** Two frames: header, zero padding to the frame length, then the next header. */
function mpegFrames(header: number[], frameLength: number): Buffer {
  const frame = Buffer.alloc(frameLength);
  Buffer.from(header).copy(frame);
  return Buffer.concat([frame, frame, Buffer.alloc(16)]);
}

/** ADTS header (AAC LC, 44.1 kHz, stereo) with the frame length in its 13 bits. */
function adtsHeader(second: number, frameLength: number, rateIndex = 4): Buffer {
  return Buffer.from([0xff, second, 0x40 | (rateIndex << 2), 0x80 | ((frameLength >> 11) & 0x03),
    (frameLength >> 3) & 0xff, ((frameLength & 0x07) << 5) | 0x1f, 0xfc]);
}

/** Two ADTS frames: header, zero padding to the frame length, then the next header. */
function adtsFrames(second: number, frameLength: number, rateIndex = 4): Buffer {
  const frame = Buffer.alloc(frameLength);
  adtsHeader(second, frameLength, rateIndex).copy(frame);
  return Buffer.concat([frame, frame, Buffer.alloc(16)]);
}

/** One Ogg page (version 0, header type `type`) holding `packet` as its only segment. */
function oggPage(packet: Buffer, type = 0x02): Buffer {
  const header = Buffer.alloc(27);
  header.write('OggS', 0, 'latin1');
  header[5] = type;
  header[26] = 1;
  return Buffer.concat([header, Buffer.from([packet.length]), packet]);
}

/** An EBML header with the given DocType, as WebM and Matroska files start. */
function ebml(docType: string): Buffer {
  const body = Buffer.concat([
    Buffer.from([0x42, 0x86, 0x81, 0x01, 0x42, 0xf7, 0x81, 0x01, 0x42, 0xf2, 0x81, 0x04, 0x42, 0xf3, 0x81, 0x08]),
    Buffer.from([0x42, 0x82, 0x80 | docType.length]), Buffer.from(docType, 'latin1'),
    Buffer.from([0x42, 0x87, 0x81, 0x04, 0x42, 0x85, 0x81, 0x02]),
  ]);
  return Buffer.concat([Buffer.from([0x1a, 0x45, 0xdf, 0xa3, 0x80 | body.length]), body, Buffer.alloc(16)]);
}

const SAMPLES: Array<[string, Buffer]> = [
  ['wav', WAV],
  ['avi', Buffer.concat([Buffer.from('RIFF'), Buffer.alloc(4), Buffer.from('AVI LIST'), Buffer.alloc(16)])],
  ['mp3-id3', Buffer.concat([Buffer.from('ID3'), Buffer.from([4, 0, 0, 0, 0, 0, 0]), Buffer.alloc(16)])],
  ['mpeg1-layer3', mpegFrames([0xff, 0xfb, 0x90, 0x64], 417)],
  ['mpeg2-layer3', mpegFrames([0xff, 0xf3, 0x80, 0x64], 208)],
  ['id3v2.3', Buffer.concat([Buffer.from('ID3'), Buffer.from([3, 0, 0, 0, 0, 2, 1]), Buffer.alloc(16)])],
  ['m4a', Buffer.concat([Buffer.from([0, 0, 0, 0x20]), Buffer.from('ftypM4A '), Buffer.alloc(16)])],
  ['ogg-opus', oggPage(Buffer.from('OpusHead\x01\x02\x38\x01\x80\xbb\x00\x00\x00\x00\x00', 'latin1'))],
  ['ogg-vorbis', oggPage(Buffer.concat([Buffer.from('\x01vorbis', 'latin1'), Buffer.alloc(23)]))],
  ['ogg-other-codec', Buffer.concat([oggPage(Buffer.from('fishead\x00', 'latin1')), oggPage(Buffer.alloc(30), 0)])],
  ['flac', Buffer.concat([Buffer.from('fLaC'), Buffer.from([0x80, 0, 0, 34]), Buffer.alloc(34)])],
  ['webm', ebml('webm')],
  ['mkv', ebml('matroska')],
  ['wav-unfinished', Buffer.concat([Buffer.from('RIFF'), Buffer.alloc(4), Buffer.from('WAVEJUNK'), Buffer.alloc(16)])],
  ...['fmt ', 'junk', 'bext', 'LIST', 'fact', 'ds64', 'PAD ', 'id3 ', 'ID3 ', 'cue '].map((id): [string, Buffer] => [
    `wav-first-${id.trim()}`,
    Buffer.concat([Buffer.from('RIFF'), Buffer.from([0x24, 0, 0, 0]), Buffer.from(`WAVE${id}`, 'latin1'), Buffer.alloc(16)]),
  ]),
  ['adts-aac-mpeg4', adtsFrames(0xf1, 200)],
  ['adts-aac-mpeg2', adtsFrames(0xf9, 371)],
  ['adts-aac-crc', adtsFrames(0xf0, 180)],
];

for (const [kind, bytes] of SAMPLES) {
  test(`accepts ${kind} signature`, async () => {
    const file = await write(allowed, `sample-${kind}.bin`, bytes);
    const upload = await openUpload(file, [allowed]);
    await upload.handle.close();
    assert.equal(upload.size, bytes.length);
  });
}

test('near misses of the signatures are refused', async () => {
  const misses: Buffer[] = [
    Buffer.concat([Buffer.from('RIFF'), Buffer.alloc(4), Buffer.from('WEBP'), Buffer.alloc(16)]),
    Buffer.concat([Buffer.from([0xff, 0xd8, 0xff, 0xe0]), Buffer.alloc(16)]), // JPEG
    Buffer.from('ftyp'),
    Buffer.from('ID'),
    // Text that starts with a signature.
    Buffer.from('OggS is the capture pattern of an Ogg page.\n'),
    Buffer.from('fLaC notes: lossless audio, see the spec.\n'),
    Buffer.from('RIFF WAVE files are described here.\n'),
    Buffer.from('RIFF1234WAVEhello world, this is only text.\n'),
    // Structures that are almost right.
    oggPage(Buffer.from('OpusHead'), 0x08), // undefined header type flag
    Buffer.concat([oggPage(Buffer.from('nothing known')), Buffer.alloc(40)]), // no codec, no second page
    (() => { const page = oggPage(Buffer.from('OpusHead')); page[4] = 1; return page; })(), // version 1
    Buffer.concat([Buffer.from('fLaC'), Buffer.from([0x01, 0, 0, 34]), Buffer.alloc(34)]), // not STREAMINFO
    Buffer.concat([Buffer.from('fLaC'), Buffer.from([0x00, 0, 0, 33]), Buffer.alloc(34)]), // wrong length
    Buffer.concat([Buffer.from('RIFF'), Buffer.from([4, 0, 0, 0]), Buffer.from('WAVEfmt '), Buffer.alloc(16)]), // size too small
    Buffer.concat([Buffer.from('RIFF'), Buffer.from([0x24, 0, 0, 0]), Buffer.from('WAVE'), Buffer.from([0, 1, 2, 3]), Buffer.alloc(16)]),
    Buffer.concat([Buffer.from('RIFF'), Buffer.from([0x24, 0, 0, 0]), Buffer.from('AVI JUNK'), Buffer.alloc(16)]),
    Buffer.concat([Buffer.from('RF64'), Buffer.from([0xff, 0xff, 0xff, 0xff]), Buffer.from('WAVEds64'), Buffer.alloc(16)]), // RF64 stays refused
    Buffer.concat([Buffer.from([0x1a, 0x45, 0xdf, 0xa3]), Buffer.alloc(16)]), // EBML without a DocType
    ebml('xyzw'),
  ];
  for (const [index, bytes] of misses.entries()) {
    const file = await write(allowed, `miss-${index}.bin`, bytes);
    await refused(openUpload(file, [allowed]), 'not_media');
  }
});

test('parent dir replaced by a symlink between realpath and stat is refused', async () => {
  const sub = path.join(allowed, 'race-sub');
  await fs.mkdir(sub);
  const file = await write(sub, 'race.wav', WAV);
  const evil = path.join(root, 'race-evil');
  await fs.mkdir(evil);
  await write(evil, 'race.wav', Buffer.concat([WAV, Buffer.from('SECRET')]));
  const swap = async (): Promise<void> => {
    await fs.rename(sub, path.join(root, 'race-sub-old'));
    await fs.symlink(evil, sub);
  };
  await refused(openUpload(file, [allowed], process.platform, { afterRealpath: swap }), 'outside_allowed');
});

test('parent dir replaced by a symlink between check and open is refused', async () => {
  const sub = path.join(allowed, 'race2-sub');
  await fs.mkdir(sub);
  const file = await write(sub, 'race2.wav', WAV);
  const evil = path.join(root, 'race2-evil');
  await fs.mkdir(evil);
  await write(evil, 'race2.wav', WAV);
  const swap = async (): Promise<void> => {
    await fs.rename(sub, path.join(root, 'race2-sub-old'));
    await fs.symlink(evil, sub);
  };
  await refused(openUpload(file, [allowed], process.platform, { beforeOpen: swap }), 'outside_allowed');
});

test('a FIFO swapped in before the open is refused without hanging',
  { skip: process.platform === 'win32', timeout: 5000 }, async () => {
    const file = await write(allowed, 'fifo.wav', WAV);
    const swap = async (): Promise<void> => {
      await fs.rename(file, `${file}.old`);
      execFileSync('mkfifo', [file]);
    };
    await refused(openUpload(file, [allowed], process.platform, { beforeOpen: swap }), 'outside_allowed');
  });

test('non-string input refused and non-string allowed dirs skipped', async () => {
  const file = await write(allowed, 'types.wav', WAV);
  for (const input of [undefined, null, 42, {}, ['/x']]) {
    await refused(openUpload(input as unknown as string, [allowed]), 'not_absolute');
  }
  await refused(openUpload(file, [42, null] as unknown as string[]), 'outside_allowed');
  const upload = await openUpload(file, [{} as unknown as string, allowed]);
  await upload.handle.close();
});

test('a file that cannot be opened is refused as unreadable',
  { skip: process.platform === 'win32' || process.getuid?.() === 0 }, async () => {
    const file = await write(allowed, 'locked.wav', WAV);
    await fs.chmod(file, 0o000);
    try {
      await refused(openUpload(file, [allowed]), 'unreadable');
    } finally {
      await fs.chmod(file, 0o600);
    }
  });

test('the reason list is exported for the caller', () => {
  assert.deepEqual([...UPLOAD_REFUSAL_REASONS].sort(), ['empty', 'not_a_file', 'not_absolute', 'not_found',
    'not_media', 'outside_allowed', 'unreadable']);
});

test('UTF-16LE text with a BOM is not_media', async () => {
  const text = Buffer.concat([Buffer.from([0xff, 0xfe]),
    Buffer.from('Windows Registry Editor Version 5.00\r\n\r\n[HKEY_CURRENT_USER\\Software]\r\n'.repeat(40), 'utf16le')]);
  const file = await write(allowed, 'export.reg', text);
  await refused(openUpload(file, [allowed]), 'not_media');
});

test('a single MPEG frame header without a second frame is not_media', async () => {
  const file = await write(allowed, 'one-frame.mp3', Buffer.concat([Buffer.from([0xff, 0xfb, 0x90, 0x64]),
    Buffer.alloc(100)]));
  await refused(openUpload(file, [allowed]), 'not_media');
});

test('image brands of ftyp are not_media', async () => {
  for (const brand of ['heic', 'avif', 'crx ', 'jp2 ']) {
    const bytes = Buffer.concat([Buffer.from([0, 0, 0, 0x18]), Buffer.from(`ftyp${brand}`), Buffer.alloc(16)]);
    const file = await write(allowed, `image-${brand.trim()}.bin`, bytes);
    await refused(openUpload(file, [allowed]), 'not_media');
  }
});

test('video brands of ftyp are accepted', async () => {
  for (const brand of ['isom', 'iso5', 'mp42', 'qt  ', '3gp5', '3g2a', 'M4V ', 'dash', 'XAVC']) {
    const bytes = Buffer.concat([Buffer.from([0, 0, 0, 0x18]), Buffer.from(`ftyp${brand}`), Buffer.alloc(16)]);
    const file = await write(allowed, `video-${brand.trim()}.bin`, bytes);
    const upload = await openUpload(file, [allowed]);
    await upload.handle.close();
  }
});

test('ID3 followed by text is not_media', async () => {
  const file = await write(allowed, 'id3-notes.txt', 'ID3 notes: remember to tag the files\n');
  await refused(openUpload(file, [allowed]), 'not_media');
});

test('ADTS near misses are not_media', async () => {
  const misses: Array<[string, Buffer]> = [
    ['one-frame', Buffer.concat([adtsHeader(0xf1, 200), Buffer.alloc(300)])],
    ['bad-rate', adtsFrames(0xf1, 200, 13)],
    ['layer-not-zero', adtsFrames(0xf3, 200)],
    ['short-frame', adtsFrames(0xf1, 6)],
    ['second-elsewhere', Buffer.concat([adtsHeader(0xf1, 200), Buffer.alloc(250), adtsHeader(0xf1, 200)])],
  ];
  for (const [name, bytes] of misses) {
    const file = await write(allowed, `adts-${name}.aac`, bytes);
    await refused(openUpload(file, [allowed]), 'not_media');
  }
});
