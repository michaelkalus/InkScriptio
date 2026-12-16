// REST API v1 of the server: POST /api/v1/recordings as a streamed multipart body.
// The body has an exact Content-Length (Django's multipart parser sees an empty
// upload without one) and the file is never held in memory as a whole.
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

export interface UploadFile {
  handle: FileHandle;
  size: number;
  name: string;
}

export interface HttpAnswer {
  status: number;
  body: unknown;
  retryAfter?: string;
}

/** The connection failed before an answer arrived (network, abort). */
export class NetworkError extends Error {
  override name = 'NetworkError';
}

/** The file did not have the size it was opened with. */
export class FileChanged extends Error {
  override name = 'FileChanged';
}

/** Only a plain extension of the file name is sent, never the name itself. */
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

function readAnswer(response: http.IncomingMessage): Promise<HttpAnswer> {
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
        body = leadingFields(text);
      } else {
        try {
          body = JSON.parse(text);
        } catch {
          body = null;
        }
      }
      const retryAfter = response.headers['retry-after'];
      resolve({ status: response.statusCode ?? 0, body, retryAfter: typeof retryAfter === 'string' ? retryAfter : undefined });
    };
    response.on('data', (chunk: Buffer) => {
      if (settled) return;
      const room = MAX_ANSWER_BYTES - length;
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
  const answer = new Promise<HttpAnswer>((resolve, reject) => {
    request.once('response', (response) => { readAnswer(response).then(resolve, reject); });
    request.once('error', () => reject(new NetworkError('request failed')));
  });
  // The server may answer (413, 401) before the body is sent; that answer wins.
  answer.catch(() => undefined);
  let changed = false;

  async function* body() {
    yield head;
    let sent = 0;
    const stream = file.handle.createReadStream({
      start: 0, end: file.size - 1, autoClose: false, highWaterMark: CHUNK_BYTES,
    });
    for await (const chunk of stream as AsyncIterable<Buffer>) {
      sent += chunk.length;
      onProgress(sent);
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
    () => answer,
    (error) => (changed ? Promise.reject(error) : answer),
  );
  try {
    return await Promise.race([answer, sending]);
  } catch (error) {
    if (changed) throw new FileChanged('size changed');
    throw error instanceof NetworkError ? error : new NetworkError('request failed');
  } finally {
    // Stops writing the rest of the body once the answer is in.
    request.destroy();
  }
}
