import { getWithRetry } from "./client";
import type { HealthResponse, RootResponse, SystemStatusResponse } from "../types/api";

export function fetchRoot(signal?: AbortSignal): Promise<RootResponse> {
  return getWithRetry<RootResponse>("/", { signal });
}

export function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return getWithRetry<HealthResponse>("/api/health", { signal });
}

export function fetchSystemStatus(
  city?: string,
  refresh = false,
  signal?: AbortSignal
): Promise<SystemStatusResponse> {
  return getWithRetry<SystemStatusResponse>("/api/system/status", {
    params: {
      ...(city ? { city } : {}),
      ...(refresh ? { refresh: true } : {}),
    },
    signal,
  });
}
