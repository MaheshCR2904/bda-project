import { getWithRetry } from "./client";
import type {
  AnalyticsStatusResponse,
  ExposureResponse,
  InequalityResponse,
} from "../types/api";

export function fetchAnalyticsStatus(
  city?: string,
  signal?: AbortSignal
): Promise<AnalyticsStatusResponse> {
  return getWithRetry<AnalyticsStatusResponse>("/api/analytics/status", {
    params: city ? { city } : undefined,
    signal,
  });
}

export function fetchExposure(
  city?: string,
  signal?: AbortSignal
): Promise<ExposureResponse> {
  return getWithRetry<ExposureResponse>("/api/analytics/exposure", {
    params: city ? { city } : undefined,
    signal,
  });
}

export function fetchInequality(
  city?: string,
  signal?: AbortSignal
): Promise<InequalityResponse> {
  return getWithRetry<InequalityResponse>("/api/analytics/inequality", {
    params: city ? { city } : undefined,
    signal,
  });
}
