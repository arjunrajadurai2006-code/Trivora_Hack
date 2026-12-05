/**
 * Centralized frontend API client for FastAPI backend communication.
 * Uses relative `/api/*` (proxied via next.config.js rewrites to BACKEND_API_URL)
 * or explicit NEXT_PUBLIC_API_URL when configured.
 */

export class ApiClientError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiClientError';
    this.status = status;
  }
}

export function getApiBaseUrl(): string {
  return (process.env.NEXT_PUBLIC_API_URL || '').replace(/\/$/, '');
}

export function buildApiUrl(path: string): string {
  if (path.startsWith('http://') || path.startsWith('https://')) {
    return path;
  }
  const normalized = path.startsWith('/') ? path : `/${path}`;
  // Default to relative `/api/...` in browser so HttpOnly session cookies stay same-origin
  if (typeof window !== 'undefined') {
    return normalized;
  }
  const base = getApiBaseUrl();
  return base ? `${base}${normalized}` : normalized;
}

export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const url = buildApiUrl(path);
  const headers = new Headers(init.headers);
  if (!(init.body instanceof FormData) && init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  return fetch(url, {
    ...init,
    credentials: 'include',
    cache: init.cache ?? 'no-store',
    headers,
  });
}

export async function apiJson<T = unknown>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await apiFetch(path, init);
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const message =
      (data && (data.error || data.detail)) ||
      `Request failed with status ${res.status}`;
    throw new ApiClientError(String(message), res.status);
  }
  return data as T;
}
