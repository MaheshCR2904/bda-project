import axios, {
  type AxiosError,
  type AxiosInstance,
  type AxiosRequestConfig,
  type InternalAxiosRequestConfig,
} from "axios";

export const DEFAULT_API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.trim() || "http://127.0.0.1:8000";

export interface ApiErrorInfo {
  message: string;
  statusCode: number | null;
  isNetworkError: boolean;
  isTimeout: boolean;
}

// Keep short-lived access token and CSRF token in memory only (never browser storage).
let inMemoryAccessToken: string | null = null;
let inMemoryCsrfToken: string | null = null;
let refreshPromise: Promise<string | null> | null = null;
let sessionExpiredListener: (() => void) | null = null;

export function setAuthSessionTokens(accessToken: string | null, csrfToken?: string | null): void {
  inMemoryAccessToken = accessToken;
  if (csrfToken !== undefined) {
    inMemoryCsrfToken = csrfToken;
  }
}

export function clearAuthSessionTokens(): void {
  inMemoryAccessToken = null;
  inMemoryCsrfToken = null;
}

export function getInMemoryAccessToken(): string | null {
  return inMemoryAccessToken;
}

export function setSessionExpiredListener(listener: (() => void) | null): void {
  sessionExpiredListener = listener;
}

function readCsrfCookie(): string | null {
  if (inMemoryCsrfToken) return inMemoryCsrfToken;
  if (typeof document === "undefined" || !document.cookie) return null;
  const match = document.cookie
    .split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith("uhi_csrf_token="));
  return match ? decodeURIComponent(match.slice("uhi_csrf_token=".length)) : null;
}

export function normalizeApiError(err: unknown): ApiErrorInfo {
  if (axios.isCancel(err)) {
    return {
      message: "Request cancelled.",
      statusCode: null,
      isNetworkError: false,
      isTimeout: false,
    };
  }
  const axiosErr = err as AxiosError<{ detail?: string }>;
  if (axiosErr?.code === "ECONNABORTED" || /timeout/i.test(axiosErr?.message ?? "")) {
    return {
      message: "Backend request timed out after 10s. Check backend logs or retry.",
      statusCode: null,
      isNetworkError: true,
      isTimeout: true,
    };
  }
  if (axiosErr?.response) {
    const detail = axiosErr.response.data?.detail;
    return {
      message: detail || `Backend returned HTTP ${axiosErr.response.status}.`,
      statusCode: axiosErr.response.status,
      isNetworkError: false,
      isTimeout: false,
    };
  }
  if (axiosErr?.request) {
    return {
      message:
        "Unable to reach FastAPI backend. Ensure WSL2 backend is running on " +
        DEFAULT_API_BASE_URL,
      statusCode: null,
      isNetworkError: true,
      isTimeout: false,
    };
  }
  return {
    message: err instanceof Error ? err.message : "Unexpected API error.",
    statusCode: null,
    isNetworkError: false,
    isTimeout: false,
  };
}

export const apiClient: AxiosInstance = axios.create({
  baseURL: DEFAULT_API_BASE_URL,
  timeout: 10000,
  withCredentials: true,
  headers: {
    Accept: "application/json",
  },
});

const AUTH_NO_REFRESH_PATHS = new Set([
  "/api/auth/login",
  "/api/auth/register",
  "/api/auth/refresh",
  "/api/auth/logout",
]);

export async function runSingleRefresh(): Promise<string | null> {
  if (refreshPromise) {
    return refreshPromise;
  }
  refreshPromise = (async () => {
    try {
      const csrf = readCsrfCookie();
      const resp = await apiClient.post<{
        access_token: string;
        csrf_token?: string;
      }>(
        "/api/auth/refresh",
        undefined,
        csrf ? { headers: { "X-CSRF-Token": csrf } } : undefined
      );
      const nextToken = resp.data?.access_token ?? null;
      setAuthSessionTokens(nextToken, resp.data?.csrf_token ?? csrf);
      return nextToken;
    } catch {
      clearAuthSessionTokens();
      return null;
    } finally {
      refreshPromise = null;
    }
  })();
  return refreshPromise;
}

apiClient.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  if (inMemoryAccessToken && config.headers) {
    config.headers.Authorization = `Bearer ${inMemoryAccessToken}`;
  }
  const method = (config.method || "get").toUpperCase();
  if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
    const csrf = readCsrfCookie();
    if (csrf && config.headers && !config.headers["X-CSRF-Token"]) {
      config.headers["X-CSRF-Token"] = csrf;
    }
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const original = error.config as (InternalAxiosRequestConfig & { _retry?: boolean }) | undefined;
    const status = error.response?.status;
    const urlPath = original?.url || "";
    const shouldSkipRefresh =
      !original ||
      original._retry ||
      AUTH_NO_REFRESH_PATHS.has(urlPath) ||
      status !== 401 ||
      !inMemoryAccessToken;

    if (shouldSkipRefresh) {
      return Promise.reject(error);
    }

    original._retry = true;
    const freshToken = await runSingleRefresh();
    if (!freshToken) {
      sessionExpiredListener?.();
      return Promise.reject(error);
    }
    if (original.headers) {
      original.headers.Authorization = `Bearer ${freshToken}`;
    }
    return apiClient(original);
  }
);

const TRANSIENT_STATUS_CODES = new Set([502, 503, 504]);

/**
 * Perform a GET request with bounded retry only for transient 502/503/504 responses.
 */
export async function getWithRetry<T>(
  url: string,
  config?: AxiosRequestConfig,
  maxRetries = 1
): Promise<T> {
  let attempt = 0;
  while (true) {
    try {
      const response = await apiClient.get<T>(url, config);
      return response.data;
    } catch (err) {
      const axiosErr = err as AxiosError;
      const status = axiosErr?.response?.status;
      const isTransient =
        !axios.isCancel(err) &&
        status !== undefined &&
        TRANSIENT_STATUS_CODES.has(status);
      if (isTransient && attempt < maxRetries) {
        attempt += 1;
        await new Promise((resolve) => setTimeout(resolve, 400 * attempt));
        continue;
      }
      throw err;
    }
  }
}
