// The upload_recording tool: one local file to POST /api/v1/recordings.
// Upload states live in memory only. Nothing about an upload is written to disk,
// and diagnostics never include the path, the title or the key.
import { createHash, randomUUID } from 'node:crypto';

import { FileChanged, NetworkError, postRecording } from './api.ts';
import type { Config } from './config.ts';
import { explain, FILE_CHANGED, refused, SHUTTING_DOWN, tooLarge, unexpected, unreachable } from './errors.ts';
import { openUpload, UploadRefused, type OpenedUpload } from './paths.ts';
import { log } from './redact.ts';
import { accountProblem, errorResult, fetchAccount, type RemoteTools, type ToolResult } from './remote.ts';

export const DEVICE_ID = 'inkscriptio-mcp';
const WAIT_MS = 120_000;
const KEPT_FINISHED = 50;
const MAX_TAGS = 10;
const MAX_TAG_CHARS = 50;
const MAX_TITLE_CHARS = 200;
const JOB_STATUSES = new Set(['queued', 'processing', 'done', 'error']);
const STRATEGIES = new Set(['local', 'cloud']);
// The server address may be wrong or hostile: values from its answer reach the model
// only in the shapes the real server produces (Transcription.id is a uuid4).
const JOB_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
// Upload ids this extension issues; distinct from job ids, so get_job can tell them apart.
export const UPLOAD_ID = /^upload-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
// Model keys and language codes, from the server and from the tool input alike.
const CODE = /^[A-Za-z0-9._-]{1,64}$/;

export interface UploadState {
  uploadId: string;
  phase: 'uploading' | 'done' | 'failed';
  sentBytes: number;
  totalBytes: number;
  jobId?: string;
  jobStatus?: 'queued' | 'processing' | 'done' | 'error';
  replayed?: boolean;
  model?: string;
  strategy?: string;
  error?: string;
}

export interface UploadMeta {
  title: string;
  language?: string;
  tags?: string[];
  model?: string;
  strategy?: 'local' | 'cloud';
  allowDuplicate?: boolean;
}

function record(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null;
}

/** Hashing stopped because the extension is shutting down. */
class Stopped extends Error {}

/**
 * Accepted limitation: the hash is taken before sending. Content changed in place
 * with the same size between hashing and sending gets the hash of the old content.
 * `signal` stops it between two chunks; the caller closes the handle.
 */
async function contentHash(file: OpenedUpload, signal: AbortSignal): Promise<string> {
  const hash = createHash('sha256');
  const stream = file.handle.createReadStream({ start: 0, end: file.size - 1, autoClose: false });
  // Leaving the loop early destroys the stream; with autoClose false the handle stays open.
  for await (const chunk of stream as AsyncIterable<Buffer>) {
    if (signal.aborted) throw new Stopped();
    hash.update(chunk);
  }
  if (signal.aborted) throw new Stopped();
  return hash.digest('hex');
}

export class UploadManager {
  readonly config: Config;
  readonly #waitMs: number;
  readonly idleMs: number | undefined;
  readonly #states = new Map<string, UploadState>();
  readonly #running = new Map<string, { state: UploadState; abort: AbortController }>();
  readonly #answerDeadlineMs: number | undefined;
  #closed = false;

  /**
   * `idleMs` overrides the idle timeout of server requests and `answerDeadlineMs`
   * the limit for the answer to an upload body (tests).
   */
  constructor(config: Config, options: { waitMs?: number; idleMs?: number; answerDeadlineMs?: number } = {}) {
    this.config = config;
    this.#waitMs = options.waitMs ?? WAIT_MS;
    this.idleMs = options.idleMs;
    this.#answerDeadlineMs = options.answerDeadlineMs;
  }

  /** True once the extension is shutting down: no upload starts any more. */
  get closed(): boolean {
    return this.#closed;
  }

  /**
   * Uploads the opened file and takes over its handle (always closed). Resolves
   * when the upload finished or after the wait, whichever comes first. A file
   * whose upload is still running is not sent again: its state is returned.
   */
  async start(file: OpenedUpload, meta: UploadMeta): Promise<UploadState> {
    if (this.#closed) {
      await file.handle.close().catch(() => undefined);
      return { uploadId: '', phase: 'failed', sentBytes: 0, totalBytes: file.size, error: SHUTTING_DOWN };
    }
    const running = this.#running.get(file.realPath);
    if (running) {
      await file.handle.close().catch(() => undefined);
      return { ...running.state };
    }
    const state: UploadState = { uploadId: `upload-${randomUUID()}`, phase: 'uploading', sentBytes: 0, totalBytes: file.size };
    const abort = new AbortController();
    this.#running.set(file.realPath, { state, abort });
    this.#states.set(state.uploadId, state);

    const finished = this.#run(file, meta, state, abort.signal).finally(async () => {
      this.#running.delete(file.realPath);
      await file.handle.close().catch(() => undefined);
      this.#forgetOld();
    });
    let timer: NodeJS.Timeout | undefined;
    const waited = new Promise<void>((resolve) => { timer = setTimeout(resolve, this.#waitMs); });
    try {
      await Promise.race([finished, waited]);
    } finally {
      clearTimeout(timer);
    }
    return { ...state };
  }

  get(uploadId: string): UploadState | undefined {
    const state = this.#states.get(uploadId);
    return state ? { ...state } : undefined;
  }

  /** Stops every running upload, for example when the client went away. */
  abortAll(): void {
    for (const { abort } of this.#running.values()) abort.abort();
  }

  /** The extension is shutting down: running uploads stop (hashing too) and none starts. */
  close(): void {
    this.#closed = true;
    this.abortAll();
  }

  #forgetOld(): void {
    const finished = [...this.#states.values()].filter((state) => state.phase !== 'uploading');
    for (const state of finished.slice(0, Math.max(0, finished.length - KEPT_FINISHED))) {
      this.#states.delete(state.uploadId);
    }
  }

  async #run(file: OpenedUpload, meta: UploadMeta, state: UploadState, signal: AbortSignal): Promise<void> {
    try {
      const hash = await contentHash(file, signal);
      // An explicit duplicate gets a random part, so two of them never share an id
      // (the server keeps at most 64 characters of recording_id).
      const recordingId = meta.allowDuplicate ? `${hash.slice(0, 40)}-${randomUUID().replace(/-/g, '').slice(0, 23)}` : hash;
      const body: Record<string, unknown> = { device_id: DEVICE_ID, recording_id: recordingId, title: meta.title };
      if (meta.language !== undefined) body.language = meta.language;
      if (meta.tags !== undefined) body.tags = meta.tags;
      if (meta.model !== undefined) body.model = meta.model;
      if (meta.strategy !== undefined) body.strategy = meta.strategy;
      const answer = await postRecording({
        serverUrl: this.config.serverUrl,
        apiKey: this.config.apiKey,
        file,
        meta: body,
        signal,
        onProgress: (sent) => { state.sentBytes = sent; },
        idleMs: this.idleMs,
        answerDeadlineMs: this.#answerDeadlineMs,
      });
      this.#accept(state, answer.status, answer.body, answer.retryAfter);
    } catch (error) {
      state.phase = 'failed';
      if (error instanceof Stopped) state.error = SHUTTING_DOWN;
      else if (error instanceof FileChanged) state.error = FILE_CHANGED;
      else if (error instanceof NetworkError) state.error = unreachable(this.config.serverUrl);
      else state.error = unexpected(this.config.serverUrl);
      log(`upload failed: ${state.error}`);
    }
  }

  #accept(state: UploadState, status: number, rawBody: unknown, retryAfter: string | undefined): void {
    const body = record(rawBody);
    const jobId = typeof body?.job_id === 'string' && JOB_ID.test(body.job_id) ? body.job_id : null;
    const jobStatus = typeof body?.status === 'string' && JOB_STATUSES.has(body.status) ? body.status : null;
    if ((status === 201 || status === 200) && jobId && jobStatus) {
      state.phase = 'done';
      state.sentBytes = state.totalBytes;
      state.jobId = jobId;
      state.jobStatus = jobStatus as UploadState['jobStatus'];
      if (status === 200) {
        // The replay body may hold the transcript or the server's error text; only the status is kept.
        state.replayed = true;
      } else {
        // Both or neither: the method sentence needs both.
        const model = body?.model;
        const strategy = body?.strategy;
        if (typeof model === 'string' && CODE.test(model) && typeof strategy === 'string' && STRATEGIES.has(strategy)) {
          state.model = model;
          state.strategy = strategy;
        }
      }
      return;
    }
    state.phase = 'failed';
    state.error = status >= 400 ? explain(status, rawBody, retryAfter) : unexpected(this.config.serverUrl);
    log(`upload failed: ${state.error}`);
  }
}

const SENTENCES = {
  path: 'path must be the absolute path of the file to upload.',
  title: `title must be a text of at most ${MAX_TITLE_CHARS} characters.`,
  language: 'language must be a language code of at most 64 letters, digits, dots, dashes or underscores.',
  tags: `tags must be a list of at most ${MAX_TAGS} texts of at most ${MAX_TAG_CHARS} characters each.`,
  model: 'model must be a model key of at most 64 letters, digits, dots, dashes or underscores.',
  strategy: 'strategy must be local or cloud.',
  allowDuplicate: 'allow_duplicate must be true or false.',
};

class InvalidArgument extends Error {}

function optionalText(value: unknown, sentence: string): string | undefined {
  if (value === undefined) return undefined;
  if (typeof value !== 'string') throw new InvalidArgument(sentence);
  return value;
}

function optionalCode(value: unknown, sentence: string): string | undefined {
  const text = optionalText(value, sentence);
  if (text !== undefined && !CODE.test(text)) throw new InvalidArgument(sentence);
  return text;
}

function parseArgs(args: Record<string, unknown>): { path: string; meta: Omit<UploadMeta, 'title'> & { title?: string } } {
  if (typeof args.path !== 'string' || !args.path) throw new InvalidArgument(SENTENCES.path);
  const title = optionalText(args.title, SENTENCES.title)?.trim();
  if (title !== undefined && title.length > MAX_TITLE_CHARS) throw new InvalidArgument(SENTENCES.title);
  const language = optionalCode(args.language, SENTENCES.language);
  const model = optionalCode(args.model, SENTENCES.model);
  let tags: string[] | undefined;
  if (args.tags !== undefined) {
    if (!Array.isArray(args.tags) || args.tags.length > MAX_TAGS) throw new InvalidArgument(SENTENCES.tags);
    tags = [];
    for (const tag of args.tags) {
      if (typeof tag !== 'string') throw new InvalidArgument(SENTENCES.tags);
      const trimmed = tag.trim();
      if (trimmed.length > MAX_TAG_CHARS) throw new InvalidArgument(SENTENCES.tags);
      if (trimmed) tags.push(trimmed);
    }
  }
  const strategy = args.strategy;
  if (strategy !== undefined && strategy !== 'local' && strategy !== 'cloud') {
    throw new InvalidArgument(SENTENCES.strategy);
  }
  const allowDuplicate = args.allow_duplicate;
  if (allowDuplicate !== undefined && typeof allowDuplicate !== 'boolean') {
    throw new InvalidArgument(SENTENCES.allowDuplicate);
  }
  return {
    path: args.path,
    meta: { title: title || undefined, language, tags, model, strategy, allowDuplicate },
  };
}

function textResult(text: string): ToolResult {
  return { content: [{ type: 'text', text }] };
}

/**
 * The tool result for a state. Never contains transcript text, a path or server error text.
 * `canRead`: the key has the read scope, so read_transcript works for it; an
 * upload-only key gets the text from get_job instead.
 */
export function describe(state: UploadState, title: string, canRead = true): ToolResult {
  if (state.phase === 'failed') return errorResult(state.error ?? 'The upload failed.');
  if (state.phase === 'uploading') {
    const percent = state.totalBytes > 0 ? Math.floor((state.sentBytes * 100) / state.totalBytes) : 0;
    const megabytes = (state.totalBytes / (1024 * 1024)).toFixed(1);
    return textResult(`Still uploading: ${percent} % of ${megabytes} MB. Call get_job with id ${state.uploadId}.`);
  }
  if (state.replayed) {
    return textResult(`This file was uploaded before. Job id ${state.jobId}, status ${state.jobStatus}.`);
  }
  const method = state.model && state.strategy ? ` Transcription runs with ${state.model} (${state.strategy}).` : '';
  const next = canRead
    ? 'Use get_job to wait, then read_transcript with the same id.'
    : 'Use get_job to wait; it returns the transcript text.';
  return textResult(`Uploaded "${title}". Job id ${state.jobId}, status ${state.jobStatus}.${method} ${next}`);
}

/**
 * Handler of the upload_recording tool. `signal` ends the preflight when the
 * client cancels the call or the extension stops; an upload that started keeps
 * running in the background until it ends or the extension stops.
 */
export async function uploadRecording(
  args: Record<string, unknown>,
  remote: Pick<RemoteTools, 'forward'>,
  manager: UploadManager,
  options: { signal?: AbortSignal } = {},
): Promise<ToolResult> {
  let parsed;
  try {
    parsed = parseArgs(args);
  } catch (error) {
    if (error instanceof InvalidArgument) return errorResult(error.message);
    throw error;
  }
  if (manager.closed) return errorResult(SHUTTING_DOWN);

  // Fails closed: the file is opened and sent only after a successful whoami in
  // this call. A refused key or MCP switched off by the organization, or an
  // account state that could not be learned, stops it before the file is touched.
  const account = await fetchAccount(remote, options.signal);
  if (account.refusal) return errorResult(account.refusal);
  if (account.problem) return errorResult(accountProblem(account.problem, manager.config.serverUrl));
  if (!account.scopes?.includes('upload')) {
    return errorResult(explain(403, { error: 'insufficient scope', required: 'upload' }));
  }
  if (manager.closed) return errorResult(SHUTTING_DOWN);

  let file: OpenedUpload;
  try {
    file = await openUpload(parsed.path, manager.config.uploadDirs);
  } catch (error) {
    if (error instanceof UploadRefused) return errorResult(refused(error.reason));
    throw error;
  }
  if (manager.closed) {
    await file.handle.close().catch(() => undefined);
    return errorResult(SHUTTING_DOWN);
  }
  if (account.uploadMaxMb !== null && file.size > account.uploadMaxMb * 1024 * 1024) {
    await file.handle.close().catch(() => undefined);
    return errorResult(tooLarge(account.uploadMaxMb));
  }

  const title = parsed.meta.title ?? file.name.slice(0, MAX_TITLE_CHARS);
  const state = await manager.start(file, { ...parsed.meta, title });
  return describe(state, title, account.scopes.includes('read'));
}
