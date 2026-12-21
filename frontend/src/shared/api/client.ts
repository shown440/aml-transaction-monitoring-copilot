/**
 * The single HTTP client. No component calls `fetch` directly.
 *
 * Responsibilities it owns so nothing else has to:
 *
 * - the access token, held **in memory only**
 * - silent refresh on a 401, with concurrent requests sharing one attempt
 * - unwrapping the API's error envelope into a typed `ApiError`
 * - request timeouts and abort signals
 * - an `auth:session-expired` event when the session truly ends
 *
 * ## Why the access token is not in localStorage
 *
 * Anything in `localStorage` is readable by any script on the origin, so
 * one XSS bug hands over a durable credential. The access token lives in
 * a module-scoped variable — gone on refresh — and the *refresh* token is
 * an httpOnly cookie the browser attaches automatically and JavaScript
 * cannot read at all. A page reload calls `/auth/refresh` to get a new
 * access token, which is how the session survives without ever storing
 * one.
 */

import { api } from "@/shared/config/environment";

/** Dispatched when the session cannot be recovered. The shell logs out. */
export const SESSION_EXPIRED_EVENT = "auth:session-expired";

/** The API's error envelope. */
export interface ApiErrorBody {
  readonly error: {
    readonly code: string;
    readonly message: string;
    readonly details?: Record<string, unknown>;
    readonly request_id?: string;
  };
}

export class ApiError extends Error {
  readonly status: number;
  /** Stable machine code, e.g. `maker_checker_violation`. */
  readonly code: string;
  readonly details: Record<string, unknown>;
  /** Quote this when reporting a failure — it finds every matching log line. */
  readonly requestId: string | undefined;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> = {},
    requestId?: string,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }

  /** Field errors from a 422, flattened for `form.setFields`. */
  get fieldErrors(): { name: string; errors: string[] }[] {
    const fields = this.details.fields;
    if (!Array.isArray(fields)) return [];
    return fields.flatMap((entry) => {
      if (typeof entry !== "object" || entry === null) return [];
      const record = entry as Record<string, unknown>;
      const name = typeof record.field === "string" ? record.field : null;
      const message = typeof record.message === "string" ? record.message : null;
      return name !== null && message !== null ? [{ name, errors: [message] }] : [];
    });
  }

  get isAuthError(): boolean {
    return this.status === 401;
  }

  get isForbidden(): boolean {
    return this.status === 403;
  }

  /** Retrying may help: a timeout, a rate limit, or an upstream blip. */
  get isRetryable(): boolean {
    return this.status === 429 || this.status >= 500;
  }
}

// ── Token state ──────────────────────────────────────────────────────

let accessToken: string | null = null;
/** Shared so N concurrent 401s trigger one refresh, not N. */
let refreshInFlight: Promise<boolean> | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function getAccessToken(): string | null {
  return accessToken;
}

function announceSessionExpired(): void {
  accessToken = null;
  window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT));
}

// ── Request ──────────────────────────────────────────────────────────

export interface RequestOptions {
  readonly method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  readonly body?: unknown;
  readonly query?: Record<string, string | number | boolean | readonly string[] | undefined>;
  /** From TanStack Query's `queryFn`, so a cancelled query aborts its request. */
  readonly signal?: AbortSignal;
  /** Makes a retried POST safe. See the backend's idempotency store. */
  readonly idempotencyKey?: string;
  /** Skip the refresh-and-retry dance. Used by the auth calls themselves. */
  readonly skipAuthRetry?: boolean;
  /** Target a root path such as `/health` rather than the v1 prefix. */
  readonly root?: boolean;
}

function buildQueryString(query: RequestOptions["query"]): string {
  if (!query) return "";
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === "") continue;
    if (Array.isArray(value)) {
      // Repeated keys, which is what FastAPI expects for a list query.
      for (const item of value) params.append(key, String(item));
    } else {
      params.append(key, String(value));
    }
  }
  const queryString = params.toString();
  return queryString ? `?${queryString}` : "";
}

async function parseError(response: Response): Promise<ApiError> {
  const requestId = response.headers.get("X-Request-ID") ?? undefined;
  try {
    const body = (await response.json()) as Partial<ApiErrorBody>;
    if (body.error) {
      return new ApiError(
        response.status,
        body.error.code,
        body.error.message,
        body.error.details ?? {},
        body.error.request_id ?? requestId,
      );
    }
  } catch {
    // A non-JSON error body — a gateway page, say. Fall through.
  }
  return new ApiError(
    response.status,
    "http_error",
    `Request failed with status ${String(response.status)}.`,
    {},
    requestId,
  );
}

async function performRefresh(): Promise<boolean> {
  try {
    const response = await fetch(api.url("/auth/refresh"), {
      method: "POST",
      // The refresh token is an httpOnly cookie; this is what sends it.
      credentials: "include",
      headers: { "Content-Type": "application/json" },
    });
    if (!response.ok) return false;

    const body = (await response.json()) as { access_token?: unknown };
    if (typeof body.access_token !== "string") return false;

    accessToken = body.access_token;
    return true;
  } catch {
    return false;
  }
}

/** One refresh at a time, whatever the concurrency. */
async function refreshOnce(): Promise<boolean> {
  refreshInFlight ??= performRefresh().finally(() => {
    refreshInFlight = null;
  });
  return refreshInFlight;
}

/**
 * The one request path. Returns the successful `Response` unparsed.
 *
 * Unparsed, because the two callers want different things from it: JSON
 * for every data call, raw bytes plus headers for a document. Everything
 * that must happen to *every* request — the token, the single refresh and
 * replay on a 401, the timeout, the error envelope — happens here, once.
 */
async function request(path: string, options: RequestOptions): Promise<Response> {
  const { method = "GET", body, query, signal, idempotencyKey, root = false } = options;

  const url = `${root ? api.rootUrl(path) : api.url(path)}${buildQueryString(query)}`;

  // A file upload goes as multipart, and the browser must be left to set
  // `Content-Type` itself: the header carries a generated boundary, and
  // one written by hand makes the server read the parts as a single blob.
  const isMultipart = typeof FormData !== "undefined" && body instanceof FormData;

  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined && !isMultipart) headers["Content-Type"] = "application/json";
  if (accessToken !== null) headers.Authorization = `Bearer ${accessToken}`;
  if (idempotencyKey !== undefined) headers["Idempotency-Key"] = idempotencyKey;

  // Compose the caller's abort signal with our timeout, so a cancelled
  // query and a slow server both abort cleanly.
  const timeoutController = new AbortController();
  const timeout = window.setTimeout(() => {
    timeoutController.abort(new DOMException("Request timed out", "TimeoutError"));
  }, api.timeoutMs);

  const onCallerAbort = (): void => {
    timeoutController.abort(signal?.reason);
  };
  signal?.addEventListener("abort", onCallerAbort, { once: true });

  try {
    const response = await fetch(url, {
      method,
      headers,
      credentials: "include",
      signal: timeoutController.signal,
      ...(body !== undefined ? { body: isMultipart ? body : JSON.stringify(body) } : {}),
    });

    if (response.ok) return response;

    if (response.status === 401 && options.skipAuthRetry !== true) {
      // The access token expired mid-session. Refresh and replay once.
      // Not a loop: `skipAuthRetry` guarantees exactly one attempt, so a
      // genuinely dead session cannot spin.
      const refreshed = await refreshOnce();
      if (refreshed) {
        return await request(path, { ...options, skipAuthRetry: true });
      }
      announceSessionExpired();
    }

    throw await parseError(response);
  } catch (error) {
    if (error instanceof ApiError) throw error;

    if (error instanceof DOMException && error.name === "TimeoutError") {
      throw new ApiError(
        408,
        "request_timeout",
        `The request took longer than ${String(Math.round(api.timeoutMs / 1000))}s.`,
      );
    }
    // A caller-initiated abort is not a failure; let TanStack Query see it.
    if (error instanceof DOMException && error.name === "AbortError") throw error;

    throw new ApiError(
      0,
      "network_error",
      "Could not reach the server. Check your connection and try again.",
    );
  } finally {
    window.clearTimeout(timeout);
    signal?.removeEventListener("abort", onCallerAbort);
  }
}

async function execute<T>(path: string, options: RequestOptions): Promise<T> {
  const response = await request(path, options);
  // 204 has no body at all; asking for JSON would throw on the empty string.
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** A document and the headers that describe it. */
export interface DocumentResponse {
  readonly blob: Blob;
  readonly mediaType: string;
  /** From `Content-Disposition`, or empty when the route sets none. */
  readonly filename: string;
  /** Every response header, for the ones only one route cares about. */
  readonly headers: Headers;
}

/** `attachment; filename="STR-2026-000001.xml"` → `STR-2026-000001.xml`. */
function filenameFrom(disposition: string | null): string {
  if (disposition === null) return "";
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition);
  return match?.[1] ?? "";
}

async function executeBinary(path: string, options: RequestOptions): Promise<DocumentResponse> {
  const response = await request(path, options);
  const blob = await response.blob();
  return {
    blob,
    mediaType: response.headers.get("Content-Type") ?? "application/octet-stream",
    filename: filenameFrom(response.headers.get("Content-Disposition")),
    headers: response.headers,
  };
}

/** The client. Feature services call these; components never do. */
export const apiClient = {
  get: <T>(path: string, options: Omit<RequestOptions, "method" | "body"> = {}): Promise<T> =>
    execute<T>(path, { ...options, method: "GET" }),

  post: <T>(
    path: string,
    body?: unknown,
    options: Omit<RequestOptions, "method" | "body"> = {},
  ): Promise<T> => execute<T>(path, { ...options, method: "POST", body }),

  patch: <T>(
    path: string,
    body?: unknown,
    options: Omit<RequestOptions, "method" | "body"> = {},
  ): Promise<T> => execute<T>(path, { ...options, method: "PATCH", body }),

  /**
   * Replace a resource wholesale.
   *
   * Distinct from `patch` because the difference is semantic, not
   * stylistic: a notification channel's configuration is submitted
   * complete, and a partial update of it would leave the caller guessing
   * whether an omitted key means "unchanged" or "removed". The one place
   * where omission *does* mean "unchanged" — a secret the console cannot
   * display — is documented on the endpoint that accepts it.
   */
  put: <T>(
    path: string,
    body?: unknown,
    options: Omit<RequestOptions, "method" | "body"> = {},
  ): Promise<T> => execute<T>(path, { ...options, method: "PUT", body }),

  delete: <T>(path: string, options: Omit<RequestOptions, "method" | "body"> = {}): Promise<T> =>
    execute<T>(path, { ...options, method: "DELETE" }),

  /**
   * POST a file as `multipart/form-data`.
   *
   * Separate from `post` so a caller cannot send a `FormData` by accident
   * and separate from a bespoke `fetch` so an upload still gets the
   * token, the refresh-and-replay on a 401, the timeout and the typed
   * error envelope — the four things a hand-rolled upload always lacks.
   */
  upload: <T>(
    path: string,
    form: FormData,
    options: Omit<RequestOptions, "method" | "body"> = {},
  ): Promise<T> => execute<T>(path, { ...options, method: "POST", body: form }),

  /**
   * Fetch a document as bytes rather than JSON.
   *
   * Everything else here parses the body as JSON, which a PDF is not.
   * This goes through the same `execute` path so a download still gets
   * the token, the refresh-and-replay on a 401, the timeout and the typed
   * error envelope — and it returns the response's own headers, because
   * for these routes the headers *are* part of the payload: the filename
   * the compliance team files the document under, the checksum to check
   * the bytes against, and whether a preview was built from the fictional
   * sample.
   */
  fetchDocument: (path: string, options: RequestOptions = {}): Promise<DocumentResponse> =>
    executeBinary(path, options),

  /** Explicit refresh, for restoring a session on page load. */
  refreshSession: refreshOnce,
} as const;

/** A random Idempotency-Key for a retryable POST. */
export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}
