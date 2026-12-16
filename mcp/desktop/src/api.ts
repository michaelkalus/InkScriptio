// REST API v1 of the server: POST /api/v1/recordings as a streamed multipart body,
// and GET /api/v1/jobs/<id>. The upload body has an exact Content-Length (Django's
// multipart parser sees an empty upload without one) and the file is never held in
// memory as a whole. Redirects are not followed; the key travels only in Authorization.
import { randomBytes } from 'node:crypto';
import type { FileHandle } from 'node:fs/promises';
import http from 'node:http';
import https from 'node:https';
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';

import { CLIENT_INFO } from './remote.ts';

const CHUNK_BYTES = 64 * 1024;
// Only the start of an answer is read. A replay of a finished job carries the whole
// transcript after job_id and status; those two are then taken from the start.
const MAX_ANSWER_BYTES = 64 * 1024;
// A request that receives no bytes for this long fails as a network error.
const IDLE_MS = 30_000;
// Absolute limits on top of the idle timer, so a server that trickles bytes cannot
// hold a request open: a status look and /me, the full job answer, and the answer
// to an upload once its body was sent (the body itself has only the idle timer).
export const STATUS_DEADLINE_MS = 20_000;
export const TEXT_DEADLINE_MS = 60_000;
export const UPLOAD_ANSWER_DEADLINE_MS = 120_000;

export interface UploadFile {
  handle: FileHandle;
  size: number;
  name: string;
}

export interface HttpAnswer {
  status: number;
  body: unknown;
  retryAfter?: string;
  /** The answer was longer than the cap; body holds only what `leadingFields` found, if asked. */
  cut?: boolean;
}

/** The connection failed before an answer arrived (network, abort). */
export class NetworkError extends Error {
  override name = 'NetworkError';
}

/** The file did not have the size it was opened with. */
export class FileChanged extends Error {
  override name = 'FileChanged';
}

/**
 * The multipart file name is `recording` plus a plain extension, never the local
 * name. The title (by default the file's base name) travels in meta instead.
 */
function partFilename(name: string): string {
  const extension = /\.[A-Za-z0-9]{1,8}$/.exec(name)?.[0] ?? '';
  return `recording${extension.toLowerCase()}`;
}

/**
 * The top-level string values of `job_id` and `status` from the start of a JSON
 * object that was cut off. A quote inside a JSON string is escaped, so text inside
 * the transcript cannot match `"status": "`.
 */
function leadingFields(text: string): Record<string, string> | null {
  const fields: Record<string, string> = {};
  for (const name of ['job_id', 'status']) {
    const match = new RegExp(`"${name}":\\s*"([^"\\\\]{0,64})"`).exec(text);
    if (match) fields[name] = match[1];
  }
  return Object.keys(fields).length ? fields : null;
}

/** A timer that fires after `ms` without a touch. */
function idleTimer(ms: number, fire: () => void): { touch(): void; stop(): void } {
  let timer: NodeJS.Timeout | undefined;
  return {
    touch() {
      clearTimeout(timer);
      timer = setTimeout(fire, ms);
    },
    stop() {
      clearTimeout(timer);
      timer = undefined;
    },
  };
}

interface ReadOptions {
  maxBytes: number;
  /** Parse the leading job_id and status of an answer longer than maxBytes. */
  leading: boolean;
  onData: () => void;
}

function readAnswer(response: http.IncomingMessage, options: ReadOptions): Promise<HttpAnswer> {
  return new Promise((resolve, reject) => {
    const chunks: Buffer[] = [];
    let length = 0;
    let settled = false;
    const finish = (cut: boolean) => {
      if (settled) return;
      settled = true;
      const text = Buffer.concat(chunks).toString('utf8');
      let body: unknown = null;
      if (cut) {
        body = options.leading ? leadingFields(text) : null;
      } else {
        try {
          body = JSON.parse(text);
        } catch {
          body = null;
        }
      }
      const retryAfter = response.headers['retry-after'];
      resolve({ status: response.statusCode ?? 0, body, retryAfter: typeof retryAfter === 'string' ? retryAfter : undefined, cut });
    };
    response.on('data', (chunk: Buffer) => {
      if (settled) return;
      options.onData();
      const room = options.maxBytes - length;
      chunks.push(chunk.subarray(0, room));
      length += Math.min(chunk.length, room);
      if (chunk.length > room) {
        finish(true);
        response.destroy();
      }
    });
    response.on('error', () => { if (!settled) { settled = true; reject(new NetworkError('answer interrupted')); } });
    response.on('end', () => finish(false));
  });
}

/**
 * Sends meta and the file. `onProgress` gets the file bytes handed to the socket so
 * far. Throws NetworkError when no answer arrived and FileChanged when the file
 * was shorter than its size.
 */
export async function postRecording(options: {
  serverUrl: string;
  apiKey: string;
  file: UploadFile;
  meta: Record<string, unknown>;
  signal: AbortSignal;
  onProgress: (sentBytes: number) => void;
  idleMs?: number;
  /** Absolute limit for the answer, counted from the end of the body. */
  answerDeadlineMs?: number;
}): Promise<HttpAnswer> {
  const { file, signal, onProgress } = options;
  const boundary = `----inkscriptio-${randomBytes(12).toString('hex')}`;
  const head = Buffer.from(
    `--${boundary}\r\n`
    + 'Content-Disposition: form-data; name="meta"\r\n'
    + 'Content-Type: application/json\r\n\r\n'
    + `${JSON.stringify(options.meta)}\r\n`
    + `--${boundary}\r\n`
    + `Content-Disposition: form-data; name="audio"; filename="${partFilename(file.name)}"\r\n`
    + 'Content-Type: application/octet-stream\r\n\r\n',
    'utf8',
  );
  const tail = Buffer.from(`\r\n--${boundary}--\r\n`, 'utf8');
  const url = new URL(`${options.serverUrl}/api/v1/recordings`);
  const client = url.protocol === 'https:' ? https : http;

  const request = client.request(url, {
    method: 'POST',
    signal,
    headers: {
      Authorization: `Bearer ${options.apiKey}`,
      Accept: 'application/json',
      'Content-Type': `multipart/form-data; boundary=${boundary}`,
      'Content-Length': String(head.length + file.size + tail.length),
      'User-Agent': `${CLIENT_INFO.name}/${CLIENT_INFO.version}`,
    },
  });
  // The server must keep taking the body and then keep sending the answer: every
  // chunk the request takes and every answer chunk restarts the idle timer.
  let stalled: (error: NetworkError) => void = () => {};
  const idleFired = new Promise<never>((_, reject) => { stalled = reject; });
  idleFired.catch(() => undefined);
  const idle = idleTimer(options.idleMs ?? IDLE_MS, () => {
    stalled(new NetworkError('no answer'));
    request.destroy();
  });
  let deadline: NodeJS.Timeout | undefined;
  let finished = false;
  const answer = new Promise<HttpAnswer>((resolve, reject) => {
    request.once('response', (response) => {
      idle.touch();
      readAnswer(response, { maxBytes: MAX_ANSWER_BYTES, leading: true, onData: () => idle.touch() })
        .then(resolve, reject);
    });
    request.once('error', () => reject(new NetworkError('request failed')));
  });
  // The server may answer (413, 401) before the body is sent; that answer wins.
  answer.catch(() => undefined);
  let changed = false;

  async function* body() {
    idle.touch();
    yield head;
    let sent = 0;
    const stream = file.handle.createReadStream({
      start: 0, end: file.size - 1, autoClose: false, highWaterMark: CHUNK_BYTES,
    });
    for await (const chunk of stream as AsyncIterable<Buffer>) {
      sent += chunk.length;
      onProgress(sent);
      // Pulled only when the request has room again, so a server that stops reading stops the touches.
      idle.touch();
      yield chunk;
    }
    if (sent !== file.size) {
      changed = true;
      throw new FileChanged('size changed');
    }
    yield tail;
  }

  // Whichever comes first: the answer (possibly while the body is still being
  // written, and the server may have stopped reading), or the end of the body and
  // then the answer. A write error after an early answer does not hide it.
  const sending = pipeline(Readable.from(body()), request).then(
    () => {
      idle.touch();
      // Not after the answer already ended the request.
      if (!finished) deadline = setTimeout(() => {
        stalled(new NetworkError('answer took too long'));
        request.destroy();
      }, options.answerDeadlineMs ?? UPLOAD_ANSWER_DEADLINE_MS);
      return answer;
    },
    (error) => (changed ? Promise.reject(error) : answer),
  );
  try {
    return await Promise.race([answer, sending, idleFired]);
  } catch (error) {
    if (changed) throw new FileChanged('size changed');
    throw error instanceof NetworkError ? error : new NetworkError('request failed');
  } finally {
    finished = true;
    idle.stop();
    clearTimeout(deadline);
    // Stops writing the rest of the body once the answer is in.
    request.destroy();
  }
}

/**
 * One GET of the API v1 with the bounded answer, the idle timeout, an absolute
 * deadline and no redirects.
 */
function getJson(options: {
  serverUrl: string;
  apiKey: string;
  path: string;
  maxBytes: number;
  leading: boolean;
  deadlineMs: number;
  signal?: AbortSignal;
  idleMs?: number;
}): Promise<HttpAnswer> {
  const url = new URL(`${options.serverUrl}${options.path}`);
  const client = url.protocol === 'https:' ? https : http;
  return new Promise<HttpAnswer>((resolve, reject) => {
    const request = client.request(url, {
      method: 'GET',
      signal: options.signal,
      headers: {
        Authorization: `Bearer ${options.apiKey}`,
        Accept: 'application/json',
        'User-Agent': `${CLIENT_INFO.name}/${CLIENT_INFO.version}`,
      },
    });
    const idle = idleTimer(options.idleMs ?? IDLE_MS, () => {
      clearTimeout(deadline);
      reject(new NetworkError('no answer'));
      request.destroy();
    });
    const deadline = setTimeout(() => {
      idle.stop();
      reject(new NetworkError('answer took too long'));
      request.destroy();
    }, options.deadlineMs);
    idle.touch();
    request.once('response', (response) => {
      idle.touch();
      readAnswer(response, { maxBytes: options.maxBytes, leading: options.leading, onData: () => idle.touch() })
        .then(resolve, reject).finally(() => {
          idle.stop();
          clearTimeout(deadline);
          response.destroy();
        });
    });
    request.once('error', () => {
      idle.stop();
      clearTimeout(deadline);
      reject(new NetworkError('request failed'));
    });
    request.end();
  });
}

/** GET /api/v1/me (any scope). Throws NetworkError when no complete answer arrived. */
export function fetchMe(options: {
  serverUrl: string; apiKey: string; signal?: AbortSignal; idleMs?: number; deadlineMs?: number;
}): Promise<HttpAnswer> {
  return getJson({ ...options, path: '/api/v1/me', maxBytes: MAX_ANSWER_BYTES, leading: false,
    deadlineMs: options.deadlineMs ?? STATUS_DEADLINE_MS });
}

/**
 * GET /api/v1/jobs/<id>, with `?fields=status` when `statusOnly`. An answer longer
 * than `maxBytes` comes back with `cut` (and for statusOnly its leading job_id and
 * status). Throws NetworkError when no complete answer arrived.
 */
export function fetchJob(options: {
  serverUrl: string;
  apiKey: string;
  jobId: string;
  statusOnly: boolean;
  maxBytes?: number;
  signal?: AbortSignal;
  idleMs?: number;
  deadlineMs?: number;
}): Promise<HttpAnswer> {
  const suffix = options.statusOnly ? '?fields=status' : '';
  return getJson({
    serverUrl: options.serverUrl,
    apiKey: options.apiKey,
    path: `/api/v1/jobs/${encodeURIComponent(options.jobId)}${suffix}`,
    maxBytes: options.maxBytes ?? MAX_ANSWER_BYTES,
    leading: options.statusOnly,
    signal: options.signal,
    idleMs: options.idleMs,
    deadlineMs: options.deadlineMs ?? (options.statusOnly ? STATUS_DEADLINE_MS : TEXT_DEADLINE_MS),
  });
}
