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
// A replay body may carry a whole transcript; anything larger is not parsed.
const MAX_ANSWER_BYTES = 32 * 1024 * 1024;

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

function readAnswer(response: http.IncomingMessage): Promise<HttpAnswer> {
  return new Promise((resolve, reject) => {
    const chunks: Buffer[] = [];
    let length = 0;
    response.on('data', (chunk: Buffer) => {
      length += chunk.length;
      if (length <= MAX_ANSWER_BYTES) chunks.push(chunk);
    });
    response.on('error', () => reject(new NetworkError('answer interrupted')));
    response.on('end', () => {
      let body: unknown = null;
      if (length <= MAX_ANSWER_BYTES) {
        try {
          body = JSON.parse(Buffer.concat(chunks).toString('utf8'));
        } catch {
          body = null;
        }
      }
      const retryAfter = response.headers['retry-after'];
      resolve({ status: response.statusCode ?? 0, body, retryAfter: typeof retryAfter === 'string' ? retryAfter : undefined });
    });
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
    if (sent !== file.size) throw new FileChanged('size changed');
    yield tail;
  }

  try {
    await pipeline(Readable.from(body()), request);
  } catch (error) {
    if (error instanceof FileChanged) {
      request.destroy();
      throw error;
    }
    // The body could not be written completely; an early answer still counts.
  }
  return answer;
}
