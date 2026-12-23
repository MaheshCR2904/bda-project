import { getWithRetry } from "./client";
import type { HealthResponse, RootResponse } from "../types/api";

export function fetchRoot(signal?: AbortSignal): Promise<RootResponse> {
  return getWithRetry<RootResponse>("/", { signal });
}

export function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return getWithRetry<HealthResponse>("/api/health", { signal });
}
