import assert from 'node:assert/strict';
import { promises as fs } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, before, test } from 'node:test';

import { isInside, openUpload, UploadRefused } from '../src/paths.ts';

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
  await refused(openUpload('~/ink-paths-no-such-file-7f3a.wav', [allowed]), 'not_found');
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
  await refused(openUpload(file, [allowed], process.platform, swap), 'outside_allowed');
});

test('file replaced by another file between check and open is refused', async () => {
  const file = await write(allowed, 'swap2.wav', WAV);
  const swap = async (): Promise<void> => {
    // Rename instead of unlink, so the file system cannot hand out the same inode again.
    await fs.rename(file, `${file}.old`);
    await fs.writeFile(file, WAV);
  };
  await refused(openUpload(file, [allowed], process.platform, swap), 'outside_allowed');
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

const SAMPLES: Array<[string, Buffer]> = [
  ['wav', WAV],
  ['avi', Buffer.concat([Buffer.from('RIFF'), Buffer.alloc(4), Buffer.from('AVI LIST'), Buffer.alloc(16)])],
  ['mp3-id3', Buffer.concat([Buffer.from('ID3'), Buffer.from([4, 0, 0, 0, 0, 0, 0]), Buffer.alloc(16)])],
  ['mp3-frame', Buffer.concat([Buffer.from([0xff, 0xfb, 0x90, 0x64]), Buffer.alloc(16)])],
  ['m4a', Buffer.concat([Buffer.from([0, 0, 0, 0x20]), Buffer.from('ftypM4A '), Buffer.alloc(16)])],
  ['ogg', Buffer.concat([Buffer.from('OggS'), Buffer.alloc(16)])],
  ['flac', Buffer.concat([Buffer.from('fLaC'), Buffer.alloc(16)])],
  ['webm', Buffer.concat([Buffer.from([0x1a, 0x45, 0xdf, 0xa3]), Buffer.alloc(16)])],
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
  ];
  for (const [index, bytes] of misses.entries()) {
    const file = await write(allowed, `miss-${index}.bin`, bytes);
    await refused(openUpload(file, [allowed]), 'not_media');
  }
});
