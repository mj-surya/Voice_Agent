/**
 * API client. The access token lives in memory only; the refresh token is an httpOnly cookie the browser sends
 * to /api/v1/auth/refresh. On a 401 we refresh once and retry.
 */
export class ApiError extends Error {
  status: number;
  code: string;
  fields: Record<string, string>;
  constructor(status: number, code: string, message: string, fields: Record<string, string> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

let accessToken: string | null = null;
let workspaceId: string | null = localStorage.getItem("auralink.workspace");
let refreshing: Promise<boolean> | null = null;
let onSessionLost: (() => void) | null = null;

export const session = {
  setToken: (t: string | null) => (accessToken = t),
  hasToken: () => !!accessToken,
  setWorkspace: (id: string | null) => {
    workspaceId = id;
    if (id) localStorage.setItem("auralink.workspace", id);
    else localStorage.removeItem("auralink.workspace");
  },
  getWorkspace: () => workspaceId,
  onLost: (fn: () => void) => (onSessionLost = fn),
};

const BASE = "/api/v1";

export async function refreshSession(): Promise<boolean> {
  if (!refreshing) {
    refreshing = fetch(`${BASE}/auth/refresh`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-Requested-With": "auralink" },
    })
      .then(async (r) => {
        if (!r.ok) return false;
        accessToken = (await r.json()).access_token;
        return true;
      })
      .catch(() => false)
      .finally(() => setTimeout(() => (refreshing = null), 0));
  }
  return refreshing;
}

type Opts = { method?: string; body?: unknown; workspace?: boolean; raw?: boolean; retry?: boolean };

export async function api<T = any>(path: string, opts: Opts = {}): Promise<T> {
  const { method = "GET", body, workspace = true, retry = true } = opts;
  const headers: Record<string, string> = { "X-Requested-With": "auralink" };
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
  if (workspace && workspaceId) headers["X-Workspace-Id"] = workspaceId;
  const isForm = typeof FormData !== "undefined" && body instanceof FormData;
  if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      headers,
      credentials: "same-origin",
      body: body === undefined ? undefined : isForm ? (body as FormData) : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "network", "We couldn't reach Auralink. Check your internet connection and try again.");
  }
  if (res.status === 401 && retry && !path.startsWith("/auth/login") && !path.startsWith("/auth/register")) {
    if (await refreshSession()) return api<T>(path, { ...opts, retry: false });
    accessToken = null;
    onSessionLost?.();
  }
  if (!res.ok) {
    let data: any = null;
    try {
      data = await res.json();
    } catch {
      /* non-JSON */
    }
    const e = data?.error;
    throw new ApiError(res.status, e?.code ?? "error", e?.message ?? "Something went wrong. Please try again.", e?.details?.fields ?? {});
  }
  if (res.status === 204) return undefined as T;
  if (opts.raw) return (await res.blob()) as T;
  return res.json();
}

export const get = <T = any>(p: string, workspace = true) => api<T>(p, { workspace });
export const post = <T = any>(p: string, body?: unknown, workspace = true) => api<T>(p, { method: "POST", body, workspace });
export const patch = <T = any>(p: string, body?: unknown, workspace = true) => api<T>(p, { method: "PATCH", body, workspace });
export const put = <T = any>(p: string, body?: unknown, workspace = true) => api<T>(p, { method: "PUT", body, workspace });
export const del = <T = any>(p: string, workspace = true) => api<T>(p, { method: "DELETE", workspace });
export const upload = <T = any>(p: string, form: FormData) => api<T>(p, { method: "POST", body: form });
/** Fetch audio (or other binary) through the API and return a playable object URL. Caller revokes it. */
export const audioUrl = async (p: string, body?: unknown) =>
  URL.createObjectURL(await api<Blob>(p, { method: body === undefined ? "GET" : "POST", body, raw: true }));
