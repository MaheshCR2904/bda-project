import axios, { type AxiosError, type AxiosInstance, type AxiosRequestConfig } from "axios";

export const DEFAULT_API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.trim() || "http://127.0.0.1:8000";

export interface ApiErrorInfo {
  message: string;
  statusCode: number | null;
  isNetworkError: boolean;
}

export function normalizeApiError(err: unknown): ApiErrorInfo {
  if (axios.isCancel(err)) {
    return {
      message: "Request cancelled.",
      statusCode: null,
      isNetworkError: false,
    };
  }
  const axiosErr = err as AxiosError<{ detail?: string }>;
  if (axiosErr?.response) {
    const detail = axiosErr.response.data?.detail;
    return {
      message: detail || `Backend returned HTTP ${axiosErr.response.status}.`,
      statusCode: axiosErr.response.status,
      isNetworkError: false,
    };
  }
  if (axiosErr?.request) {
    return {
      message:
        "Unable to reach FastAPI backend. Ensure `python run.py` is running on " +
        DEFAULT_API_BASE_URL,
      statusCode: null,
      isNetworkError: true,
    };
  }
  return {
    message: err instanceof Error ? err.message : "Unexpected API error.",
    statusCode: null,
    isNetworkError: false,
  };
}

export const apiClient: AxiosInstance = axios.create({
  baseURL: DEFAULT_API_BASE_URL,
  timeout: 10000,
  headers: {
    Accept: "application/json",
  },
});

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
