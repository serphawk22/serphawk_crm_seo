// Copied from the Facilitator repo (packages/meetings-ui/src/lib/meeting-recorder.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
/**
 * In-app meeting recorder. One recording at a time per browser tab, held outside React so it
 * keeps running while the user moves between the meeting's tabs (or other pages of the app).
 * Audio chunks are also written to IndexedDB every few seconds, so a reload or crash doesn't
 * lose the meeting: the next visit offers to upload what was saved.
 */

export type RecorderMode = 'mic' | 'tab';
export type RecorderStatus = 'idle' | 'starting' | 'recording' | 'paused' | 'stopping' | 'uploading' | 'error';

export interface RecorderState {
  status: RecorderStatus;
  meetingId: string | null;
  meetingTitle: string | null;
  mode: RecorderMode;
  /** Recorded time, excluding pauses. */
  elapsedMs: number;
  /** Upload progress 0–1 while uploading. */
  progress: number | null;
  error: string | null;
  /** The shared call tab stopped sharing; only the microphone is still recorded. */
  tabAudioLost: boolean;
}

export interface SavedRecording {
  meetingId: string;
  meetingTitle: string;
  startedAt: number;
  durationMs: number;
  mimeType: string;
  blob: Blob;
}

export type UploadFn = (blob: Blob, info: { meetingId: string; durationSec: number; mimeType: string; filename: string }, onProgress: (f: number) => void) => Promise<unknown>;

const CHUNK_MS = 5_000;
const BITRATE = 32_000;
const DB_NAME = 'facilitator-recorder';
const IDLE: RecorderState = {
  status: 'idle',
  meetingId: null,
  meetingTitle: null,
  mode: 'mic',
  elapsedMs: 0,
  progress: null,
  error: null,
  tabAudioLost: false,
};

export const recorderSupported = () =>
  typeof window !== 'undefined' && typeof MediaRecorder !== 'undefined' && !!navigator.mediaDevices?.getUserMedia;
export const tabAudioSupported = () => recorderSupported() && typeof navigator.mediaDevices.getDisplayMedia === 'function';

function pickMimeType(): string {
  for (const t of ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus']) {
    if (MediaRecorder.isTypeSupported(t)) return t;
  }
  return '';
}

const baseType = (t: string) => (t.split(';')[0] || 'audio/webm').trim();
const extOf = (t: string) => ({ 'audio/webm': 'webm', 'audio/mp4': 'm4a', 'audio/ogg': 'ogg' })[baseType(t)] ?? 'webm';

// ───────────── IndexedDB (chunks survive reloads) ─────────────

interface MetaRow {
  meetingId: string;
  meetingTitle: string;
  startedAt: number;
  durationMs: number;
  mimeType: string;
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      db.createObjectStore('meta', { keyPath: 'meetingId' });
      db.createObjectStore('chunks', { autoIncrement: true }).createIndex('meetingId', 'meetingId');
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function tx<T>(stores: string[], mode: IDBTransactionMode, fn: (t: IDBTransaction) => T): Promise<T> {
  const db = await openDb();
  return new Promise<T>((resolve, reject) => {
    const t = db.transaction(stores, mode);
    const out = fn(t);
    t.oncomplete = () => {
      db.close();
      resolve(out);
    };
    t.onerror = () => {
      db.close();
      reject(t.error);
    };
  });
}

const store = {
  putMeta: (m: MetaRow) => tx(['meta'], 'readwrite', (t) => void t.objectStore('meta').put(m)).catch(() => undefined),
  addChunk: (meetingId: string, blob: Blob) => tx(['chunks'], 'readwrite', (t) => void t.objectStore('chunks').add({ meetingId, blob })).catch(() => undefined),
  async load(meetingId: string): Promise<SavedRecording | null> {
    try {
      const db = await openDb();
      const result = await new Promise<SavedRecording | null>((resolve, reject) => {
        const t = db.transaction(['meta', 'chunks'], 'readonly');
        const metaReq = t.objectStore('meta').get(meetingId);
        const chunksReq = t.objectStore('chunks').index('meetingId').getAll(meetingId);
        t.oncomplete = () => {
          const meta = metaReq.result as MetaRow | undefined;
          const chunks = (chunksReq.result as { blob: Blob }[]).map((c) => c.blob);
          if (!meta || !chunks.length) return resolve(null);
          resolve({ ...meta, blob: new Blob(chunks, { type: meta.mimeType }) });
        };
        t.onerror = () => reject(t.error);
      });
      db.close();
      return result;
    } catch {
      return null;
    }
  },
  clear: (meetingId: string) =>
    tx(['meta', 'chunks'], 'readwrite', (t) => {
      t.objectStore('meta').delete(meetingId);
      const idx = t.objectStore('chunks').index('meetingId');
      const req = idx.openKeyCursor(IDBKeyRange.only(meetingId));
      req.onsuccess = () => {
        const c = req.result;
        if (!c) return;
        t.objectStore('chunks').delete(c.primaryKey);
        c.continue();
      };
    }).catch(() => undefined),
};

// ───────────── Controller ─────────────

class MeetingRecorderController {
  private state: RecorderState = IDLE;
  private listeners = new Set<() => void>();
  private recorder: MediaRecorder | null = null;
  private streams: MediaStream[] = [];
  private audioCtx: AudioContext | null = null;
  private chunks: Blob[] = [];
  private mimeType = '';
  private startedAt = 0;
  /** Elapsed time banked before the current run (pauses split runs). */
  private banked = 0;
  private runStart = 0;
  private ticker: ReturnType<typeof setInterval> | null = null;

  getState = () => this.state;

  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => void this.listeners.delete(fn);
  };

  private set(patch: Partial<RecorderState>) {
    this.state = { ...this.state, ...patch };
    for (const l of this.listeners) l();
  }

  private elapsed() {
    return this.banked + (this.state.status === 'recording' ? Date.now() - this.runStart : 0);
  }

  get active() {
    return ['starting', 'recording', 'paused', 'stopping', 'uploading'].includes(this.state.status);
  }

  async start(meetingId: string, meetingTitle: string, mode: RecorderMode) {
    if (this.active) throw new Error('A recording is already running');
    this.set({ ...IDLE, status: 'starting', meetingId, meetingTitle, mode });
    try {
      const mic = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      this.streams = [mic];
      let tab: MediaStream | null = null;
      if (mode === 'tab') {
        // Browsers require video for tab capture; only its audio is kept.
        tab = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: true });
        this.streams.push(tab);
        tab.getVideoTracks().forEach((t) => t.stop());
        const audio = tab.getAudioTracks();
        if (!audio.length) throw new Error('No call audio was shared. Pick the call\'s browser tab and turn on "Share tab audio".');
        audio[0]!.addEventListener('ended', () => this.set({ tabAudioLost: true }));
      }

      // Mix microphone + call audio into one track.
      const ctx = new AudioContext();
      this.audioCtx = ctx;
      const dest = ctx.createMediaStreamDestination();
      ctx.createMediaStreamSource(mic).connect(dest);
      if (tab) ctx.createMediaStreamSource(new MediaStream(tab.getAudioTracks())).connect(dest);

      this.mimeType = pickMimeType();
      const rec = new MediaRecorder(dest.stream, { ...(this.mimeType ? { mimeType: this.mimeType } : {}), audioBitsPerSecond: BITRATE });
      this.mimeType = rec.mimeType || this.mimeType || 'audio/webm';
      this.recorder = rec;
      this.chunks = [];
      this.startedAt = Date.now();
      this.banked = 0;
      this.runStart = Date.now();
      await store.clear(meetingId);
      const meta = { meetingId, meetingTitle, startedAt: this.startedAt, durationMs: 0, mimeType: this.mimeType };
      await store.putMeta(meta);
      rec.ondataavailable = (e) => {
        if (!e.data.size) return;
        this.chunks.push(e.data);
        void store.addChunk(meetingId, e.data);
        void store.putMeta({ ...meta, durationMs: this.elapsed() });
      };
      rec.start(CHUNK_MS);
      window.addEventListener('beforeunload', this.warnOnLeave);
      this.ticker = setInterval(() => this.set({ elapsedMs: this.elapsed() }), 500);
      this.set({ status: 'recording' });
    } catch (e) {
      this.cleanup();
      const name = e instanceof DOMException ? e.name : '';
      const message =
        name === 'NotAllowedError'
          ? 'Microphone or screen access was blocked. Allow it in the browser and try again.'
          : name === 'NotFoundError'
            ? 'No microphone was found.'
            : e instanceof Error
              ? e.message
              : 'Recording could not start.';
      this.set({ ...IDLE, status: 'error', error: message, meetingId, meetingTitle, mode });
    }
  }

  pause() {
    if (this.state.status !== 'recording' || !this.recorder) return;
    this.recorder.pause();
    this.banked += Date.now() - this.runStart;
    this.set({ status: 'paused', elapsedMs: this.banked });
  }

  resume() {
    if (this.state.status !== 'paused' || !this.recorder) return;
    this.recorder.resume();
    this.runStart = Date.now();
    this.set({ status: 'recording' });
  }

  /** Stops recording and uploads; the server then transcribes, summarizes and fills the minutes. */
  async stopAndUpload(upload: UploadFn) {
    const rec = this.recorder;
    const meetingId = this.state.meetingId;
    if (!rec || !meetingId) return;
    const durationMs = this.elapsed();
    this.set({ status: 'stopping', elapsedMs: durationMs });
    await new Promise<void>((resolve) => {
      rec.addEventListener('stop', () => resolve(), { once: true });
      rec.stop();
    });
    const blob = new Blob(this.chunks, { type: this.mimeType });
    await store.putMeta({ meetingId, meetingTitle: this.state.meetingTitle ?? '', startedAt: this.startedAt, durationMs, mimeType: this.mimeType });
    this.cleanup();
    await this.uploadBlob(upload, { meetingId, meetingTitle: this.state.meetingTitle ?? '', startedAt: this.startedAt, durationMs, mimeType: this.mimeType, blob });
  }

  /** Upload a recording saved by an earlier, interrupted session. */
  async uploadSaved(saved: SavedRecording, upload: UploadFn) {
    if (this.active) throw new Error('A recording is already running');
    this.set({ ...IDLE, meetingId: saved.meetingId, meetingTitle: saved.meetingTitle, elapsedMs: saved.durationMs });
    await this.uploadBlob(upload, saved);
  }

  private async uploadBlob(upload: UploadFn, saved: SavedRecording) {
    this.set({ status: 'uploading', progress: 0 });
    const stamp = new Date(saved.startedAt).toISOString().slice(0, 16).replace(/[:T]/g, '-');
    try {
      await upload(
        saved.blob,
        {
          meetingId: saved.meetingId,
          durationSec: Math.round(saved.durationMs / 1000),
          mimeType: baseType(saved.mimeType),
          filename: `Meeting recording ${stamp}.${extOf(saved.mimeType)}`,
        },
        (f) => this.set({ progress: f }),
      );
      await store.clear(saved.meetingId);
      this.set({ ...IDLE });
    } catch (e) {
      // Chunks stay in IndexedDB, so the upload can be retried from the recovery banner.
      this.set({ status: 'error', progress: null, error: `Upload failed: ${e instanceof Error ? e.message : 'unknown error'}. The audio is kept in this browser; try again.` });
    }
  }

  /** Throw away a running or saved recording. */
  async discard(meetingId: string) {
    if (this.recorder && this.state.meetingId === meetingId) {
      this.recorder.ondataavailable = null;
      if (this.recorder.state !== 'inactive') this.recorder.stop();
      this.cleanup();
    }
    await store.clear(meetingId);
    if (this.state.meetingId === meetingId) this.set({ ...IDLE });
  }

  dismissError() {
    if (this.state.status === 'error') this.set({ ...IDLE });
  }

  findSaved(meetingId: string) {
    return store.load(meetingId);
  }

  private warnOnLeave = (e: BeforeUnloadEvent) => {
    e.preventDefault();
  };

  private cleanup() {
    if (this.ticker) clearInterval(this.ticker);
    this.ticker = null;
    for (const s of this.streams) s.getTracks().forEach((t) => t.stop());
    this.streams = [];
    void this.audioCtx?.close().catch(() => undefined);
    this.audioCtx = null;
    this.recorder = null;
    window.removeEventListener('beforeunload', this.warnOnLeave);
  }
}

export const meetingRecorder = new MeetingRecorderController();
