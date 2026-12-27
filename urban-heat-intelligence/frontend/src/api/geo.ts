import { getWithRetry } from "./client";
import type { GeoBoundaryResponse } from "../types/api";

export function fetchCityBoundary(
  city?: string,
  signal?: AbortSignal
): Promise<GeoBoundaryResponse> {
  return getWithRetry<GeoBoundaryResponse>("/api/geo/boundary", {
    params: city ? { city } : undefined,
    timeout: 20000,
    signal,
  });
}
