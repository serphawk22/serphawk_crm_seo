// Copied from the Facilitator repo (packages/sdk/src/client.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { ERROR_CODES, type ApiErrorBody, type ErrorCode, type LoginResponse } from '@/facilitator/shared';

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: ErrorCode | 'NETWORK_ERROR',
    message: string,
    public readonly details?: unknown,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

const ERROR_CODE_SET = new Set<string>(Object.values(ERROR_CODES));

const STATUS_TO_CODE: Record<number, ErrorCode> = {
  400: 'VALIDATION_FAILED',
  401: 'UNAUTHENTICATED',
  403: 'FORBIDDEN',
  404: 'NOT_FOUND',
  409: 'CONFLICT',
  422: 'VALIDATION_FAILED',
  429: 'RATE_LIMITED',
};

/** A Facilitator error body: `{ code, message, details? }` with a known code. */
function isFacilitatorError(data: unknown): data is ApiErrorBody {
  if (!data || typeof data !== 'object') return false;
  const body = data as { code?: unknown; message?: unknown };
  return typeof body.code === 'string' && ERROR_CODE_SET.has(body.code) && typeof body.message === 'string';
}

/** The CRM's offline queue answers a mutation made while offline with 200 `{ id: -1, status: 'offline' }`. */
function isOfflineQueued(data: unknown): boolean {
  if (!data || typeof data !== 'object') return false;
  const body = data as { id?: unknown; status?: unknown };
  return body.status === 'offline' && body.id === -1;
}

/**
 * Error body → ApiError. Understands both shapes that reach the browser through the CRM proxy:
 *  - Facilitator: `{ code, message, details? }`;
 *  - CRM (FastAPI / CRM middleware: module switched off, not signed in, no company selected, …):
 *    `{ detail: string | { message | error } | [{ loc, msg }], feature? }`.
 */
export function toApiError(status: number, data: unknown, statusText = ''): ApiError {
  if (isFacilitatorError(data)) return new ApiError(status, data.code, data.message, data.details);
  const body = (data && typeof data === 'object' ? data : {}) as { detail?: unknown; message?: unknown; feature?: unknown };
  const detail = body.detail;
  if (Array.isArray(detail)) {
    // FastAPI validation errors: [{ loc: ['body', 'x'], msg }] → [{ path, message }] like Facilitator's.
    const details = detail.map((d) => {
      const item = (d ?? {}) as { loc?: unknown; msg?: unknown };
      const loc = Array.isArray(item.loc) ? item.loc.map(String) : [];
      if (loc.length && ['body', 'query', 'path', 'header', 'cookie'].includes(loc[0] ?? '')) loc.shift();
      return { path: loc.join('.'), message: typeof item.msg === 'string' ? item.msg : 'Invalid value' };
    });
    return new ApiError(status, 'VALIDATION_FAILED', 'Validation failed', details);
  }
  let message: string | undefined;
  if (typeof detail === 'string') message = detail;
  else if (detail && typeof detail === 'object') {
    const d = detail as { message?: unknown; error?: unknown };
    message = typeof d.message === 'string' ? d.message : typeof d.error === 'string' ? d.error : undefined;
  }
  if (!message && typeof body.message === 'string') message = body.message;
  // The CRM refuses a module the company has switched off with 403 + { detail, feature }.
  const code: ErrorCode =
    status === 403 && typeof body.feature === 'string' ? 'MODULE_DISABLED' : (STATUS_TO_CODE[status] ?? 'INTERNAL');
  return new ApiError(
    status,
    code,
    message || statusText || `Request failed (${status})`,
    detail && typeof detail === 'object' ? detail : undefined,
  );
}

export interface ClientOptions {
  /** e.g. '/api/backend/facilitator' (the CRM's same-origin proxy), '' or 'https://api.example.com' */
  baseUrl?: string;
  /** Called when the session is irrecoverably lost (refresh failed). */
  onUnauthenticated?: () => void;
  /** Called whenever a new access token is obtained. */
  onTokenChange?: (token: string | null) => void;
  fetch?: typeof fetch;
}

export type Query = Record<string, string | number | boolean | null | undefined>;

export interface RequestOptions {
  query?: Query;
  body?: unknown;
  /** Skip the automatic refresh-and-retry on 401. */
  noRetry?: boolean;
  signal?: AbortSignal;
}

/**
 * Low-level HTTP client. Holds the access token in memory only; the refresh token
 * lives in an httpOnly cookie scoped to /api/v1/auth.
 */
export class HttpClient {
  private accessToken: string | null = null;
  private refreshing: Promise<boolean> | null = null;
  /** False when the token comes from the host CRM (AUTH_MODE=crm): there is no refresh cookie. */
  private refreshEnabled = true;
  private readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;

  constructor(private readonly options: ClientOptions = {}) {
    this.baseUrl = (options.baseUrl ?? '').replace(/\/$/, '');
    // Resolved on every call (not bound once): the CRM patches window.fetch after this module may have loaded, and
    // that patch adds the CRM session headers (Authorization, X-User-ID, X-Tenant-ID) to same-origin requests.
    this.fetchImpl = options.fetch ?? ((input, init) => globalThis.fetch(input, init));
  }

  setAccessToken(token: string | null) {
    this.accessToken = token;
    this.options.onTokenChange?.(token);
  }

  getAccessToken() {
    return this.accessToken;
  }

  /** True for an absolute base (another origin); false for '' or a same-origin path like /api/backend/facilitator. */
  private isAbsolute() {
    return /^[a-z][a-z0-9+.-]*:\/\//i.test(this.baseUrl);
  }

  /** AUTH_MODE=crm: the Bearer token is the CRM session token, so a 401 means "sign in again". */
  setRefreshEnabled(enabled: boolean) {
    this.refreshEnabled = enabled;
  }

  /** Attempts a silent refresh using the httpOnly cookie. De-duplicates concurrent calls. */
  refresh(): Promise<boolean> {
    if (!this.refreshEnabled) return Promise.resolve(false);
    this.refreshing ??= (async () => {
      try {
        const res = await this.fetchImpl(`${this.baseUrl}/api/v1/auth/refresh`, {
          method: 'POST',
          credentials: 'include',
        });
        if (!res.ok) {
          this.setAccessToken(null);
          return false;
        }
        const data = (await res.json()) as LoginResponse;
        this.setAccessToken(data.accessToken);
        return true;
      } catch {
        return false;
      } finally {
        queueMicrotask(() => (this.refreshing = null));
      }
    })();
    return this.refreshing;
  }

  async request<T>(method: string, path: string, opts: RequestOptions = {}): Promise<T> {
    const url = new URL(`${this.baseUrl}/api/v1${path}`, globalThis.location?.origin ?? 'http://localhost');
    for (const [k, v] of Object.entries(opts.query ?? {})) {
      if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, String(v));
    }
    const headers: Record<string, string> = { Accept: 'application/json' };
    if (opts.body !== undefined) headers['Content-Type'] = 'application/json';
    if (this.accessToken) headers.Authorization = `Bearer ${this.accessToken}`;

    // Mutations are never queued by the CRM's offline sync (it would answer 200 "Saved offline" and replay a stale
    // request later, e.g. with an old meeting version): fail fast instead.
    if (method !== 'GET' && globalThis.navigator?.onLine === false) {
      throw new ApiError(0, 'NETWORK_ERROR', 'You are offline. Reconnect and try again.');
    }

    let res: Response;
    try {
      // Same-origin base (e.g. /api/backend/facilitator) → relative URL, so the CRM's fetch hooks see an internal call.
      res = await this.fetchImpl(this.isAbsolute() ? url.toString() : url.pathname + url.search, {
        method,
        headers,
        body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
        credentials: 'include',
        signal: opts.signal,
      });
    } catch (e) {
      throw new ApiError(0, 'NETWORK_ERROR', 'Network error — is the API running?', e);
    }

    if (res.status === 401 && !opts.noRetry && !path.startsWith('/auth/')) {
      if (await this.refresh()) return this.request<T>(method, path, { ...opts, noRetry: true });
      this.options.onUnauthenticated?.();
    }

    if (res.status === 204) return undefined as T;
    const text = await res.text();
    let data: unknown;
    try {
      data = text ? JSON.parse(text) : undefined;
    } catch {
      data = undefined; // e.g. an HTML/plain-text page from a proxy
    }
    // Proxy/gateway errors (API down, restarting, or unreachable) — not an API response.
    if ([502, 503, 504].includes(res.status) && !isFacilitatorError(data)) {
      throw new ApiError(
        res.status,
        'NETWORK_ERROR',
        "Can't reach the server right now. Check that the API is running and try again.",
      );
    }
    if (!res.ok) throw toApiError(res.status, data, res.statusText);
    if (isOfflineQueued(data)) throw new ApiError(0, 'NETWORK_ERROR', 'You are offline. Reconnect and try again.');
    return data as T;
  }

  /** Authenticated binary download (e.g. an .ics file), with the same refresh-on-401 behaviour. */
  async download(path: string): Promise<{ blob: Blob; filename: string | null }> {
    const go = () =>
      this.fetchImpl(`${this.baseUrl}/api/v1${path}`, {
        headers: this.accessToken ? { Authorization: `Bearer ${this.accessToken}` } : {},
        credentials: 'include',
      });
    let res: Response;
    try {
      res = await go();
      if (res.status === 401 && (await this.refresh())) res = await go();
    } catch (e) {
      throw new ApiError(0, 'NETWORK_ERROR', 'Network error — is the API running?', e);
    }
    if (!res.ok) {
      const text = await res.text().catch(() => '');
      let data: unknown;
      try {
        data = text ? JSON.parse(text) : undefined;
      } catch {
        data = undefined;
      }
      if (res.status === 401) this.options.onUnauthenticated?.();
      throw toApiError(res.status, data, res.statusText);
    }
    const disposition = res.headers.get('content-disposition') ?? '';
    return { blob: await res.blob(), filename: /filename="([^"]+)"/.exec(disposition)?.[1] ?? null };
  }

  get<T>(path: string, query?: Query, signal?: AbortSignal) {
    return this.request<T>('GET', path, { query, signal });
  }
  post<T>(path: string, body?: unknown) {
    return this.request<T>('POST', path, { body });
  }
  patch<T>(path: string, body?: unknown) {
    return this.request<T>('PATCH', path, { body });
  }
  put<T>(path: string, body?: unknown) {
    return this.request<T>('PUT', path, { body });
  }
  /** Unauthenticated call (public pages): never refreshes or redirects on 401. */
  public<T>(method: 'GET' | 'POST', path: string, body?: unknown) {
    return this.request<T>(method, path, { body, noRetry: true });
  }
  delete<T>(path: string) {
    return this.request<T>('DELETE', path);
  }
}
